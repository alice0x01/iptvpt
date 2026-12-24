#!/usr/bin/env python3
"""Utilidades comuns para listas de canais (HTTP/RTSP/RTMP).

Regra do projeto: as listas sao cumulativas e NUNCA removem canais.
"""
import os
import re
from urllib.parse import urlsplit

NAME_RE = re.compile(r"^[A-Za-z0-9_.+-]+$")


def load_names(files):
    """Le nomes (um por linha, ignora comentarios/linhas vazias) de um ou mais ficheiros."""
    if isinstance(files, str):
        files = [files]
    names = set()
    for fn in files:
        if not fn or not os.path.exists(fn):
            continue
        with open(fn, encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if s and not s.startswith("#"):
                    names.add(s)
    return names


def write_names_atomic(path, names):
    """Escreve lista ordenada de nomes de forma atomica."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for n in sorted(names):
            f.write(n + "\n")
    os.replace(tmp, path)


def channel_from_url(line):
    """Extrai o nome do canal de um URL M3U (http/rtsp/rtmp) ou devolve None.

    Exemplos:
      http://host:8080/RTP_1/index.m3u8   -> RTP_1
      rtsp://host:554/RTP_1               -> RTP_1
      rtmp://host:1935//RTP_1             -> RTP_1
    """
    s = (line or "").strip()
    if not s or s.startswith("#") or "://" not in s:
        return None
    scheme, rest = s.split("://", 1)
    scheme = scheme.lower()
    rest = rest.split("?", 1)[0].split("#", 1)[0]
    if "/" not in rest:
        return None
    host, path = rest.split("/", 1)
    if not host:
        return None
    path = path.lstrip("/")
    if not path:
        return None
    seg = path.split("/", 1)[0]
    if not NAME_RE.match(seg):
        return None
    if scheme in ("http", "https"):
        return seg
    if scheme in ("rtsp", "rtmp"):
        return seg
    return seg


def normalize_scheme(url):
    if "://" not in url:
        return ""
    scheme = url.split("://", 1)[0].lower()
    if scheme in ("http", "https"):
        return "http"
    if scheme in ("rtsp", "rtmp"):
        return scheme
    return scheme


def load_m3u_entries(path):
    """Devolve pares (nome, scheme_normalizado) das linhas URL de um M3U."""
    out = []
    if not path or not os.path.exists(path):
        return out
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith("#"):
                    continue
                name = channel_from_url(s)
                if name:
                    out.append((name, normalize_scheme(s)))
    except OSError:
        pass
    return out


def load_m3u_names(path, schemes=None):
    """Nomes de canais presentes num M3U, opcionalmente filtrados por protocolo."""
    names = set()
    for name, scheme in load_m3u_entries(path):
        if schemes is None or scheme in schemes:
            names.add(name)
    return names


def host_from_base(base):
    u = urlsplit(base)
    return u.hostname or "50.7.120.34"


def rtsp_url(host, name, port=554):
    return f"rtsp://{host}:{port}/{name}"


def rtmp_url(host, name, port=1935):
    # Flussonic reproduz RTMP com app vazio: URL com barra dupla //NOME
    return f"rtmp://{host}:{port}//{name}"


def http_url(base, name):
    return f"{base.rstrip('/')}/{name}/index.m3u8"


def load_state(path):
    import json
    try:
        with open(path, encoding="utf-8") as f:
            st = json.load(f)
        if not isinstance(st, dict):
            raise ValueError
        st.setdefault("runs", 0)
        st.setdefault("names", {})
        return st
    except Exception:
        return {"runs": 0, "names": {}}


def save_state(path, state):
    import json
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, separators=(",", ":"), sort_keys=True)
    os.replace(tmp, path)
