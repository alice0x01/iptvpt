#!/usr/bin/env python3
"""Gera wordlist de nomes de canais (formato Flussonic: NOME_EM_MAIUSCULAS)
a partir de nomes brutos, criando variantes:
  - maiusculas sem acentos
  - separadores: _ , - , vazio
  - + -> PLUS / MAIS / (removido)
  - & -> E / AND / (removido)
  - numeros 1..9 -> tambem com zero a esquerda (01..09)
  - separacao letra-digito: TV1 -> TV_1 / TV_01 / TV1
  - parenteses: conteudo removido (ficam tokens)
  - sufixos de qualidade HD/SD/UHD/4K removidos da base + sufixos _HD/_SD
    (e, na forma base, _FHD/_4K/_UHD)
  - prefixos CANAL_ / TV_, sufixos _TV / _PORTUGAL / _PT / _INTERNACIONAL
  - com --extras: aliases/nomes antigos e combinacoes marca x descritor

Uso: python3 gerar_wordlist.py [--extras] [IN] [OUT]
Default: nomes_wikipedia.txt -> wordlist_wikipedia.txt
"""
import argparse
import re
import sys
import unicodedata
from itertools import product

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

# aliases, nomes antigos/alternativos e combinacoes marca x descritor
# (usados apenas com --extras, sobretudo na wordlist OSINT)
EXTRA_RAW_NAMES = [
    # aliases / nomes antigos / variantes de marca
    "CMTV", "CM TV", "CNN PT", "CNN Portugal", "TVI 24", "TVI24",
    "TVI 24 Horas", "TVI24 Horas", "AXN Black", "AXN White", "AXN Movies",
    "AXN Crime", "AXN Life", "AXN Black Portugal", "AXN Movies Portugal",
    "Sport TV +", "Sport TV Plus", "Sport TV Mais", "Sporting TV",
    "V+ TVI", "V+", "V Mais TVI", "V Mais", "Biggs", "Panda Biggs",
    "Canal 11", "Canal Q", "RTP Memória", "TVI Ficção", "TVI Reality",
    "SIC Radical", "SIC Notícias", "SIC Mulher", "SIC Caras", "SIC K",
    "SIC Replay", "SIC Alta Definição", "SIC Novelas", "SIC Internacional",
    "RTP Notícias", "RTP Internacional", "RTP África", "RTP Açores",
    "RTP Madeira", "RTP 1", "RTP 2", "RTP 3", "TVI Internacional",
    "Record News", "Record TV", "Globo", "Globo Portugal", "Eurosport 1",
    "Eurosport 2", "Eurosport", "Sport TV 1", "Sport TV 2", "Sport TV 3",
    "Sport TV 4", "Sport TV 5", "Sport TV 6", "Sport TV 7",
    "Sport TV 1 HD", "Sport TV 2 HD", "Sport TV 3 HD", "Sport TV 4 HD",
    "Sport TV 5 HD", "Sport TV 6 HD", "Sport TV 7 HD",
    # combinacoes marca x descritor plausiveis
    "SIC Mulher", "SIC Caras", "SIC Radical", "SIC Notícias", "SIC K",
    "SIC Replay", "SIC Alta Definição", "SIC Novelas", "SIC Ficção",
    "SIC Séries", "SIC Filmes", "SIC Documentários", "SIC Desporto",
    "SIC Internacional", "SIC Portugal", "SIC HD", "SIC SD",
    "TVI Ficção", "TVI Reality", "TVI Notícias", "TVI 24", "TVI Memória",
    "TVI Novelas", "TVI Séries", "TVI Filmes", "TVI Documentários",
    "TVI Desporto", "TVI Internacional", "TVI África", "TVI Portugal",
    "TVI HD", "TVI SD",
    "RTP Memória", "RTP Notícias", "RTP 1", "RTP 2", "RTP 3", "RTP 4",
    "RTP África", "RTP Açores", "RTP Madeira", "RTP Internacional",
    "RTP Desporto", "RTP Desporto 1", "RTP Desporto 2", "RTP Ficção",
    "RTP Séries", "RTP Filmes", "RTP Documentários", "RTP Play",
    "RTP Portugal", "RTP HD", "RTP SD",
    "SPORT TV 1", "SPORT TV 2", "SPORT TV 3", "SPORT TV 4",
    "SPORT TV 5", "SPORT TV 6", "SPORT TV 7", "SPORT TV Mais",
    "SPORT TV Plus", "SPORT TV Extra", "SPORT TV Premium",
    "SPORT TV Internacional", "SPORT TV Portugal", "SPORT TV HD",
]

MAX_LEN = 40
QUALITY_SUFFIXES = {"HD", "SD", "UHD", "4K", "FHD", "FULLHD"}
QUALITY_EXTRA = ("FHD", "4K", "UHD")
COUNTRY_SUFFIXES = ("PORTUGAL", "PT", "INTERNACIONAL")


def strip_accents(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


def expand_symbols(name: str):
    """Expande variantes de simbolos (+ e &) num nome bruto."""
    s = strip_accents(name).upper()
    slots = []
    for ch, alts in SYMBOL_VARIANTS.items():
        if ch in s:
            slots.append((ch, alts))
    if not slots:
        return [s]
    variants = [s]
    for ch, alts in slots:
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


def split_alpha_digit(tokens):
    """Gera tambem versoes com letras e digitos separados (TV1 -> TV_1)."""
    choices = []
    for t in tokens:
        parts = tuple(x for x in re.findall(r"[A-Z]+|[0-9]+", t) if x)
        opts = [(t,)] if not parts or len(parts) <= 1 else [(t,), parts]
        # se o token tiver so digitos ou so letras, fica igual
        uniq = []
        for o in opts:
            if o not in uniq:
                uniq.append(o)
        choices.append(uniq)
    out = []
    for combo in product(*choices):
        seq = []
        for part in combo:
            seq.extend(part)
        out.append(tuple(seq))
    # dedup preservando ordem
    return list(dict.fromkeys(out))


def slugs_from_tokens(tokens):
    out = set()
    for joiner in ("_", "-", ""):
        slug = joiner.join(tokens)
        if 0 < len(slug) <= MAX_LEN:
            out.add(slug)
    return out


def add_variant(out, s):
    if s and len(s) <= MAX_LEN:
        out.add(s)


def add_prefix_suffix_variants(out, underscore_slug):
    """Variantes de prefixo/sufixo sobre a forma com underscores."""
    s = underscore_slug
    if "_" not in s and "-" in s:
        return
    if not s:
        return
    for pref in ("CANAL_", "TV_"):
        if not s.startswith(pref):
            add_variant(out, pref + s)
    if not s.endswith("_TV"):
        add_variant(out, s + "_TV")
    for suf in COUNTRY_SUFFIXES:
        if not s.endswith("_" + suf):
            add_variant(out, s + "_" + suf)
    for suf in QUALITY_EXTRA:
        if not s.endswith("_" + suf):
            add_variant(out, s + "_" + suf)


def generate_variants(name, extras_mode=False):
    out = set()
    bases = [name]
    toks_name = tokenize(strip_accents(name).upper())
    # remove sufixo de qualidade (ex.: "RTP 1 HD" -> base "RTP 1")
    if len(toks_name) > 1 and toks_name[-1] in QUALITY_SUFFIXES:
        bases.append(" ".join(toks_name[:-1]))
    # qualidades no fim podem ser varias (ex.: "SIC HD HD")
    while len(toks_name) > 1 and toks_name[-1] in QUALITY_SUFFIXES:
        toks_name = toks_name[:-1]
        base_join = " ".join(toks_name)
        if base_join not in bases:
            bases.append(base_join)

    for base in bases:
        for expanded in expand_symbols(base):
            toks = tokenize(expanded)
            if not toks:
                continue
            # separa letras/digitos e gera variantes numericas
            for split_toks in split_alpha_digit(toks):
                for num_toks in number_variants(list(split_toks)):
                    for slug in slugs_from_tokens(list(num_toks)):
                        add_variant(out, slug)
                        for suf in ("_HD", "_SD"):
                            add_variant(out, slug + suf)
                    underscore = "_".join(num_toks)
                    if underscore:
                        add_variant(out, underscore)
                        add_prefix_suffix_variants(out, underscore)
                        for suf in ("_HD", "_SD"):
                            add_variant(out, underscore + suf)
    return out


def main():
    p = argparse.ArgumentParser(description="Gera variantes de nomes de canais para wordlist")
    p.add_argument("infile", nargs="?", default="nomes_wikipedia.txt")
    p.add_argument("outfile", nargs="?", default="wordlist_wikipedia.txt")
    p.add_argument("--extras", action="store_true",
                   help="inclui aliases/nomes antigos e combinacoes marca x descritor")
    args = p.parse_args()

    raw_names = []
    with open(args.infile, encoding="utf-8") as f:
        for line in f:
            line = re.sub(r"\s+", " ", line.strip())
            if not line or line.startswith("#"):
                continue
            raw_names.append(line)
    src_names = list(raw_names)
    if args.extras:
        raw_names.extend(EXTRA_RAW_NAMES)

    results = set()
    for name in raw_names:
        results |= generate_variants(name, args.extras)

    # limitar lixo: variantes so com digitos ou muito curtas (1 char) nao interessam
    results = sorted(r for r in results if r and len(r) >= 2)
    with open(args.outfile, "w", encoding="utf-8") as f:
        f.write("# Gerado automaticamente de %s por gerar_wordlist.py%s\n" % (
            args.infile, " (com --extras)" if args.extras else ""))
        f.write("# Variantes: maiusculas/sem acentos, separadores _ - vazio, +->PLUS/MAIS, &->E/AND, numeros 01..09, letra-digito, prefixos/sufixos, qualidade\n")
        f.write("# Total: %d entradas\n" % len(results))
        for r in results:
            f.write(r + "\n")
    print("Geradas %d entradas em %s a partir de %d nomes (%s)%s." % (
        len(results), args.outfile, len(src_names), args.infile,
        " + extras" if args.extras else ""))


if __name__ == "__main__":
    main()
