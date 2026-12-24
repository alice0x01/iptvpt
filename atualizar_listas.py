#!/usr/bin/env python3
"""Atualiza as listas de canais de forma cumulativa (NUNCA remove canais).

- Le canais_online.txt (HTTP), canais_rtsp.txt e canais_rtmp.txt (protocolos)
- Gera iptv_online.m3u com todos os canais descobertos (cumulativo), preferindo
  sempre o URL HTTP quando o canal funciona por HTTP, senao RTSP, senao RTMP
- Acrescenta ao iptv.m3u principal apenas os canais que ainda nao constam,
  preservando intactas todas as linhas existentes (nunca remove nem edita)
"""

import argparse
import os

from iptv_util import (
    channel_from_url,
    host_from_base,
    http_url,
    load_m3u_names,
    rtmp_url,
    rtsp_url,
    write_names_atomic,
)

BASE = os.environ.get("IPTV_BASE", "http://50.7.120.34:8080")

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


def pretty(name):
    if name in DISPLAY:
        return DISPLAY[name]
    return " ".join(p.capitalize() for p in name.replace("-", "_").split("_") if p)


def read_names(path):
    names = set()
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if s and not s.startswith("#"):
                    names.add(s)
    return sorted(names)


def channel_ids(text):
    ids = set()
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        name = channel_from_url(s)
        if name:
            ids.add(name)
    return ids


def write_atomic(path, content):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(content)
    os.replace(tmp, path)


def build_urls(http_names, rtsp_names, rtmp_names, base):
    """Mapa nome -> melhor URL (preferencia: HTTP > RTSP > RTMP)."""
    host = host_from_base(base)
    urls = {}
    protos = {}
    for n in sorted(http_names):
        urls[n] = http_url(base, n)
        protos[n] = "http"
    for n in sorted(rtsp_names):
        if n not in urls:
            urls[n] = rtsp_url(host, n)
            protos[n] = "rtsp"
    for n in sorted(rtmp_names):
        if n not in urls:
            urls[n] = rtmp_url(host, n)
            protos[n] = "rtmp"
    return urls, protos


def build_online_m3u(urls, base):
    lines = [
        "#EXTM3U",
        "# Canais descobertos (lista cumulativa; nunca remove canais)",
        f"# Servidor: {base}",
        "",
    ]
    for n in sorted(urls):
        lines.append(f"#EXTINF:-1,{pretty(n)}")
        lines.append(urls[n])
    return "\n".join(lines) + "\n"


def append_to_main_m3u(names, main_path, urls):
    """Acrescenta ao iptv.m3u apenas os nomes ainda nao presentes."""
    if os.path.exists(main_path):
        with open(main_path, encoding="utf-8", newline="") as f:
            content = f.read()
    else:
        content = "#EXTM3U\n"

    current = channel_ids(content)
    existing = {x.upper() for x in current}
    added = []
    for n in names:
        if n.upper() in existing:
            continue
        existing.add(n.upper())
        added.append(n)

    if not added:
        print(f"{main_path}: sem canais novos (mantidos {len(current)} canais)")
        return added

    nl = "\r\n" if "\r\n" in content else "\n"
    if not content.endswith(("\n", "\r")):
        content += nl
    if "# DESCOBERTOS AUTOMATICAMENTE" not in content:
        content += nl
        content += "# DESCOBERTOS AUTOMATICAMENTE (adicionados pela varredura; nunca removidos)" + nl
    for n in added:
        content += f"#EXTINF:-1,{pretty(n)} (novo){nl}"
        content += f"{urls[n]}{nl}"

    write_atomic(main_path, content)
    print(f"{main_path}: adicionados {len(added)} canais novos: {', '.join(added)}")
    return added


def main():
    p = argparse.ArgumentParser(description="Atualiza listas de canais (cumulativo, nunca remove)")
    p.add_argument("--base", default=BASE)
    p.add_argument("--in", dest="infile", default="canais_online.txt")
    p.add_argument("--rtsp-in", dest="rtsp_infile", default="canais_rtsp.txt")
    p.add_argument("--rtmp-in", dest="rtmp_infile", default="canais_rtmp.txt")
    p.add_argument("--online-out", default="iptv_online.m3u")
    p.add_argument("--main", default="iptv.m3u")
    args = p.parse_args()
    base = args.base.rstrip("/")

    http_names = read_names(args.infile)
    rtsp_names = read_names(args.rtsp_infile)
    rtmp_names = read_names(args.rtmp_infile)
    urls, protos = build_urls(http_names, rtsp_names, rtmp_names, base)
    all_names = sorted(urls)

    write_atomic(args.online_out, build_online_m3u(urls, base))
    print(
        f"{args.online_out}: {len(all_names)} canais (lista cumulativa; "
        f"HTTP={sum(1 for p in protos.values() if p == 'http')}, "
        f"RTSP={sum(1 for p in protos.values() if p == 'rtsp')}, "
        f"RTMP={sum(1 for p in protos.values() if p == 'rtmp')})"
    )

    added = append_to_main_m3u(all_names, args.main, urls)
    total = 0
    if os.path.exists(args.main):
        with open(args.main, encoding="utf-8") as f:
            total = len(channel_ids(f.read()))
    print(f"{args.main}: {total} canais no total (adicionados agora: {len(added)})")


if __name__ == "__main__":
    main()
