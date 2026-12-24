#!/usr/bin/env python3
"""Gera wordlist de nomes de canais (formato Flussonic: NOME_EM_MAIUSCULAS)
a partir de nomes brutos, criando variantes:
  - maiusculas sem acentos
  - separadores: _ , - , vazio
  - + -> PLUS / MAIS / (removido)
  - & -> E / AND / (removido)
  - numeros 1..9 -> tambem com zero a esquerda (01..09)
  - parenteses: conteudo removido (ficam tokens)
  - sufixos de qualidade HD/SD/UHD/4K removidos da base + sufixos _HD/_SD
  - numeros de grelha (S4, S10...) nao entram (tratamento de nomes brutos)

Uso: python3 gerar_wordlist.py [IN] [OUT]
Default: nomes_wikipedia.txt -> wordlist_wikipedia.txt
"""
import re
import sys
import unicodedata
from itertools import product

IN = sys.argv[1] if len(sys.argv) > 1 else "nomes_wikipedia.txt"
OUT = sys.argv[2] if len(sys.argv) > 2 else "wordlist_wikipedia.txt"

# substituicoes de simbolos antes da tokenizacao
SYMBOL_VARIANTS = {
    "+": ["PLUS", "MAIS", ""],
    "&": ["E", "AND", ""],
    "!": [""],
    ".": [""],
    ":": [""],
    ",": [""],
    "(": [" "],
    ")": [" "],
    "/": [" "],
    "'": [""],
    "’": [""],
}

MAX_LEN = 40
QUALITY_SUFFIXES = {"HD", "SD", "UHD", "4K", "FHD", "FULLHD"}


def strip_accents(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


def expand_symbols(name: str):
    """Expande variantes de simbolos (+ e &) num nome bruto."""
    s = strip_accents(name).upper()
    slots = []
    for ch, alts in SYMBOL_VARIANTS.items():
        if ch in s:
            slots.append(alts)
    if not slots:
        return [s]
    variants = [s]
    for alts in slots:
        new_variants = []
        for v in variants:
            for alt in alts:
                new_variants.append(v.replace(ch, alt))
        variants = new_variants
    return list(dict.fromkeys(variants))


def tokenize(s: str):
    return [t for t in re.split(r"[^A-Z0-9]+", s) if t]


def number_variants(tokens):
    choices = []
    for t in tokens:
        opts = [t]
        if t.isdigit() and 1 <= int(t) <= 9:
            opts.append(t.zfill(2))
        choices.append(opts)
    return list(product(*choices))


def slugs_from_tokens(tokens):
    out = set()
    for joiner in ("_", "-", ""):
        slug = joiner.join(tokens)
        if 0 < len(slug) <= MAX_LEN:
            out.add(slug)
    return out


def main():
    raw_names = []
    with open(IN, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            raw_names.append(line)

    results = set()
    for name in raw_names:
        # base + eventual remocao de sufixo de qualidade (HD/SD/UHD/4K...)
        bases = [name]
        toks_name = tokenize(strip_accents(name).upper())
        if len(toks_name) > 1 and toks_name[-1] in QUALITY_SUFFIXES:
            bases.append(" ".join(toks_name[:-1]))

        for base in bases:
            for expanded in expand_symbols(base):
                toks = tokenize(expanded)
                if not toks:
                    continue
                for num_toks in number_variants(toks):
                    for slug in slugs_from_tokens(list(num_toks)):
                        results.add(slug)
                        for suf in ("_HD", "_SD"):
                            if len(slug) + len(suf) <= MAX_LEN:
                                results.add(slug + suf)

    results = sorted(r for r in results if r)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("# Gerado automaticamente de %s por gerar_wordlist.py\n" % IN)
        f.write("# Variantes: maiusculas/sem acentos, separadores _ - vazio, +->PLUS/MAIS, &->E/AND, numeros 01..09, sufixos _HD/_SD\n")
        f.write("# Total: %d entradas\n" % len(results))
        for r in results:
            f.write(r + "\n")
    print("Geradas %d entradas em %s a partir de %d nomes (%s)." % (len(results), OUT, len(raw_names), IN))


if __name__ == "__main__":
    main()
