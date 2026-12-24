#!/bin/bash
# scan_v2.sh - Varredura aprofundada de canais Flussonic
# Uso: ./scan_v2.sh [BASE_URL] [wordlist] [concurrency] [waves] [delay_between_waves_s]
#
# Características:
#   - Múltiplas ondas (waves) com intervalo, para capturar canais intermitentes
#   - Testa múltiplos formatos por nome: /NOME/index.m3u8, /NOME/, /NOME.m3u8, /NOME.ts, /NOME
#   - Deteta corpo vazio (200 mas sem conteúdo HLS) vs conteúdo válido
#   - Paralelismo com xargs -P
#   - Guarda resultados brutos e lista final de confirmados

BASE="${1:-http://50.7.120.34:8080}"
WORDLIST="${2:-wordlist_expandida.txt}"
CONC="${3:-40}"
WAVES="${4:-3}"
DELAY="${5:-5}"

FORMATS=("index.m3u8" "" "m3u8" "ts" "")
OUT="canais_encontrados_v2.txt"
TMP="resultados_v2_bruto.txt"
VALID_TMP="resultados_v2_valido.txt"

: > "$OUT"
: > "$TMP"
: > "$VALID_TMP"

total=$(grep -cv '^\s*#' "$WORDLIST" | tail -1)
echo "==> Base: $BASE"
echo "==> Wordlist: $WORDLIST ($total entradas)"
echo "==> Formatos por nome: ${FORMATS[*]}"
echo "==> Concurrencia: $CONC  |  Ondas: $WAVES  |  Intervalo: ${DELAY}s"
echo

export BASE TMP VALID_TMP OUT

testar_um() {
    local name="$1"
    local fmt="$2"
    local url
    if [ -z "$fmt" ]; then
        url="${BASE}/${name}"
    elif [ "$fmt" = "index.m3u8" ]; then
        url="${BASE}/${name}/${fmt}"
    elif [[ "$fmt" == *.* ]]; then
        url="${BASE}/${name}.${fmt}"
    else
        url="${BASE}/${name}/${fmt}"
    fi
    local out code body_len
    out=$(curl -s -o /dev/null -w "%{http_code} %{size_download}" --max-time 25 --connect-timeout 10 "$url" 2>/dev/null)
    code="${out%% *}"; body_len="${out##* }"
    case "$body_len" in ''|*[!0-9]*) body_len=0 ;; esac
    echo "${code}  ${body_len}  ${name}  ${fmt:-raiz}  ${url}" >> "$TMP"
    if [ "$code" = "200" ] && [ "$body_len" -gt 50 ]; then
        echo "  [VALIDO] ${name}  (fmt=${fmt:-raiz})  HTTP 200  body=${body_len}B"
        echo "${name}|${fmt:-raiz}|${url}" >> "$VALID_TMP"
        echo "${name}" >> "$OUT"
    elif [ "$code" = "200" ] && [ "$body_len" -le 50 ]; then
        echo "  [VAZIO/INTERM] ${name}  (fmt=${fmt:-raiz})  HTTP 200  body=${body_len}B  (offline/intermitente)"
    fi
}
export -f testar_um

for wave in $(seq 1 "$WAVES"); do
    echo "==================== ONDA $wave / $WAVES ===================="
    # Gera todas as combinacoes nome+formato e passa por xargs
    grep -v '^\s*#' "$WORDLIST" | grep -v '^\s*$' | while IFS= read -r name; do
        for fmt in "${FORMATS[@]}"; do
            echo "${name}|${fmt}"
        done
    done | xargs -P "$CONC" -I {} bash -c 'IFS="|" read -r n f <<< "$1"; testar_um "$n" "$f"' _ {}
    echo "    ... onda $wave concluida"
    if [ "$wave" -lt "$WAVES" ]; then
        echo "    Aguardando ${DELAY}s antes da proxima onda..."
        sleep "$DELAY"
    fi
done

echo
echo "==> Varredura concluida."
echo "==> Canais VALIDOS (HTTP 200 + corpo > 50B): $(sort -u "$OUT" 2>/dev/null | wc -l)"
echo
if [ -s "$OUT" ]; then
    echo "--- Canais validados (unicos) ---"
    sort -u "$OUT"
    echo "---------------------------------"
    echo "Guardado em: $OUT"
else
    echo "Nenhum canal valido encontrado."
fi
echo
echo "==> Resumo por codigo HTTP (todas as ondas, todos os formatos):"
awk '{print $1}' "$TMP" | sort | uniq -c | sort -rn
echo
echo "==> Resultados brutos: $TMP"
echo "==> Resultados validos: $VALID_TMP"
