#!/usr/bin/env python3
"""Gera iptv_online.m3u a partir de canais_online.txt (canais online neste momento)."""
import os

BASE = os.environ.get("IPTV_BASE", "http://50.7.120.34:8080")
INFILE = "canais_online.txt"
OUTFILE = "iptv_online.m3u"

DISPLAY = {
    "RTP_1": "RTP 1",
    "RTP_2": "RTP 2",
    "RTP_3": "RTP 3",
    "RTP_MEMORIA": "RTP Memória",
    "SIC": "SIC",
    "TVI": "TVI",
    "TVI_REALITY": "TVI Reality",
    "TVI_FICCAO": "TVI Ficção",
    "CANAL_11": "Canal 11",
    "AXN_BLACK": "AXN Black",
    "SPORT_TV_MAIS": "Sport TV Mais",
    "SPORTING_TV": "Sporting TV",
    "DISCOVERY": "Discovery",
    "PANDA_BIGGS": "Panda Biggs",
    "PORTO_CANAL": "Porto Canal",
}


def pretty(name: str) -> str:
    if name in DISPLAY:
        return DISPLAY[name]
    return " ".join(p.capitalize() for p in name.replace("-", "_").split("_") if p)


def main():
    names = []
    if os.path.exists(INFILE):
        with open(INFILE, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    names.append(line)
    names = sorted(set(names))

    with open(OUTFILE, "w", encoding="utf-8") as f:
        f.write("#EXTM3U\n")
        f.write("# Canais ONLINE nesta execucao da varredura (HTTP 200 + HLS valido)\n")
        f.write("# Servidor: %s\n" % BASE)
        for n in names:
            f.write("#EXTINF:-1,%s\n" % pretty(n))
            f.write("%s/%s/index.m3u8\n" % (BASE, n))
    print("Gerados %d canais em %s" % (len(names), OUTFILE))


if __name__ == "__main__":
    main()
