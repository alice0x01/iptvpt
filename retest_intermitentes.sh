#!/bin/bash
# retest_intermitentes.sh - Re-testa entradas que deram 000 (falha de ligacao)
# Uso: ./retest_intermitentes.sh [ficheiro_nomes] [tentativas] [timeout_s] [concorrencia]
NAMES="${1:-nomes_retest.txt}"
TRIES="${2:-3}"
TMO="${3:-15}"
CONC="${4:-10}"
BASE="http://50.7.120.34:8080"

echo "==> Re-testando $(grep -cve '^\s*$' "$NAMES") nomes, $TRIES tentativas, ${TMO}s timeout, conc ${CONC}"
export TRIES TMO BASE

testar_retest() {
    local name="$1"
    local best="000" bestlen=0 out code blen i
    for i in $(seq 1 "$TRIES"); do
        out=$(curl -s -o /dev/null -w "%{http_code} %{size_download}" --max-time "$TMO" --connect-timeout 8 "${BASE}/${name}/index.m3u8" 2>/dev/null)
        code="${out%% *}"; blen="${out##* }"
        case "$blen" in ''|*[!0-9]*) blen=0 ;; esac
        if [ "$code" = "200" ] && [ "$blen" -gt 50 ]; then
            best="$code"; bestlen="$blen"; break
        fi
        [ "$code" != "000" ] && { best="$code"; bestlen="$blen"; }
        sleep 1
    done
    echo "${best}  ${bestlen}  ${name}"
}
export -f testar_retest

grep -v '^\s*$' "$NAMES" | xargs -P "$CONC" -I {} bash -c 'testar_retest "$@"' _ {}
