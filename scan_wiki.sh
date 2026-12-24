#!/bin/bash
# scan_wiki.sh - Varredura com a wordlist gerada da Wikipedia
# Uso: ./scan_wiki.sh [BASE_URL] [wordlist] [concurrency]
BASE="${1:-http://50.7.120.34:8080}"
WORDLIST="${2:-wordlist_wikipedia.txt}"
CONC="${3:-50}"
OUT="${4:-resultados_wiki_validos.txt}"
TMP="${5:-resultados_wiki_bruto.txt}"
: > "$OUT"
: > "$TMP"
total=$(grep -cv '^\s*#' "$WORDLIST" | tail -1)
echo "==> Base: $BASE | Wordlist: $WORDLIST ($total) | Conc: $CONC"
export BASE TMP OUT

testar_wiki() {
    local name="$1"
    local url="${BASE}/${name}/index.m3u8"
    local out code body_len
    out=$(curl -s -o /dev/null -w "%{http_code} %{size_download}" --max-time 25 --connect-timeout 10 "$url" 2>/dev/null)
    code="${out%% *}"; body_len="${out##* }"
    case "$body_len" in ''|*[!0-9]*) body_len=0 ;; esac
    echo "${code}  ${body_len}  ${name}" >> "$TMP"
    if [ "$code" = "200" ] && [ "$body_len" -gt 50 ]; then
        echo "  [VALIDO] ${name}  HTTP 200  body=${body_len}B"
        echo "${name}" >> "$OUT"
    elif [ "$code" = "200" ]; then
        echo "  [VAZIO/INTERM] ${name}  HTTP 200  body=${body_len}B"
    fi
}
export -f testar_wiki

grep -v '^\s*#' "$WORDLIST" | grep -v '^\s*$' | xargs -P "$CONC" -I {} bash -c 'testar_wiki "$@"' _ {}

echo "==> Concluido. Validos unicos: $(sort -u "$OUT" | wc -l)"
sort -u "$OUT"
echo "==> Codigos HTTP:"
awk '{print $1}' "$TMP" | sort | uniq -c | sort -rn
echo "==> Bruto: $TMP | Validos: $OUT"
