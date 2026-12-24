#!/usr/bin/env python3
"""scanner.py - Varredura assincrona e adaptativa de canais Flussonic.

Sem dependencias externas (so biblioteca padrao do Python).

Caracteristicas:
  - HTTP/1.1 com keep-alive (reutiliza ligacoes TCP entre pedidos)
  - Concorrencia adaptativa: aumenta se o servidor responder depressa,
    reduz se houver lentidao/timeouts (evita throttle do servidor)
  - Validacao rigorosa: HTTP 200 + corpo com cabecalho HLS `#EXTM3U`
  - Lista cumulativa: canais_online.txt so cresce (nunca remove canais);
    junta os canais ja existentes em canais_online.txt/iptv.m3u com os novos
  - Estado persistente (JSON): canais conhecidos e os que ja estiveram
    online sao testados sempre; os restantes (404 estaveis) sao testados
    por rotacao (ex.: --rotate 6 -> 1/6 por execucao, ciclo completo/dia)
  - Ondas (--waves): repete os nomes suspeitos (timeout/000, conhecidos
    ou que ja estiveram online) para apanhar canais intermitentes
"""

import argparse
import asyncio
import json
import os
import re
import sys
import time
from collections import Counter
from dataclasses import dataclass
from urllib.parse import urlsplit

from iptv_util import load_names, load_m3u_names, write_names_atomic

DEFAULT_WORDLISTS = [
    "wordlist_expandida.txt",
    "wordlist_wikipedia.txt",
    "wordlist_grelha.txt",
    "wordlist_osint.txt",
]
MAX_BODY = 4096


@dataclass(slots=True)
class Result:
    name: str
    code: str
    size: int
    lat: float
    ok: bool
    url: str


class Conn:
    __slots__ = ("reader", "writer", "closed", "reused")

    def __init__(self, reader, writer):
        self.reader = reader
        self.writer = writer
        self.closed = False
        self.reused = False

    def close(self):
        if not self.closed:
            self.closed = True
            try:
                self.writer.close()
            except Exception:
                pass


class HttpClient:
    """Pool simples de ligacoes keep-alive."""

    def __init__(self, scheme, host, port, host_header, connect_timeout, max_pool):
        self.scheme = scheme
        self.host = host
        self.port = port
        self.host_header = host_header
        self.connect_timeout = connect_timeout
        self.max_pool = max_pool
        self._idle = asyncio.Queue()

    async def _open(self):
        coro = asyncio.open_connection(self.host, self.port)
        reader, writer = await asyncio.wait_for(coro, timeout=self.connect_timeout)
        return Conn(reader, writer)

    async def acquire(self):
        try:
            conn = self._idle.get_nowait()
            conn.reused = True
            return conn
        except asyncio.QueueEmpty:
            conn = await self._open()
            conn.reused = False
            return conn

    def release(self, conn, reusable):
        if reusable and not conn.closed and self._idle.qsize() < self.max_pool:
            conn.reused = True
            self._idle.put_nowait(conn)
        else:
            conn.close()


async def http_get(conn, host_header, path):
    """Faz GET num Conn e devolve (code, body, size, reusable)."""
    req = (
        f"GET {path} HTTP/1.1\r\n"
        f"Host: {host_header}\r\n"
        "User-Agent: iptvpt-scanner/2.0\r\n"
        "Accept: */*\r\n"
        "Connection: keep-alive\r\n"
        "\r\n"
    ).encode("latin1")
    conn.writer.write(req)
    await conn.writer.drain()

    reader = conn.reader
    status_line = await reader.readline()
    if not status_line:
        raise ConnectionError("EOF no status")
    parts = status_line.decode("latin1").strip().split(" ", 2)
    if len(parts) < 2 or not parts[0].startswith("HTTP/"):
        raise ValueError("status invalido")
    version = parts[0]
    code = int(parts[1])

    headers = {}
    while True:
        line = await reader.readline()
        if not line:
            raise ConnectionError("EOF nos headers")
        if line in (b"\r\n", b"\n"):
            break
        k, _, v = line.decode("latin1").partition(":")
        headers[k.strip().lower()] = v.strip()

    reusable = True
    te = headers.get("transfer-encoding", "").lower()
    if "chunked" in te:
        chunks = []
        total = 0
        stored = 0
        while True:
            line = await reader.readline()
            if not line:
                raise ConnectionError("EOF chunk")
            size_s = line.split(b";", 1)[0].strip()
            size = int(size_s, 16)
            if size == 0:
                while True:
                    l = await reader.readline()
                    if l in (b"\r\n", b"\n", b""):
                        break
                break
            data = await reader.readexactly(size)
            total += size
            if stored < MAX_BODY:
                take = data[: MAX_BODY - stored]
                chunks.append(take)
                stored += len(take)
            await reader.readexactly(2)
        body = b"".join(chunks)
        size_dl = total
    elif "content-length" in headers:
        cl = int(headers["content-length"])
        if cl <= MAX_BODY:
            body = await reader.readexactly(cl)
        else:
            body = await reader.readexactly(MAX_BODY)
            rem = cl - MAX_BODY
            while rem > 0:
                chunk = await reader.read(min(65536, rem))
                if not chunk:
                    raise ConnectionError("EOF drain")
                rem -= len(chunk)
        size_dl = cl
    else:
        body = await reader.read(MAX_BODY)
        size_dl = len(body)
        reusable = False

    if headers.get("connection", "").lower() == "close":
        reusable = False
    if version == "HTTP/1.0" and headers.get("connection", "").lower() != "keep-alive":
        reusable = False
    return code, body, size_dl, reusable


HTTP_PATHS = ["index.m3u8", "playlist.m3u8"]


async def fetch_one(name, http, sem, timeout, base):
    """Testa /NOME/index.m3u8 e, em fallback, /NOME/playlist.m3u8."""
    url_index = f"{base}/{name}/index.m3u8"
    t0 = time.perf_counter()
    best = None
    async with sem:
        for fname in HTTP_PATHS:
            path = f"/{name}/{fname}"
            url = f"{base}{path}"
            for attempt in range(2):
                try:
                    conn = await http.acquire()
                except (asyncio.TimeoutError, OSError, EOFError):
                    r = Result(name, "000", 0, time.perf_counter() - t0, False, url)
                    if best is None or (best.code == "000" and r.code != "000"):
                        best = r
                    break
                reused = conn.reused
                try:
                    code, body, size_dl, reusable = await asyncio.wait_for(
                        http_get(conn, http.host_header, path), timeout=timeout
                    )
                    lat = time.perf_counter() - t0
                    http.release(conn, reusable)
                    ok = code == 200 and b"#EXTM3U" in body
                    r = Result(name, str(code), size_dl, lat, ok, url)
                    if best is None or (r.ok and not best.ok):
                        best = r
                    break
                except asyncio.TimeoutError:
                    conn.close()
                    r = Result(name, "000", 0, time.perf_counter() - t0, False, url)
                    if best is None:
                        best = r
                    break
                except (OSError, EOFError, ValueError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
                    conn.close()
                    if reused and attempt == 0:
                        continue
                    r = Result(name, "000", 0, time.perf_counter() - t0, False, url)
                    if best is None:
                        best = r
                    break
            if best and best.ok:
                return best
            if best and best.code == "000":
                break
    if best is not None:
        return best
    return Result(name, "000", 0, time.perf_counter() - t0, False, url_index)


def merge_result(old, new):
    if old is None:
        return new
    if new.ok:
        return new
    if old.ok:
        return old
    if old.code == "000" and new.code != "000":
        return new
    return old


def load_state(path):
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
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, separators=(",", ":"), sort_keys=True)
    os.replace(tmp, path)


async def run_pass(names, http, conc, args, result_map, label):
    pending = names
    total = len(names)
    pos = 0
    done = 0
    while pos < total:
        batch_size = max(1, conc * 3)
        batch = pending[pos : pos + batch_size]
        pos += len(batch)
        sem = asyncio.Semaphore(max(1, conc))
        results = await asyncio.gather(
            *(fetch_one(n, http, sem, args.timeout, args.base_url) for n in batch)
        )
        for r in results:
            old = result_map.get(r.name)
            result_map[r.name] = merge_result(old, r)
        done += len(batch)

        codes = Counter(r.code for r in results)
        timeouts = codes.get("000", 0)
        lats = sorted(r.lat for r in results if r.code != "000")
        slow = sum(1 for r in results if r.code != "000" and r.lat > args.slow_threshold)
        n = len(results)
        p90 = lats[int(0.9 * (len(lats) - 1))] if lats else 0.0
        old_conc = conc
        if timeouts / n > 0.25 or slow / n > 0.35:
            conc = max(args.min_conc, int(conc * 0.6))
        elif timeouts / n <= 0.02 and slow / n <= 0.05 and p90 < args.slow_threshold * 0.5:
            conc = min(args.max_conc, conc + max(2, conc // 4))

        ok_n = sum(1 for r in results if r.ok)
        print(
            f"  {label} {done}/{total}  conc={conc}"
            + (f" (era {old_conc})" if conc != old_conc else "")
            + f"  p90={p90:.2f}s  ok={ok_n}  000={timeouts}  lentos={slow}",
            flush=True,
        )
    return conc


async def async_main(args):
    u = urlsplit(args.base)
    scheme = u.scheme or "http"
    if scheme != "http":
        print("ERRO: apenas http e suportado", file=sys.stderr)
        return 2
    host = u.hostname
    port = u.port or 80
    host_header = u.netloc
    base = args.base.rstrip("/")

    known = load_names([args.known_file]) if args.known_file else set()
    # Lista cumulativa HTTP: tudo o que ja foi descoberto por HTTP
    # (canais_online.txt + entradas HTTP do iptv.m3u; entradas RTSP/RTMP nao contam)
    discovered_prev = load_names([args.out]) | load_m3u_names(args.m3u, {"http"})
    known |= discovered_prev
    all_names = load_names(args.wordlists) | known

    state = load_state(args.state)
    prev_names = state.get("names", {})
    state["runs"] = int(state.get("runs", 0)) + 1

    ever_ok = {n for n, info in prev_names.items() if info.get("lo")}
    untested = {n for n in all_names if n not in prev_names}
    always = (known | ever_ok) & (all_names | known)

    rotate = args.rotate
    if args.slot is None or args.slot == "auto":
        slot = (state["runs"] - 1) % rotate if rotate > 0 else 0
    else:
        slot = int(args.slot)
        if rotate > 0:
            slot %= rotate

    if args.full or rotate <= 0:
        selected = set(all_names) | known
        mode = "completa"
    else:
        others = sorted((all_names | known) - always - untested)
        rotated = {n for i, n in enumerate(others) if i % rotate == slot}
        selected = always | untested | rotated
        mode = f"rotacao slot {slot + 1}/{rotate} (+ {len(always)} fixos, {len(untested)} novos)"

    def priority(n):
        info = prev_names.get(n, {})
        if n in known:
            return 0
        if info.get("lo"):
            return 1
        if info.get("c") == "000":
            return 2
        return 3

    candidates = sorted(selected, key=lambda n: (priority(n), n))

    print(f"==> Base: {base}")
    print(f"==> Candidatos: {len(candidates)} (universo {len(all_names)}, modo: {mode})")
    print(
        f"==> Concorrencia inicial: {args.conc} (min {args.min_conc}, max {args.max_conc})"
        f" | timeout {args.timeout}s | ondas {args.waves}"
    )

    http = HttpClient(
        scheme, host, port, host_header, args.connect_timeout, max(2, args.max_conc * 2)
    )
    result_map = {}
    conc = args.conc
    conc = await run_pass(candidates, http, conc, args, result_map, "onda 1")

    for wave in range(2, args.waves + 1):
        suspicious = []
        for n in candidates:
            r = result_map.get(n)
            if r is None or r.ok:
                continue
            info = prev_names.get(n, {})
            if (
                r.code == "000"
                or n in known
                or info.get("lo")
                or info.get("c") == "000"
                or r.code in ("401", "403", "429")
                or (len(r.code) == 3 and r.code.startswith("3"))
                or (r.code == "200" and not r.ok)
            ):
                suspicious.append(n)
        if not suspicious:
            break
        if args.delay > 0:
            await asyncio.sleep(args.delay)
        print(f"==> Onda {wave}/{args.waves}: a re-testar {len(suspicious)} nomes suspeitos", flush=True)
        conc = await run_pass(suspicious, http, conc, args, result_map, f"onda {wave}")

    # Guardar resultados: canais_online.txt e cumulativo (nunca remove canais)
    now = int(time.time())
    online_now = sorted(n for n, r in result_map.items() if r.ok)
    novos = sorted(set(online_now) - discovered_prev)
    cumulative = sorted(discovered_prev | set(online_now))
    write_names_atomic(args.out, cumulative)

    with open(args.results, "w", encoding="utf-8") as f:
        for n in sorted(result_map):
            r = result_map[n]
            f.write(f"{r.code}  {r.size}  {n}  {r.url}  {r.lat:.2f}\n")

    names_state = state["names"]
    for n, r in result_map.items():
        e = names_state.setdefault(n, {})
        e["c"] = r.code
        e["l"] = round(r.lat, 3)
        e["s"] = r.size
        e["t"] = now
        if r.ok:
            e["ok"] = 1
            e["lo"] = now
        else:
            e["ok"] = 0
        e["http"] = 1 if r.ok else 0
    save_state(args.state, state)

    codes = Counter(r.code for r in result_map.values())
    print()
    print(f"==> Online agora: {len(online_now)} canais")
    for n in online_now:
        print(f"  {n}")
    if novos:
        print(f"==> NOVOS canais descobertos ({len(novos)}):")
        for n in novos:
            print(f"  [NOVO] {n}")
    else:
        print("==> Nenhum canal novo descoberto nesta execucao.")
    print(f"==> Lista cumulativa {args.out}: {len(cumulative)} canais (nunca remove canais)")
    print("==> Codigos HTTP:")
    for code, cnt in codes.most_common():
        print(f"  {cnt:6d}  {code}")
    print(f"==> Bruto: {args.results} | Online: {args.out} | Estado: {args.state}")
    return 0


def main():
    p = argparse.ArgumentParser(description="Varredura assincrona de canais Flussonic")
    p.add_argument("--base", default=os.environ.get("IPTV_BASE", "http://50.7.120.34:8080"))
    p.add_argument("--wordlists", nargs="+", default=DEFAULT_WORDLISTS)
    p.add_argument("--known-file", default="canais_encontrados_v2.txt")
    p.add_argument("--m3u", default="iptv.m3u", help="playlist principal (canais ja descobertos)")
    p.add_argument("--state", default="scan_state.json")
    p.add_argument("--out", default="canais_online.txt")
    p.add_argument("--results", default="resultados_ci_bruto.txt")
    p.add_argument("--conc", type=int, default=60, help="concorrencia inicial")
    p.add_argument("--min-conc", type=int, default=5)
    p.add_argument("--max-conc", type=int, default=150)
    p.add_argument("--timeout", type=float, default=25.0)
    p.add_argument("--connect-timeout", type=float, default=10.0)
    p.add_argument("--slow-threshold", type=float, default=3.0)
    p.add_argument("--waves", type=int, default=1)
    p.add_argument("--delay", type=float, default=0.0, help="pausa entre ondas (s)")
    p.add_argument("--rotate", type=int, default=6, help="0 desliga rotacao (testa tudo)")
    p.add_argument("--slot", default="auto", help="auto ou inteiro 0..rotate-1")
    p.add_argument("--full", action="store_true", help="testa todos os nomes (ignora rotacao)")
    args = p.parse_args()
    args.base_url = args.base.rstrip("/")
    try:
        rc = asyncio.run(async_main(args))
    except KeyboardInterrupt:
        rc = 130
    sys.exit(rc)


if __name__ == "__main__":
    main()
