#!/usr/bin/env python3
"""scanner_stream.py - Varredura assincrona de canais Flussonic por RTSP ou RTMP.

Sem dependencias externas (so biblioteca padrao do Python).

Protocolos:
  --protocol rtsp : DESCRIBE rtsp://HOST:554/NOME -> 200 OK + SDP (v=0, m=)
  --protocol rtmp : handshake/connect/createStream/play em rtmp://HOST:1935
                    (app vazio, playpath NOME; URL de reproducao rtmp://HOST:1935//NOME)
                    -> onStatus Play.Reset/Play.Start = valido; _error 404 = ausente

Caracteristicas:
  - Concorrencia adaptativa (reduz se houver lentidao/timeouts)
  - Estado persistente proprio (scan_state_rtsp.json / scan_state_rtmp.json)
  - Rotacao de nomes 404 estaveis (--rotate 6 por omissao) + fixos (conhecidos,
    ja vistos online, novos)
  - Ondas para re-testar suspeitos (timeout/401/403/3xx/erros)
  - Lista cumulativa por protocolo (canais_rtsp.txt / canais_rtmp.txt): so cresce,
    nunca remove canais
"""

import argparse
import asyncio
import os
import struct
import sys
import time
from collections import Counter
from dataclasses import dataclass

from iptv_util import (
    load_names,
    load_m3u_names,
    load_state,
    save_state,
    write_names_atomic,
    rtsp_url,
    rtmp_url,
)

DEFAULT_WORDLISTS = [
    "wordlist_expandida.txt",
    "wordlist_wikipedia.txt",
    "wordlist_grelha.txt",
    "wordlist_osint.txt",
]
DEFAULT_HOST = "50.7.120.34"


@dataclass(slots=True)
class Result:
    name: str
    code: str
    size: int
    lat: float
    ok: bool
    url: str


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


# ---------------------------------------------------------------------------
# RTSP
# ---------------------------------------------------------------------------

async def _probe_rtsp(name, host, port, timeout, connect_timeout):
    url = rtsp_url(host, name, port)
    t0 = time.perf_counter()
    writer = None
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=connect_timeout
        )
        req = (
            f"DESCRIBE {url} RTSP/1.0\r\n"
            "CSeq: 1\r\n"
            "Accept: application/sdp\r\n"
            "User-Agent: iptvpt-scanner/3.0\r\n"
            "\r\n"
        ).encode("latin1")
        writer.write(req)
        await writer.drain()

        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=timeout)
        lines = head.decode("latin1", "replace").split("\r\n")
        status = lines[0].split()
        if len(status) < 2 or not status[0].startswith("RTSP/"):
            return Result(name, "000", 0, time.perf_counter() - t0, False, url)
        code = status[1]
        headers = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        body = b""
        if code == "200":
            cl = 0
            try:
                cl = int(headers.get("content-length", "0"))
            except ValueError:
                cl = 0
            if cl > 0:
                body = await asyncio.wait_for(reader.readexactly(cl), timeout=timeout)
            ok = (b"v=0" in body) and (b"m=" in body)
            return Result(name, code, len(body), time.perf_counter() - t0, ok, url)
        return Result(name, code, 0, time.perf_counter() - t0, False, url)
    except asyncio.TimeoutError:
        return Result(name, "000", 0, time.perf_counter() - t0, False, url)
    except (OSError, EOFError, ValueError, asyncio.IncompleteReadError,
            asyncio.LimitOverrunError, ConnectionError):
        return Result(name, "000", 0, time.perf_counter() - t0, False, url)
    finally:
        if writer is not None:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# RTMP (cliente minimo AMF0/chunks)
# ---------------------------------------------------------------------------

def _amf_str(s):
    b = s.encode("utf-8")
    return b"\x02" + struct.pack(">H", len(b)) + b


def _amf_num(n):
    return b"\x00" + struct.pack(">d", float(n))


def _amf_null():
    return b"\x05"


def _amf_bool(v):
    return b"\x01" + bytes([1 if v else 0])


def _amf_obj(d):
    out = b"\x03"
    for k, v in d.items():
        kb = k.encode("utf-8")
        out += struct.pack(">H", len(kb)) + kb
        if isinstance(v, str):
            out += _amf_str(v)
        elif isinstance(v, bool):
            out += _amf_bool(v)
        elif isinstance(v, (int, float)):
            out += _amf_num(v)
        elif v is None:
            out += _amf_null()
    return out + b"\x00\x00\x09"


def _amf_decode(buf, pos=0):
    t = buf[pos]
    pos += 1
    if t == 0x00:
        return struct.unpack(">d", buf[pos:pos + 8])[0], pos + 8
    if t == 0x01:
        return bool(buf[pos]), pos + 1
    if t == 0x02:
        n = struct.unpack(">H", buf[pos:pos + 2])[0]
        pos += 2
        return buf[pos:pos + n].decode("utf-8", "replace"), pos + n
    if t == 0x03:
        d = {}
        while True:
            n = struct.unpack(">H", buf[pos:pos + 2])[0]
            pos += 2
            if n == 0 and pos < len(buf) and buf[pos] == 0x09:
                pos += 1
                break
            k = buf[pos:pos + n].decode("utf-8", "replace")
            pos += n
            v, pos = _amf_decode(buf, pos)
            d[k] = v
        return d, pos
    if t == 0x05:
        return None, pos
    if t == 0x06:
        return None, pos
    if t == 0x08:
        n = struct.unpack(">I", buf[pos:pos + 4])[0]
        pos += 4
        return "ECMA:" + buf[pos:pos + n].decode("latin1"), pos + n
    if t == 0x0A:
        n = struct.unpack(">I", buf[pos:pos + 4])[0]
        pos += 4
        arr = []
        for _ in range(n):
            v, pos = _amf_decode(buf, pos)
            arr.append(v)
        return arr, pos
    if t == 0x0B:
        n = struct.unpack(">I", buf[pos:pos + 4])[0]
        pos += 4
        return buf[pos:pos + n].decode("utf-8", "replace"), pos + n
    raise ValueError(f"amf type {t}")


def _parse_amf(payload):
    pos = 0
    vals = []
    while pos < len(payload):
        try:
            v, pos = _amf_decode(payload, pos)
            vals.append(v)
        except Exception:
            break
    return vals


def _send_msg(writer, csid, mtype, msid, payload, ts=0):
    hdr = (
        bytes([csid])
        + ts.to_bytes(3, "big")
        + len(payload).to_bytes(3, "big")
        + bytes([mtype])
        + struct.pack("<I", msid)
    )
    writer.write(hdr + payload)


class _RtmpReader:
    """Leitor de chunks RTMP com estado persistente por chunk stream id."""

    def __init__(self, reader):
        self.reader = reader
        self.chunk_size = 128
        self.states = {}

    async def read_msg(self):
        while True:
            b0 = (await self.reader.readexactly(1))[0]
            fmt = b0 >> 6
            csid = b0 & 0x3F
            if csid == 0:
                csid = 64 + (await self.reader.readexactly(1))[0]
            elif csid == 1:
                ext = await self.reader.readexactly(2)
                csid = 64 + ext[0] + 256 * ext[1]
            st = self.states.get(csid)
            if fmt == 0:
                mh = await self.reader.readexactly(11)
                ts = int.from_bytes(mh[0:3], "big")
                mlen = int.from_bytes(mh[3:6], "big")
                mtype = mh[6]
                msid = struct.unpack("<I", mh[7:11])[0]
                st = {"ts": ts, "mlen": mlen, "mtype": mtype,
                      "msid": msid, "buf": bytearray(), "delta": 0}
                self.states[csid] = st
                if ts == 0xFFFFFF:
                    st["ts"] = struct.unpack(">I", await self.reader.readexactly(4))[0]
            elif fmt == 1:
                mh = await self.reader.readexactly(7)
                if st is None:
                    raise ValueError("fmt1 sem estado")
                delta = int.from_bytes(mh[0:3], "big")
                if delta == 0xFFFFFF:
                    delta = struct.unpack(">I", await self.reader.readexactly(4))[0]
                st["delta"] = delta
                st["ts"] += delta
                st["mlen"] = int.from_bytes(mh[3:6], "big")
                st["mtype"] = mh[6]
                st["buf"] = bytearray()
            elif fmt == 2:
                mh = await self.reader.readexactly(3)
                if st is None:
                    raise ValueError("fmt2 sem estado")
                delta = int.from_bytes(mh[0:3], "big")
                if delta == 0xFFFFFF:
                    delta = struct.unpack(">I", await self.reader.readexactly(4))[0]
                st["delta"] = delta
                st["ts"] += delta
                st["buf"] = bytearray()
            else:
                if st is None:
                    raise ValueError("fmt3 sem estado")
                if len(st["buf"]) >= st["mlen"]:
                    st["ts"] += st.get("delta", 0)
                    st["buf"] = bytearray()
            remain = st["mlen"] - len(st["buf"])
            n = min(self.chunk_size, remain)
            st["buf"] += await self.reader.readexactly(n)
            if len(st["buf"]) >= st["mlen"]:
                return st["mtype"], st["msid"], bytes(st["buf"])


async def _probe_rtmp_impl(reader, writer, name, host, port, url):
    # handshake C0+C1
    c1 = struct.pack(">II", 0, 0) + os.urandom(1528)
    writer.write(b"\x03" + c1)
    await writer.drain()
    s2 = await reader.readexactly(1 + 1536 + 1536)
    writer.write(s2[1:1 + 1536])  # C2 = S1
    await writer.drain()

    # chunk size que vamos usar a enviar
    _send_msg(writer, 2, 1, 0, struct.pack(">I", 4096))
    await writer.drain()
    cr = _RtmpReader(reader)

    app = ""
    tc = f"rtmp://{host}:{port}/{app}"
    connect = (
        _amf_str("connect") + _amf_num(1)
        + _amf_obj({
            "app": app,
            "type": "nonprivate",
            "flashVer": "FMLE/3.0 (compatible; Lavf60)",
            "tcUrl": tc,
        })
    )
    _send_msg(writer, 3, 20, 0, connect)
    await writer.drain()

    while True:
        mtype, _msid, pl = await cr.read_msg()
        if mtype == 1:
            cr.chunk_size = struct.unpack(">I", pl[:4])[0]
            continue
        if mtype not in (17, 20):
            continue
        if mtype == 17:
            pl = pl[1:]
        vals = _parse_amf(pl)
        if not vals:
            continue
        cmd = vals[0]
        if cmd == "_result":
            tx = vals[1] if len(vals) > 1 else None
            if tx == 1:
                _send_msg(
                    writer, 3, 20, 0,
                    _amf_str("createStream") + _amf_num(2) + _amf_null(),
                )
                await writer.drain()
            elif tx == 2:
                stream_id = 1
                if len(vals) > 3 and isinstance(vals[3], (int, float)):
                    stream_id = int(vals[3])
                play = (
                    _amf_str("play") + _amf_num(0) + _amf_null()
                    + _amf_str(name) + _amf_num(-2000)
                )
                _send_msg(writer, 3, 20, stream_id, play)
                await writer.drain()
        elif cmd == "_error":
            text = " ".join(str(v) for v in vals if isinstance(v, str))
            code = "404" if "no such media" in text else "ERR"
            return code, 0, False
        elif cmd == "onStatus":
            info = vals[3] if len(vals) > 3 and isinstance(vals[3], dict) else {}
            code = info.get("code", "")
            if code in ("NetStream.Play.Reset", "NetStream.Play.Start"):
                return "200", 0, True
            if code == "NetStream.Play.StreamNotFound":
                return "404", 0, False
            return "ERR", 0, False


async def _probe_rtmp(name, host, port, timeout, connect_timeout):
    url = rtmp_url(host, name, port)
    t0 = time.perf_counter()
    writer = None
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=connect_timeout
        )
        code, size, ok = await asyncio.wait_for(
            _probe_rtmp_impl(reader, writer, name, host, port, url),
            timeout=timeout,
        )
        return Result(name, code, size, time.perf_counter() - t0, ok, url)
    except asyncio.TimeoutError:
        return Result(name, "000", 0, time.perf_counter() - t0, False, url)
    except (OSError, EOFError, ValueError, asyncio.IncompleteReadError,
            asyncio.LimitOverrunError, ConnectionError, struct.error):
        return Result(name, "000", 0, time.perf_counter() - t0, False, url)
    finally:
        if writer is not None:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass


async def probe(name, args):
    if args.protocol == "rtsp":
        return await _probe_rtsp(name, args.host, args.port, args.timeout, args.connect_timeout)
    return await _probe_rtmp(name, args.host, args.port, args.timeout, args.connect_timeout)


# ---------------------------------------------------------------------------
# Orquestracao (semelhante ao scanner.py HTTP)
# ---------------------------------------------------------------------------

async def run_pass(names, conc, args, result_map, label):
    total = len(names)
    pos = 0
    done = 0
    while pos < total:
        batch_size = max(1, conc * 3)
        batch = names[pos:pos + batch_size]
        pos += len(batch)
        sem = asyncio.Semaphore(max(1, conc))
        async def one(n):
            async with sem:
                return await probe(n, args)
        results = await asyncio.gather(*(one(n) for n in batch))
        for r in results:
            result_map[r.name] = merge_result(result_map.get(r.name), r)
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
            conc = min(args.max_conc, conc + max(1, conc // 4))

        ok_n = sum(1 for r in results if r.ok)
        print(
            f"  {label} {done}/{total}  conc={conc}"
            + (f" (era {old_conc})" if conc != old_conc else "")
            + f"  p90={p90:.2f}s  ok={ok_n}  000={timeouts}  lentos={slow}",
            flush=True,
        )
    return conc


async def async_main(args):
    proto = args.protocol
    if args.port is None:
        args.port = 554 if proto == "rtsp" else 1935
    if args.state is None:
        args.state = f"scan_state_{proto}.json"
    if args.out is None:
        args.out = f"canais_{proto}.txt"
    if args.results is None:
        args.results = f"resultados_{proto}_bruto.txt"

    known = load_names([args.known_file]) if args.known_file else set()
    discovered_prev = load_names([args.out]) | load_m3u_names(args.m3u, {proto})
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
        mode = (f"rotacao slot {slot + 1}/{rotate}"
                f" (+ {len(always)} fixos, {len(untested)} novos)")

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

    print(f"==> Protocolo: {proto.upper()} | Servidor: {args.host}:{args.port}")
    print(f"==> Candidatos: {len(candidates)} (universo {len(all_names)}, modo: {mode})")
    print(
        f"==> Concorrencia inicial: {args.conc} (min {args.min_conc}, max {args.max_conc})"
        f" | timeout {args.timeout}s | ondas {args.waves}"
    )

    result_map = {}
    conc = args.conc
    conc = await run_pass(candidates, conc, args, result_map, "onda 1")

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
                or r.code == "ERR"
            ):
                suspicious.append(n)
        if not suspicious:
            break
        if args.delay > 0:
            await asyncio.sleep(args.delay)
        print(f"==> Onda {wave}/{args.waves}: a re-testar {len(suspicious)} nomes suspeitos", flush=True)
        conc = await run_pass(suspicious, conc, args, result_map, f"onda {wave}")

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
        e[proto] = 1 if r.ok else 0
    save_state(args.state, state)

    codes = Counter(r.code for r in result_map.values())
    print()
    print(f"==> Online agora ({proto.upper()}): {len(online_now)} canais")
    for n in online_now:
        print(f"  {n}")
    if novos:
        print(f"==> NOVOS via {proto.upper()} ({len(novos)}):")
        for n in novos:
            print(f"  [NOVO] {n}")
    else:
        print(f"==> Nenhum canal novo descoberto via {proto.upper()} nesta execucao.")
    print(f"==> Lista cumulativa {args.out}: {len(cumulative)} canais (nunca remove canais)")
    print(f"==> Codigos {proto.upper()}:")
    for code, cnt in codes.most_common():
        print(f"  {cnt:6d}  {code}")
    print(f"==> Bruto: {args.results} | Online: {args.out} | Estado: {args.state}")
    return 0


def main():
    p = argparse.ArgumentParser(description="Varredura assincrona de canais Flussonic (RTSP/RTMP)")
    p.add_argument("--protocol", choices=("rtsp", "rtmp"), default="rtsp")
    p.add_argument("--host", default=os.environ.get("IPTV_HOST", DEFAULT_HOST))
    p.add_argument("--port", type=int, default=None)
    p.add_argument("--wordlists", nargs="+", default=DEFAULT_WORDLISTS)
    p.add_argument("--known-file", default="canais_encontrados_v2.txt")
    p.add_argument("--m3u", default="iptv.m3u", help="playlist principal")
    p.add_argument("--state", default=None)
    p.add_argument("--out", default=None)
    p.add_argument("--results", default=None)
    p.add_argument("--conc", type=int, default=None, help="concorrencia inicial")
    p.add_argument("--min-conc", type=int, default=2)
    p.add_argument("--max-conc", type=int, default=None)
    p.add_argument("--timeout", type=float, default=25.0)
    p.add_argument("--connect-timeout", type=float, default=10.0)
    p.add_argument("--slow-threshold", type=float, default=3.0)
    p.add_argument("--waves", type=int, default=1)
    p.add_argument("--delay", type=float, default=0.0)
    p.add_argument("--rotate", type=int, default=6)
    p.add_argument("--slot", default="auto")
    p.add_argument("--full", action="store_true")
    args = p.parse_args()
    if args.conc is None:
        args.conc = 30 if args.protocol == "rtsp" else 15
    if args.max_conc is None:
        args.max_conc = 80 if args.protocol == "rtsp" else 40
    try:
        rc = asyncio.run(async_main(args))
    except KeyboardInterrupt:
        rc = 130
    sys.exit(rc)


if __name__ == "__main__":
    main()
