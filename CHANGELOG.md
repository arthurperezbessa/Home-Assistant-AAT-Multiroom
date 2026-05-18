# Changelog

Todas as mudanças relevantes deste projeto são documentadas aqui.

O formato segue [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/)
e o projeto adota [Versionamento Semântico](https://semver.org/lang/pt-BR/).

## [1.0.0] - 2026-05-18

Primeira versão estável.

### Adicionado
- Switch mestre para ligar/desligar o aparelho (standby global).
- Uma entidade `media_player` por zona, com volume, mudo e seleção de fonte.
- Grupos de volume proporcionais configuráveis no setup (aplicam o mesmo
  delta a todas as zonas membro, preservando as diferenças relativas).
- Atualização otimista de estado: comandos refletem na interface na hora;
  comandos de grupo são disparados em paralelo via `asyncio.gather`.
- Serviço `aat_multiroom.mute_toggle` para alternar o mudo de uma zona ou
  grupo sem precisar do estado atual.
- Opção para desabilitar o mudo nas entidades de zonas e grupos.
- Opção para limpar zonas ao desligar o aparelho (`ZSTDBYALL` antes do
  `PWROFF`), ativada por padrão.
- Auto-detecção de modelo e número de zonas via `GETALL` no setup.

### Corrigido
- Slider de polling agora usa `NumberSelector` em modo slider exibindo o
  valor atual corretamente.
- Atraso na atualização das zonas 2 e 3 ao operar grupos.

[1.0.0]: https://github.com/arthurperezbessa/Home-Assistant-AAT-Multiroom/releases/tag/1.0.0
