# iptvpt

Lista IPTV em formato M3U com os canais de TV encontrados no servidor Flussonic
`http://50.7.120.34:8080` (streams HLS em `http://50.7.120.34:8080/NOME/index.m3u8`).

## Canais descobertos (15)

> **Regra da lista:** é **cumulativa** — a varredura serve para descobrir canais novos e
> **nunca remove** canais. Se um canal falhar num teste (404/timeout) continua na lista e
> volta a ser testado nas execuções seguintes.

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

> Nota: o servidor pode demorar ~10 s a responder quando está sob carga; o `scanner.py`
> usa concorrência adaptativa e `--timeout 25` (e os scripts bash `--max-time 25`) para não
> classificar como `000` (timeout) canais que apenas estão lentos.

## Como usar a playlist

1. Baixe o arquivo [`iptv.m3u`](iptv.m3u).
2. Abra o arquivo em um player compatível com M3U/HLS:
   - No **VLC**, use `Media > Open File...` e selecione `iptv.m3u`.
   - Se o player solicitar uma URL, use `Media > Open Network Stream...` e informe o endereço público do arquivo.
   - Em outros players, procure as opções `Importar playlist`, `Abrir arquivo` ou `Abrir URL`.
3. Aguarde o carregamento da playlist e selecione o canal desejado.

Os canais são transmitidos por links externos. A disponibilidade pode variar conforme o servidor de origem e a conexão.

## Atualização automática (GitHub Actions / CI)

O repositório tem workflows que fazem a varredura e atualizam os resultados automaticamente:

- **`.github/workflows/scan.yml`** — corre **a cada 6 horas** (`cron: 0 */6 * * *`) e também pode ser
  lançado manualmente (`workflow_dispatch`, com inputs `waves` e `concurrency`).
  Usa o `scanner.py` (assíncrono, HTTP keep-alive, concorrência adaptativa, validação
  `HTTP 200` + `#EXTM3U`). Cada execução testa sempre os canais conhecidos e os que já
  estiveram online, os nomes novos, e **1/6 dos restantes** por rotação (ciclo completo em 24 h),
  para não sobrecarregar o servidor. O estado guarda-se em cache do Actions. O
  `canais_online.txt` é **cumulativo** (só cresce) e o `atualizar_listas.py` regenera o
  `iptv_online.m3u` com todos os descobertos e **acrescenta ao `iptv.m3u` principal** os
  canais novos (com `#EXTINF` e URL), preservando todas as linhas existentes. Publica os
  resultados como artefacto (`canais_online.txt`, `iptv_online.m3u`, `iptv.m3u`,
  `resultados_ci_bruto.txt`, `scan_state.json`, retenção 30 dias) e faz commit + push
  automático (só adições; o workflow falha se detetar remoção de linhas) quando há alterações.
- **`.github/workflows/deep-scan.yml`** — varredura profunda **manual** (`workflow_dispatch`,
  `waves=4`, `concurrency=80`, `delay=10s`), testa **todos** os nomes (`--full --rotate 0`) e
  repete os suspeitos em cada onda; artefactos com retenção de 90 dias. Também só acrescenta.

## Scripts e ferramentas

| Ficheiro | Descrição |
|----------|-----------|
| `scanner.py` | **Scanner principal** (usado pelo CI): assíncrono sem dependências externas, HTTP/1.1 keep-alive, concorrência adaptativa (reduz se o servidor ficar lento), valida `200` + `#EXTM3U`, estado persistente com rotação (1/6 por execução), ondas para re-testar suspeitos. |
| `scan.sh` | Varredura simples (wordlist.txt, paralela). |
| `scan_v2.sh` | Varredura multi-ondas, 5 formatos de URL, valida tamanho do corpo. |
| `scan_wiki.sh` | Varredura de uma wordlist gerada (por omissão `wordlist_wikipedia.txt`); aceita wordlist alternativa (ex.: `wordlist_grelha.txt`). |
| `ci_scan.sh` | Varredura bash usada pelo CI antigo (une wordlists, valida `200` + corpo `> 50` bytes). |
| `retest_intermitentes.sh` | Re-testa nomes que deram `000` (timeout/falha de ligação) com várias tentativas (`nomes tries timeout conc`). |
| `gerar_wordlist.py` | Gera variantes de nomes a partir de uma lista (`gerar_wordlist.py [IN] [OUT]`). |
| `atualizar_listas.py` | Gera `iptv_online.m3u` cumulativo e acrescenta canais novos ao `iptv.m3u` principal (nunca remove/edita entradas existentes). |
| `gerar_m3u_online.py` | Alias de compatibilidade que chama `atualizar_listas.py`. |

Exemplo de execução manual do scanner:

```bash
python3 scanner.py --full --rotate 0 --waves 4 --delay 10   # varredura completa
python3 scanner.py --rotate 6 --conc 60                     # rotina (1/6 dos 404 + fixos)
```

## Wordlists

- `wordlist.txt` (381 entradas) — primeira wordlist.
- `wordlist_expandida.txt` (757 entradas) — expansão com variações de nomes.
- `nomes_wikipedia.txt` (283 nomes) — nomes de canais extraídos da
  [Lista de canais de televisão de Portugal](https://pt.wikipedia.org/wiki/Lista_de_canais_de_televis%C3%A3o_de_Portugal)
  (TV aberta, assinatura PT/internacionais, canais renomeados e extintos).
- `wordlist_wikipedia.txt` (2382 entradas) — variantes geradas (maiúsculas sem acentos,
  separadores `_`, `-` ou nenhum, `+` → `PLUS`/`MAIS`, `&` → `E`/`AND`, números `1`↔`01`,
  sufixos `_HD`/`_SD`; os sufixos de qualidade também são removidos para gerar a forma base).
- `nomes_grelha_vodafone.txt` (140 nomes) — grelha de canais Vodafone Portugal
  («Nova grelha de canais sem TV Box», abril/2025, canais RF/TDT e Canal Digital).
- `wordlist_grelha.txt` (1232 entradas) — variantes geradas a partir da grelha Vodafone.

> Nota: a lista do Scribd (`Grelha-Canais-Sem-Tv-Box`) não foi acessível porque o conteúdo
> está protegido por paywall/visualização condicionada. A grelha em PDF da Vodafone foi
> totalmente extraída e os seus nomes foram incluídos nas wordlists (revelaram os canais
> intermitentes `PANDA_BIGGS` e `PORTO_CANAL`).
