#!/bin/bash
# scan.sh - Varredura de canais Flussonic (paralela com xargs)
# Uso: ./scan.sh [BASE_URL] [wordlist] [concurrency]
# Exemplo: ./scan.sh http://50.7.120.34:8080 wordlist.txt 30

BASE="${1:-http://50.7.120.34:8080}"
WORDLIST="${2:-wordlist.txt}"
CONC="${3:-30}"
OUT="canais_encontrados.txt"
TMP="resultados_brutos.txt"

: > "$OUT"
: > "$TMP"

total=$(grep -cv '^\s*#' "$WORDLIST" | tail -1)
echo "==> Base: $BASE"
echo "==> Wordlist: $WORDLIST ($total entradas)"
echo "==> Concurrencia: $CONC"
echo "==> A varrer... (aguarde)"
echo

export BASE TMP OUT

testar_canal() {
    local name="$1"
    local url="${BASE}/${name}/index.m3u8"
    local code
    code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 8 --connect-timeout 5 "$url" 2>/dev/null)
    echo "${code}  ${name}  ${url}" >> "$TMP"
    if [ "$code" = "200" ]; then
        echo "  [ENCONTRADO] ${name}  (HTTP 200)"
        echo "${name}" >> "$OUT"
    fi
}
export -f testar_canal

grep -v '^\s*#' "$WORDLIST" | grep -v '^\s*$' | xargs -P "$CONC" -I {} bash -c 'testar_canal "$@"' _ {}

echo
echo "==> Varredura concluida."
echo "==> Canais encontrados (HTTP 200): $(wc -l < "$OUT")"
echo
if [ -s "$OUT" ]; then
    echo "--- Lista de canais encontrados ---"
    cat "$OUT"
    echo "-----------------------------------"
    echo "Guardado em: $OUT"
else
    echo "Nenhum canal encontrado com HTTP 200."
fi
echo "Resultado bruto guardado em: $TMP"
