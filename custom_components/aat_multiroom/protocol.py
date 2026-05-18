"""Asynchronous UDP protocol client for AAT PMR multiroom amplifiers.

The AAT API uses ASCII messages framed by '[' and ']'.
A message has the form: [<type><seq> <command> <param1> <param2> ...]
where:
  - type is 't' (to amp), 'r' (response from amp) or 'n' (unsolicited notification)
  - seq is a 3-digit sequence number (001..999)

This module implements a single-shot UDP client that:
  - Matches responses back to requests using the seq number
  - Surfaces unsolicited 'n' messages to a callback for instant state sync
  - Auto-retries on timeout
"""
from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable
from typing import Any

from .const import PROTOCOL_RETRIES, PROTOCOL_TIMEOUT

_LOGGER = logging.getLogger(__name__)

# Match an AAT message envelope: [t001 CMD a b c] / [r001 CMD a b] / [n001 ...]
_MSG_RE = re.compile(r"\[\s*([trnTRN])(\d{3})\s+([^\]]+?)\s*\]")


class AATProtocol(asyncio.DatagramProtocol):
    """Low-level UDP datagram protocol for AAT PMR."""

    def __init__(self, on_unsolicited: Callable[[str, list[str]], None] | None = None) -> None:
        self._transport: asyncio.DatagramTransport | None = None
        self._pending: dict[int, asyncio.Future] = {}
        self._seq = 0
        self._lock = asyncio.Lock()
        self._on_unsolicited = on_unsolicited
        self._closed = False

    # ------------------------------------------------------------------
    # asyncio.DatagramProtocol callbacks
    # ------------------------------------------------------------------

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self._transport = transport  # type: ignore[assignment]

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        try:
            payload = data.decode("ascii", errors="replace")
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Could not decode incoming datagram: %r", data)
            return

        # The amp can return multiple messages back-to-back; parse all.
        for match in _MSG_RE.finditer(payload):
            msg_type = match.group(1).lower()
            seq = int(match.group(2))
            body = match.group(3).strip()
            parts = body.split()
            command = parts[0].upper() if parts else ""
            params = parts[1:]

            if msg_type == "r":
                fut = self._pending.pop(seq, None)
                if fut and not fut.done():
                    fut.set_result((command, params))
                else:
                    _LOGGER.debug("Unmatched response seq=%d cmd=%s params=%s", seq, command, params)
            elif msg_type == "n":
                _LOGGER.debug("Unsolicited message: cmd=%s params=%s", command, params)
                if self._on_unsolicited is not None:
                    try:
                        self._on_unsolicited(command, params)
                    except Exception:  # noqa: BLE001
                        _LOGGER.exception("Error in unsolicited callback")

    def error_received(self, exc: Exception) -> None:
        _LOGGER.debug("UDP error received: %s", exc)

    def connection_lost(self, exc: Exception | None) -> None:
        _LOGGER.debug("UDP connection lost: %s", exc)
        # Cancel anything pending so callers don't hang
        for fut in list(self._pending.values()):
            if not fut.done():
                fut.set_exception(ConnectionError("UDP transport closed"))
        self._pending.clear()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def is_connected(self) -> bool:
        return self._transport is not None and not self._closed

    def close(self) -> None:
        self._closed = True
        if self._transport is not None:
            self._transport.close()
            self._transport = None

    def _next_seq(self) -> int:
        self._seq = (self._seq % 999) + 1
        return self._seq

    async def send_command(
        self,
        command: str,
        *params: Any,
        expect_response: bool = True,
        timeout: float = PROTOCOL_TIMEOUT,
        retries: int = PROTOCOL_RETRIES,
    ) -> tuple[str, list[str]] | None:
        """Send a command and optionally wait for the matching response.

        Returns (command, params) of the response, or None if expect_response=False.
        Raises asyncio.TimeoutError on definitive failure.
        """
        if self._transport is None:
            raise ConnectionError("UDP transport not connected")

        # Build message under lock so seq numbers stay tight even with concurrent callers.
        async with self._lock:
            seq = self._next_seq()
            param_str = " ".join(str(p) for p in params) if params else ""
            body = f"{command}" + (f" {param_str}" if param_str else "")
            message = f"[t{seq:03d} {body}]"

            if not expect_response:
                self._transport.sendto(message.encode("ascii"))
                return None

            loop = asyncio.get_running_loop()
            fut: asyncio.Future = loop.create_future()
            self._pending[seq] = fut

        last_exc: BaseException | None = None
        for attempt in range(retries + 1):
            try:
                self._transport.sendto(message.encode("ascii"))
                _LOGGER.debug("→ %s (attempt %d)", message, attempt + 1)
                response = await asyncio.wait_for(asyncio.shield(fut), timeout=timeout)
                _LOGGER.debug("← seq=%03d cmd=%s params=%s", seq, response[0], response[1])
                return response
            except asyncio.TimeoutError as exc:
                last_exc = exc
                _LOGGER.debug("Timeout waiting for seq=%03d cmd=%s", seq, command)
                if attempt < retries:
                    continue
                # Final timeout: discard the future so a late response doesn't crash anything
                self._pending.pop(seq, None)
                raise
            except Exception as exc:  # noqa: BLE001
                self._pending.pop(seq, None)
                raise

        assert last_exc is not None
        raise last_exc


async def create_protocol(
    host: str,
    port: int,
    on_unsolicited: Callable[[str, list[str]], None] | None = None,
) -> AATProtocol:
    """Create and connect a UDP protocol instance to the given host:port."""
    loop = asyncio.get_running_loop()
    transport, protocol = await loop.create_datagram_endpoint(
        lambda: AATProtocol(on_unsolicited=on_unsolicited),
        remote_addr=(host, port),
    )
    return protocol  # type: ignore[return-value]
