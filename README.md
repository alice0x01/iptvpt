# iptvpt

Lista IPTV em formato M3U com os canais de TV encontrados no servidor Flussonic
`http://50.7.120.34:8080`:

- **HTTP/HLS:** `http://50.7.120.34:8080/NOME/index.m3u8` (fallback `playlist.m3u8`)
- **RTSP:** `rtsp://50.7.120.34:554/NOME` (validado com `DESCRIBE` + SDP)
- **RTMP:** `rtmp://50.7.120.34:1935//NOME` (playback com app vazio)

## Canais descobertos (15)

> **Regra da lista:** é **cumulativa** — a varredura serve para descobrir canais novos e
> **nunca remove** canais. Se um canal falhar num teste (404/timeout) continua na lista e
> volta a ser testado nas execuções seguintes. Se um canal só funcionar por RTSP/RTMP,
> é adicionado ao `iptv.m3u` com o URL desse protocolo; havendo HTTP, prefere-se sempre HTTP.

### Válidos / estáveis

| Canal | Nome no servidor | URL |
|-------|------------------|-----|
| AXN Black | `AXN_BLACK` | http://50.7.120.34:8080/AXN_BLACK/index.m3u8 |
| Canal 11 | `CANAL_11` | http://50.7.120.34:8080/CANAL_11/index.m3u8 |
| RTP 1 | `RTP_1` | http://50.7.120.34:8080/RTP_1/index.m3u8 |
| SIC | `SIC` | http://50.7.120.34:8080/SIC/index.m3u8 |
| Sport TV Mais | `SPORT_TV_MAIS` | http://50.7.120.34:8080/SPORT_TV_MAIS/index.m3u8 |
| TVI | `TVI` | http://50.7.120.34:8080/TVI/index.m3u8 |
| TVI Reality | `TVI_REALITY` | http://50.7.120.34:8080/TVI_REALITY/index.m3u8 |

### Intermitentes (online esporadicamente)

| Canal | Nome no servidor | URL |
|-------|------------------|-----|
| Discovery | `DISCOVERY` | http://50.7.120.34:8080/DISCOVERY/index.m3u8 |
| RTP 2 | `RTP_2` | http://50.7.120.34:8080/RTP_2/index.m3u8 |
| RTP 3 | `RTP_3` | http://50.7.120.34:8080/RTP_3/index.m3u8 |
| RTP Memória | `RTP_MEMORIA` | http://50.7.120.34:8080/RTP_MEMORIA/index.m3u8 |
| Sporting TV | `SPORTING_TV` | http://50.7.120.34:8080/SPORTING_TV/index.m3u8 |
| TVI Ficção | `TVI_FICCAO` | http://50.7.120.34:8080/TVI_FICCAO/index.m3u8 |
| Panda Biggs | `PANDA_BIGGS` | http://50.7.120.34:8080/PANDA_BIGGS/index.m3u8 |
| Porto Canal | `PORTO_CANAL` | http://50.7.120.34:8080/PORTO_CANAL/index.m3u8 |

A lista completa está em [`iptv.m3u`](iptv.m3u) (todos os 15 canais) e em
[`canais_encontrados_v2.txt`](canais_encontrados_v2.txt).

> Nota: o servidor pode demorar ~10 s a responder quando está sob carga; os scanners
> usam concorrência adaptativa e `--timeout 25` (os scripts bash `--max-time 25`) para não
> classificar como `000` (timeout) canais que apenas estão lentos.

## Como usar a playlist

1. Baixe o arquivo [`iptv.m3u`](iptv.m3u).
2. Abra o arquivo em um player compatível com M3U/HLS:
   - No **VLC**, use `Media > Open File...` e selecione `iptv.m3u`.
   - Se o player solicitar uma URL, use `Media > Open Network Stream...` e informe o endereço público do arquivo.
   - Em outros players, procure as opções `Importar playlist`, `Abrir arquivo` ou `Abrir URL`.
3. Aguarde o carregamento da playlist e selecione o canal desejado.

Os canais são transmitidos por links externos. A disponibilidade pode variar conforme o servidor de origem e a conexão.
Canais adicionados automaticamente podem usar RTSP (`rtsp://...`) ou RTMP (`rtmp://...`); use um player com suporte ao protocolo (o VLC suporta).

## Atualização automática (GitHub Actions / CI)

O repositório tem workflows que fazem a varredura e atualizam os resultados automaticamente:

- **`.github/workflows/scan.yml`** — corre **a cada 6 horas** (`cron: 0 */6 * * *`) e também pode ser
  lançado manualmente (`workflow_dispatch`, com inputs `waves` e `concurrency`).
  Corre três scanners: `scanner.py` (HTTP/HLS), `scanner_stream.py --protocol rtsp`
  e `scanner_stream.py --protocol rtmp`. Cada execução testa sempre os canais conhecidos
  e os que já estiveram online, os nomes novos, e **1/6 dos restantes** por rotação
  (ciclo completo em 24 h), para não sobrecarregar o servidor. O estado guarda-se em
  cache do Actions (`scan_state.json`, `scan_state_rtsp.json`, `scan_state_rtmp.json`).
  O `atualizar_listas.py` regenera o `iptv_online.m3u` com todos os canais descobertos
  (HTTP > RTSP > RTMP) e **acrescenta ao `iptv.m3u` principal** os canais novos (com
  `#EXTINF` e URL do melhor protocolo), preservando todas as linhas existentes.
  Publica os resultados como artefacto (`canais_online.txt`, `canais_rtsp.txt`,
  `canais_rtmp.txt`, `iptv_online.m3u`, `iptv.m3u`, `resultados_*_bruto.txt`,
  `scan_state*.json`, retenção 30 dias) e faz commit + push automático (só adições;
  o workflow falha se detetar remoção de linhas) quando há alterações.
- **`.github/workflows/deep-scan.yml`** — varredura profunda **manual** (`workflow_dispatch`,
  `waves=4`, `concurrency=80`, `delay=10s`), testa **todos** os nomes (`--full --rotate 0`)
  nos três protocolos e repete os suspeitos em cada onda; artefactos com retenção de 90 dias.
  Também só acrescenta.

## Scripts e ferramentas

| Ficheiro | Descrição |
|----------|-----------|
| `scanner.py` | **Scanner HTTP/HLS** (usado pelo CI): assíncrono sem dependências externas, HTTP/1.1 keep-alive, concorrência adaptativa, valida `200` + `#EXTM3U`, tenta `index.m3u8` e fallback `playlist.m3u8`, estado persistente com rotação (1/6 por execução), ondas para re-testar suspeitos. |
| `scanner_stream.py` | **Scanner RTSP/RTMP** (`--protocol rtsp\|rtmp`): RTSP via `DESCRIBE` (valida `200` + SDP `v=0`/`m=`); RTMP com handshake/AMF0/playback (valida `onStatus Play`), tudo em Python stdlib/asyncio, com rotação, estado e listas cumulativas por protocolo. |
| `iptv_util.py` | Utilidades comuns (listas cumulativas, parsing de URLs/M3U HTTP/RTSP/RTMP, URLs de cada protocolo, estado JSON). |
| `atualizar_listas.py` | Gera `iptv_online.m3u` cumulativo (preferência HTTP > RTSP > RTMP) e acrescenta canais novos ao `iptv.m3u` principal (nunca remove/edita entradas existentes). |
| `gerar_m3u_online.py` | Alias de compatibilidade que chama `atualizar_listas.py`. |
| `scan.sh` | Varredura simples (wordlist.txt, paralela). |
| `scan_v2.sh` | Varredura multi-ondas, 5 formatos de URL, valida tamanho do corpo. |
| `scan_wiki.sh` | Varredura de uma wordlist gerada (por omissão `wordlist_wikipedia.txt`); aceita wordlist alternativa (ex.: `wordlist_grelha.txt`). |
| `ci_scan.sh` | Varredura bash usada pelo CI antigo (une wordlists, valida `200` + corpo `> 50` bytes). |
| `retest_intermitentes.sh` | Re-testa nomes que deram `000` (timeout/falha de ligação) com várias tentativas (`nomes tries timeout conc`). |
| `gerar_wordlist.py` | Gera variantes de nomes (`gerar_wordlist.py [--extras] [IN] [OUT]`). |

Exemplos de execução manual dos scanners:

```bash
python3 scanner.py --full --rotate 0 --waves 4 --delay 10   # HTTP/HLS completa
python3 scanner.py --rotate 6 --conc 60                     # rotina HTTP (1/6 dos 404 + fixos)
python3 scanner_stream.py --protocol rtsp --full --rotate 0 --waves 4
python3 scanner_stream.py --protocol rtmp --full --rotate 0 --waves 4
python3 atualizar_listas.py                                 # regenera listas cumulativas
```

## Wordlists e fontes OSINT

A wordlist única testada pelos scanners é a união de todas as listas abaixo
(`wordlist_expandida.txt`, `wordlist_wikipedia.txt`, `wordlist_grelha.txt`,
`wordlist_osint.txt`): **16 394 nomes únicos**.

- `wordlist.txt` (381 entradas) — primeira wordlist.
- `wordlist_expandida.txt` (757 entradas) — expansão com variações de nomes.
- `nomes_wikipedia.txt` (283 nomes) — nomes de canais extraídos da
  [Lista de canais de televisão de Portugal](https://pt.wikipedia.org/wiki/Lista_de_canais_de_televis%C3%A3o_de_Portugal)
  (TV aberta, assinatura PT/internacionais, canais renomeados e extintos).
- `wordlist_wikipedia.txt` (5 531 entradas) — variantes geradas (maiúsculas sem acentos,
  separadores `_`, `-` ou nenhum, `+` → `PLUS`/`MAIS`, `&` → `E`/`AND`, números `1`↔`01`,
  sufixos `_HD`/`_SD`/`_FHD`/`_4K`/`_UHD`, prefixos `CANAL_`/`TV_`, sufixos de país).
- `nomes_grelha_vodafone.txt` (140 nomes) — grelha de canais Vodafone Portugal
  («Nova grelha de canais sem TV Box», abril/2025, canais RF/TDT e Canal Digital).
- `wordlist_grelha.txt` (3 060 entradas) — variantes geradas a partir da grelha Vodafone.
- **OSINT** (snapshot de 2026-12-24):
  - `nomes_osint_iptvorg.txt` (205 nomes) — canais de Portugal do
    [`iptv-org/iptv`](https://github.com/iptv-org/iptv) (`channels.json`: 152 canais PT,
    incluindo `alt_names` e rede).
  - `nomes_osint_m3upt.txt` (89 nomes) — lista [M3UPT](https://github.com/LITUATUI/M3UPT).
  - `nomes_osint_canaistvpt.txt` (228 nomes) — lista
    [canaistvpt](https://github.com/thomraider12/canaistvpt).
  - `nomes_osint.txt` (495 nomes) — união deduplicada das três fontes (inclui canais
    locais, religiosos, rádio e nomes alternativos).
  - `wordlist_osint.txt` (10 698 entradas) — variantes geradas com `--extras` (aliases e
    nomes antigos como `CMTV`/`CM_TV`, `CNN_PORTUGAL`/`CNN_PT`, `TVI24`,
    `AXN_BLACK`/`AXN_MOVIES`, `SPORT_TV_MAIS`/`SPORT_TV_PLUS`, combinações marca ×
    descritor, separação letra-dígito `SPORT_TV1` → `SPORT_TV_1`/`SPORT_TV01`).

> Nota: a lista do Scribd (`Grelha-Canais-Sem-Tv-Box`) não foi acessível porque o conteúdo
> está protegido por paywall/visualização condicionada. A grelha em PDF da Vodafone foi
> totalmente extraída e os seus nomes foram incluídos nas wordlists (revelaram os canais
> intermitentes `PANDA_BIGGS` e `PORTO_CANAL`).
