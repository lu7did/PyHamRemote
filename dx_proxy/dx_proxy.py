#!/usr/bin/env python3
# dx_proxy - Filter and recast DX cluster spots for local Telnet clients.
# (c) Dr. Pedro E. Colla (LU7DZ/LT7D) 2025
# MIT License - For radioamateur uses only
import argparse
import asyncio
import re
import sys
import time
import traceback
from pathlib import Path

VERSION = '2026.11.29.3'
clients = set()
HEADER = re.compile(r'^\s*DX\s+de\s+([A-Z0-9/#-]+):\s+(\d+(?:\.\d+)?)\s+([A-Z0-9/]+)(?:\s+(.*))?$', re.I)
UTC = re.compile(r'(?<!\S)((?:[01]\d|2[0-3])[0-5]\dZ)(?!\S)', re.I)

def log(message):
    print(message, file=sys.stderr, flush=True)

def parse_dx_line(line):
    m = HEADER.fullmatch(line.strip())
    if not m:
        return None
    source, freq, call, tail = m.groups()
    tail = tail or ''
    times = list(UTC.finditer(tail))
    if not times or float(freq) <= 0:
        return None
    stamp = times[-1]
    comment = tail[:stamp.start()].strip()
    if not re.fullmatch(r'[A-Z][A-Z0-9+/-]*\s+[+-]?\d+\s+dB\s+\d+\s+WPM(?:\s+.*)?', comment, re.I):
        return None
    return source.upper(), freq, call.upper(), comment, stamp.group().upper()

def format_spot(parsed, keyword):
    source, freq, call, comment, stamp = parsed
    cluster = source.split('-', 1)[0]
    # Preserve the original normal RBN output layout; never fabricate WPM.
    snr = re.search(r'(?<!\S)([+-]?\d+)\s+dB\b', comment, re.I)
    speed = re.search(r'(?<!\S)(\d+)\s+WPM\b', comment, re.I)
    mode = re.match(r'([A-Za-z][A-Za-z0-9+/-]*)\b', comment)
    if mode and snr and speed:
        msg = f'{mode.group(1).upper()} {snr.group(1):>2} dB {speed.group(1):>2} WPM CQ {cluster}-#'
    else:
        # Remove standalone duplicated units, not real measurements.
        words = comment.split()
        clean = [w for i,w in enumerate(words) if w.lower() not in ('db','wpm') or (i and re.fullmatch(r'[+-]?\d+', words[i-1]))]
        msg = ' '.join(clean + [cluster+'-#'])
    return f'DX de {keyword}-#:'.ljust(15) + freq.rjust(9) + '  ' + call.ljust(13) + msg[:31].ljust(31) + stamp

async def close_writer(w):
    w.close()
    try:
        await asyncio.wait_for(w.wait_closed(), 2)
    except Exception:
        pass

async def handle_local_client(reader, writer):
    peer = writer.get_extra_info('peername')
    clients.add(writer)
    log(f'[LOCAL] Client connected {peer}')
    try:
        while await reader.read(4096):
            pass
    except (OSError, ConnectionError) as exc:
        log(f'[LOCAL] {peer}: {exc!r}')
    finally:
        clients.discard(writer)
        await close_writer(writer)
        log(f'[LOCAL] Client disconnected {peer}')

async def send_one(writer, data):
    try:
        writer.write(data)
        await asyncio.wait_for(writer.drain(), 2)
    except Exception as exc:
        log(f'[LOCAL] Broadcast failed {writer.get_extra_info("peername")}: {exc!r}')
        clients.discard(writer)
        writer.close()

async def broadcast_to_clients(message):
    await asyncio.gather(*(send_one(w, (message+'\n').encode('ascii', 'replace')) for w in tuple(clients)))

async def remote_session(args):
    writer = None
    received = valid = rejected = forwarded = 0
    try:
        log(f'[REMOTE] Connecting to {args.remote_host}:{args.remote_port} ...')
        reader, writer = await asyncio.wait_for(asyncio.open_connection(args.remote_host, args.remote_port), 15)
        log(f'[REMOTE] Connected to {args.remote_host}:{args.remote_port}')
        writer.write((args.response+'\r\n').encode('ascii'))
        await asyncio.wait_for(writer.drain(), 10)
        log(f'[REMOTE] >> (init) {args.response!r}')
        log('[REMOTE] Login sent; receiving data ...')
        while True:
            try:
                raw = await reader.readline()
            except ValueError:
                rejected += 1
                continue
            if not raw:
                log('[REMOTE] TCP EOF: remote connection closed.')
                break
            received += 1
            line = raw.decode('ascii', 'replace').rstrip('\r\n')
            if not re.match(r'^\s*DX\s+de\b', line, re.I):
                # Ignore spot-like diagnostics as well as malformed spots.
                if line.strip() and not re.search(r'\b(?:DX\s+de\b|Incomplete\s+DX\s+spot\b)', line, re.I):
                    log(f'[REMOTE] Server message: {line[:300]!r}')
                continue
            try:
                parsed = parse_dx_line(line)
                if parsed is None:
                    rejected += 1
                    continue
                valid += 1
                if args.filter_callsign != '*' and parsed[2] != args.filter_callsign.upper():
                    continue
                output = format_spot(parsed, args.keyword)
                print(output, flush=True)
                await broadcast_to_clients(output)
                forwarded += 1
            except Exception as exc:
                rejected += 1
                log(f"[REMOTE] Spot processing error: {exc} | {line!r}")
                traceback.print_exc(file=sys.stderr)
    finally:
        if writer is not None:
            await close_writer(writer)
        log(f'[REMOTE] Session totals: received={received} valid={valid} forwarded={forwarded}')

async def remote_client_task(args):
    delay = 5
    while True:
        started = time.monotonic()
        try:
            await remote_session(args)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log(f'[REMOTE] Transport/session error: {type(exc).__name__}: {exc}')
            traceback.print_exc()
        if time.monotonic()-started >= 60:
            delay = 5
        log(f'[REMOTE] Reconnecting in {delay}s; local clients={len(clients)}')
        await asyncio.sleep(delay)
        delay = min(delay*2, 60)

async def main_async(args):
    server = await asyncio.start_server(handle_local_client, '0.0.0.0', args.listen_port)
    for sock in server.sockets:
        log(f'[LOCAL] Servidor Telnet escuchando en {sock.getsockname()}')
    log(f'Connection arguments remote({args.remote_host}:{args.remote_port}) keyword({args.keyword}) response({args.response}) filter({args.filter_callsign}) init({args.init_string})')
    try:
        async with server:
            await remote_client_task(args)
    finally:
        await asyncio.gather(*(close_writer(w) for w in tuple(clients)))
        clients.clear()
        log('[MAIN] Terminando.')

def parse_args():
    p = argparse.ArgumentParser(description='DX spot filtering and relay')
    p.add_argument('-R','--remote-host',required=True)
    p.add_argument('-P','--remote-port',required=True,type=int)
    p.add_argument('-k','--keyword',required=True)
    p.add_argument('-r','--response',required=True)
    p.add_argument('-L','--listen-port',required=True,type=int)
    p.add_argument('-f','--filter-callsign',required=True)
    p.add_argument('-i','--init-string',default='')
    p.add_argument('--version',action='version',version=VERSION)
    return p.parse_args()

def main():
    args = parse_args()
    log(f'[MAIN] dx_proxy v{VERSION} | {Path(__file__).resolve()} | Python {sys.version.split()[0]}')
    try:
        asyncio.run(main_async(args))
    except KeyboardInterrupt:
        log('[MAIN] Interrupted by user.')

if __name__ == '__main__':
    main()
