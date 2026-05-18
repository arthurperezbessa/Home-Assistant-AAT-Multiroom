# AAT Multiroom — Integração para Home Assistant

Integração para amplificadores **multiroom AAT** da linha PMR (e variantes PMA / PMRH). Compatível com qualquer modelo a partir do firmware V3.08, incluindo as versões mais recentes G4 com HDMI ARC (PMR-14, PMR-15, PMR-16).

Comunica via **UDP** (porta 5000 por padrão) para latência mínima nos comandos, com fallback automático em caso de timeout.

> **Versão 1.0.0** — primeira versão estável.

## Recursos

- 🔌 **Switch mestre** para ligar/desligar o aparelho inteiro (entra/sai do standby global)
- 🔊 **Uma entidade `media_player` por zona** com:
  - Liga/desliga (zone standby on/off)
  - Volume 0–100% (mapeado para 0–87 da API)
  - Mute (opcional — pode ser desabilitado, ver Opções)
  - Seleção de entrada (fonte) com nomes amigáveis
- 👥 **Grupos de volume proporcionais**: você define no setup quais zonas formam cada grupo (ex.: `Interna=1,2,3` e `Externa=4,5,6`). Cada grupo vira um `media_player` que, quando tem o volume ajustado, aplica o **mesmo delta** a todas as zonas membro, mantendo as diferenças relativas entre elas
- ⚡ **Atualização otimista**: comandos atualizam a interface imediatamente e em paralelo (para grupos), reconciliando com o estado real do amplificador logo em seguida
- 🔇 **Serviço `aat_multiroom.mute_toggle`**: alterna o mudo de uma zona ou grupo sem precisar saber o estado atual — ideal para botões de dashboard
- 🧹 **Limpeza de zonas no desligamento**: ao desligar o aparelho pelo HA, todas as zonas vão para standby antes do `PWROFF`, evitando que zonas antigas voltem sozinhas no próximo ligamento
- 🔍 **Auto-detecção** do modelo e número de zonas: a integração consulta `GETALL` no setup e se adapta sozinha. Modelos suportados:
  - PMA-1, PMA-2 (pré-amplificados)
  - PMRH-2, PMRH-4, PMRH-6 (alta potência)
  - PMR-4, PMR-5, PMR-6, PMR-7, PMR-8
  - PMR-9 a PMR-13 (com streamer integrado)
  - PMR-14, PMR-15, PMR-16 G4 (HDMI ARC)
  - Modelos desconhecidos caem num default genérico de 6 zonas / 8 entradas

## Pré-requisitos

- Home Assistant **2024.4** ou mais novo
- Amplificador AAT PMR com **IP fixo** na rede (recomendado — pode ser configurado no menu de instalação do próprio aparelho)
- Porta UDP 5000 acessível entre o HA e o amplificador

## Instalação

### Opção A — Manual

1. Copie a pasta `custom_components/aat_multiroom/` para o diretório `custom_components/` da sua instalação do Home Assistant.
   - Caminho típico: `/config/custom_components/aat_multiroom/`
2. Reinicie o Home Assistant.

### Opção B — Via HACS (custom repository)

1. No HACS, vá em **Integrations** → **⋮** → **Custom repositories**.
2. Adicione `https://github.com/arthurperezbessa/Home-Assistant-AAT-Multiroom`, categoria **Integration**.
3. Instale "AAT Multiroom Amplifier".
4. Reinicie o Home Assistant.

## Configuração inicial

1. Vá em **Configurações** → **Dispositivos e Serviços** → **+ Adicionar Integração**.
2. Procure por **AAT Multiroom**.
3. Preencha:
   - **IP**: o IP fixo do amplificador (ex.: `192.168.1.50`)
   - **Porta UDP**: `5000` (padrão de fábrica)
   - **Nome amigável**: como você quer chamar o aparelho (ex.: "Multiroom Casa")
4. A integração faz um `GETALL` para detectar o modelo e o número de zonas. Em caso de sucesso, é criada uma entrada com:
   - 1 switch mestre (ex.: `switch.multiroom_casa_aparelho`)
   - N entidades `media_player.zona_X` (uma por zona)

## Configurações avançadas (Opções)

Depois de adicionar a integração, clique em **Configurar** na entrada para abrir o menu de opções:

### Renomear zonas

Por padrão as zonas chamam-se "Zona 1", "Zona 2"... Renomeie para nomes que façam sentido pra você: "Sala", "Cozinha", "Área Gourmet", "Quarto Casal", etc.

### Renomear entradas

Por padrão a integração usa nomes baseados no modelo (ex.: "Analógica 1", "HDMI ARC 1"...). Personalize para os equipamentos que estão de fato conectados: "TV Sala", "Streamer WBT-1", "Chromecast", etc. Esses nomes aparecem na lista de fontes (`source_list`) de cada zona.

### Definir grupos de volume

Esta é a feature para controlar áreas inteiras de uma vez. Digite os grupos no formato:

```
Interna=1,2,3
Externa=4,5,6
Tudo=1,2,3,4,5,6
```

Cada grupo vira uma entidade `media_player.grupo_<nome>` com volume baseado na média das zonas membro.

**Como o volume proporcional funciona:**

Imagine que as zonas 4, 5 e 6 estão em volumes diferentes: 70, 50 e 60 (em unidades de 0 a 87 da API; o HA mostra como 0–100%). A média é 60.

- Se você ajustar o slider do grupo "Externa" para 70 → cada zona sobe 10: agora estão em 80, 60 e 70.
- Se você ajustar para 50 → cada zona desce 10: agora estão em 60, 40 e 50.
- As diferenças relativas (10 unidades entre cada zona) são preservadas.
- Se uma zona "estourar" o limite (acima de 87 ou abaixo de 0), ela é **clampeada** sem afetar as outras.
- Caso especial: se **todas** as zonas membro estiverem em zero e você mover o slider para um valor positivo, todas pulam para esse valor (não há proporção a preservar).

Todos os comandos de grupo são enviados em paralelo e atualizam a interface de uma vez só.

### Intervalo de polling

Padrão: 10 segundos (ajustável de 2 a 120s pelo slider). Lembre que **comandos sempre disparam refresh imediato**, então o polling só importa pra capturar mudanças feitas por outros meios (controle remoto, painel frontal, app oficial).

### Comportamento das entidades

Dois ajustes opcionais:

- **Desabilitar mudo nas entidades**: remove o botão de mudo das zonas e grupos. O amplificador AAT já permite desligar zonas individualmente (standby) e desligar o aparelho inteiro, então o mudo pode ser considerado redundante. Quando ativo, o serviço `media_player.volume_mute` e o `aat_multiroom.mute_toggle` deixam de funcionar nessas entidades. _Padrão: desativado._
- **Limpar zonas ao desligar o aparelho**: ao desligar o aparelho pelo HA, todas as zonas são colocadas em standby antes do `PWROFF`. Sem isso, o firmware do AAT lembra quais zonas estavam tocando e as restaura no próximo ligamento — então ligar uma única zona depois acabaria religando todas as outras. _Padrão: ativado. Funciona apenas quando o desligamento passa pelo HA._

## Uso

### Cartões do dashboard

Cada zona é um `media_player` padrão do HA, então funciona com o cartão **Media Control** nativo:

```yaml
type: media-control
entity: media_player.sala
```

Para um grupo:

```yaml
type: media-control
entity: media_player.grupo_externa
```

Pra uma visão geral de todas as zonas, use um cartão `entities` ou `glance`:

```yaml
type: entities
title: Áudio Multiroom
entities:
  - entity: switch.multiroom_casa_aparelho
    name: Ligar amplificador
  - type: divider
  - entity: media_player.grupo_interna
  - entity: media_player.grupo_externa
  - type: section
    label: Zonas individuais
  - entity: media_player.sala
  - entity: media_player.cozinha
  - entity: media_player.area_gourmet
  - entity: media_player.quarto_casal
  - entity: media_player.suite
  - entity: media_player.escritorio
```

### Serviço de mudo (toggle)

O `media_player.volume_mute` nativo exige o parâmetro `is_volume_muted` (true/false). Para um botão simples que apenas alterna, use o serviço próprio da integração:

```yaml
type: button
name: Mute Sala
icon: mdi:volume-mute
tap_action:
  action: perform-action
  perform_action: aat_multiroom.mute_toggle
  target:
    entity_id: media_player.sala
```

Funciona tanto para zonas quanto para grupos. Num grupo: se todas as zonas estiverem mutadas, desmuta todas; caso contrário, muta todas.

### Automações

Exemplos de chamadas de serviço:

```yaml
# Ligar a área interna e botar no streamer com volume 40%
- service: media_player.turn_on
  target:
    entity_id: media_player.grupo_interna
- service: media_player.select_source
  target:
    entity_id: media_player.grupo_interna
  data:
    source: "Streamer WBT-1"
- service: media_player.volume_set
  target:
    entity_id: media_player.grupo_interna
  data:
    volume_level: 0.40
```

```yaml
# Desligar tudo às 23h
- alias: "Desligar multiroom à noite"
  trigger:
    platform: time
    at: "23:00:00"
  action:
    - service: switch.turn_off
      target:
        entity_id: switch.multiroom_casa_aparelho
```

```yaml
# Ao ligar a TV da sala, comutar a zona Sala para a entrada HDMI ARC 1
- alias: "Sala TV liga → HDMI ARC"
  trigger:
    platform: state
    entity_id: media_player.tv_sala
    to: "on"
  action:
    - service: media_player.select_source
      target:
        entity_id: media_player.sala
      data:
        source: "HDMI ARC 1"
    - service: media_player.turn_on
      target:
        entity_id: media_player.sala
```

## Mapeamento entre HA e a API AAT

| HA | API AAT | Notas |
|---|---|---|
| `volume_level` (0.0–1.0) | `VOLSET` 0–87 | Conversão linear, 1 passo da API = 1 dB |
| `is_volume_muted` | `MUTEON`/`MUTEOFF` | Mute por software, não desliga a saída |
| `aat_multiroom.mute_toggle` | `MUTEON`/`MUTEOFF` | Alterna com base no estado atual |
| `state: on/off` (zona) | `ZSTDBYOFF`/`ZSTDBYON` | Coloca a zona em standby (corta o amplificador) |
| `switch.on/off` (master) | `PWRON` / `ZSTDBYALL`+`PWROFF` | Standby global; o `ZSTDBYALL` no desligamento é opcional |
| `select_source` | `INPSET` | Entradas 1..N conforme modelo |
| polling | `GETALL` | Uma única request retorna o estado de tudo |

## Limitações conhecidas

- **Limpeza de zonas no desligamento** só funciona quando o `PWROFF` passa pelo HA. Desligar pelo painel frontal, controle remoto ou app oficial não aciona a limpeza.
- **Streamers integrados** dos PMR-9 a 13 e API HTTP do streamer (`getPlayerStatus`, etc.) não estão implementados — apenas a parte multiroom.
- **Graves, agudos, balanço, ganho do pré-amp, modo mono/stereo/bridge, ajuste de backlight do display**: a API suporta, mas a integração ainda não expõe.
- **Modo festa nativo do firmware 3.08+** (comandos `G_*`): os grupos são gerenciados no lado do HA. Tudo é UDP local e rápido, mas o modo festa nativo (e o ícone correspondente no app oficial) não é acionado.
- **VOLLIMIT**: o limite de volume por zona é lido e respeitado pelo amplificador, mas a integração ainda não permite configurá-lo.

## Solução de problemas

### "Could not reach the amplifier" no setup

1. Verifique se o IP está correto: tente `ping <ip-do-amp>` da máquina do HA.
2. Confirme que a porta UDP 5000 está aberta em qualquer firewall entre o HA e o amplificador.
3. Verifique que o amplificador está com a **chave traseira ligada** — sem ela, nem comandos UDP funcionam.
4. Confirme a porta UDP no menu de instalação do aparelho (não deve ter sido alterada do padrão 5000).

### Comandos demoram a refletir no UI

1. Aumente o nível de log:
   ```yaml
   logger:
     logs:
       custom_components.aat_multiroom: debug
   ```
2. Veja em **Configurações → Sistema → Logs** se os comandos UDP estão indo e voltando.
3. Lembre que o app oficial e o painel frontal também enviam mensagens unsolicitadas (`n`) — a integração trata essas mensagens e dispara refresh, então mudanças feitas por fora aparecem rapidamente também.

### Volume "estourado" em um grupo

Se uma zona do grupo já estiver no máximo (87) ou no mínimo (0), ela é clampeada e não acompanha o delta completo. Isso é proposital — as outras zonas continuam subindo/descendo normalmente.

### Ligar uma zona acende todas as zonas que estavam tocando antes

É o comportamento padrão do firmware AAT: ele lembra quais zonas estavam ativas e as restaura no `PWRON`. Ative a opção **Limpar zonas ao desligar o aparelho** (Configurar → Comportamento das entidades) para corrigir isso. Já vem ativada por padrão na 1.0.0.

## Histórico de versões

- **1.0.0** — Primeira versão estável. Atualização otimista de estado, comandos de grupo em paralelo, serviço `mute_toggle`, opção para desabilitar mudo, opção para limpar zonas no desligamento, slider de polling corrigido.
- **0.1.x** — Versões de desenvolvimento.

## Licença

MIT.
