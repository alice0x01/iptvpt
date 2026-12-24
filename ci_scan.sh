#!/bin/bash
# ci_scan.sh - Varredura para GitHub Actions (CI)
# Testa todos os nomes das wordlists em /NOME/index.m3u8 e regista os canais
# que respondem HTTP 200 com conteudo HLS valido (body > 50 bytes).
#
# Uso: ./ci_scan.sh [BASE_URL] [concurrency] [wave_delay_s] [waves]
# Saidas:
#   canais_online.txt        - nomes com 200 + conteudo valido (ordenados, unicos)
#   resultados_ci_bruto.txt  - todos os testes (codigo, tamanho, nome, url)

BASE="${1:-http://50.7.120.34:8080}"
CONC="${2:-100}"
DELAY="${3:-0}"
WAVES="${4:-1}"

OUT="canais_online.txt"
TMP="resultados_ci_bruto.txt"
ALL=".ci_nomes_unicos.txt"

: > "$OUT"
: > "$TMP"
: > "$ALL"

# Junta as wordlists existentes (ignora comentarios/vazios), mantendo unicos
for wl in wordlist_expandida.txt wordlist_wikipedia.txt wordlist_grelha.txt; do
    if [ -f "$wl" ]; then
        grep -v '^\s*#' "$wl" | grep -v '^\s*$' >> "$ALL"
    fi
done
# Junta canais ja conhecidos (garante que sao sempre testados)
if [ -f canais_encontrados_v2.txt ]; then
    grep -v '^\s*#' canais_encontrados_v2.txt | grep -v '^\s*$' >> "$ALL"
fi
sort -u "$ALL" -o "$ALL"
total=$(wc -l < "$ALL")

echo "==> Base: $BASE"
echo "==> Candidatos unicos: $total"
echo "==> Concorrencia: $CONC | Ondas: $WAVES | Intervalo: ${DELAY}s"

export BASE TMP OUT

testar_ci() {
    local name="$1"
    local url="${BASE}/${name}/index.m3u8"
    local out code body_len
    out=$(curl -s -o /dev/null -w "%{http_code} %{size_download}" --max-time 25 --connect-timeout 10 "$url" 2>/dev/null)
    code="${out%% *}"; body_len="${out##* }"
    case "$body_len" in ''|*[!0-9]*) body_len=0 ;; esac
    echo "${code}  ${body_len}  ${name}  ${url}" >> "$TMP"
    if [ "$code" = "200" ] && [ "$body_len" -gt 50 ]; then
        echo "  [ONLINE] ${name}  (HTTP 200, ${body_len}B)"
        echo "${name}" >> "$OUT"
    elif [ "$code" = "200" ]; then
        echo "  [VAZIO/INTERM] ${name}  (HTTP 200, ${body_len}B)"
    fi
}
export -f testar_ci

for wave in $(seq 1 "$WAVES"); do
    echo "========== ONDA $wave / $WAVES =========="
    xargs -P "$CONC" -I {} bash -c 'testar_ci "$@"' _ {} < "$ALL"
    if [ "$wave" -lt "$WAVES" ]; then
        sleep "$DELAY"
    fi
done

sort -u "$OUT" -o "$OUT" 2>/dev/null || true
echo
echo "==> Canais ONLINE unicos: $(wc -l < "$OUT")"
echo "==> Lista:"
cat "$OUT"
echo
echo "==> Codigos HTTP:"
awk '{print $1}' "$TMP" | sort | uniq -c | sort -rn
echo "==> Resultado bruto: $TMP"
