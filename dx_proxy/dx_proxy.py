#!/usr/bin/env python3
# dx_proxy - Filter and recast DX cluster spots for local Telnet clients.
# (c) Dr. Pedro E. Colla (LU7DZ/LT7D) 2025
# MIT License - For radioamateur uses only
import argparse
import asyncio
import re
import sys
<<<<<<< Updated upstream
import time
import traceback
=======
import traceback
from pathlib import Path

VERSION = "2026.11.28.2"
from typing import Set
>>>>>>> Stashed changes

VERSION = '2026.11.29.3'
clients = set()
HEADER = re.compile(r'^\s*DX\s+de\s+([A-Z0-9/#-]+):\s+(\d+(?:\.\d+)?)\s+([A-Z0-9/]+)(?:\s+(.*))?$', re.I)
UTC = re.compile(r'(?<!\S)((?:[01]\d|2[0-3])[0-5]\dZ)(?!\S)', re.I)

def log(message):
    print(message, file=sys.stderr, flush=True)

<<<<<<< Updated upstream
def parse_dx_line(line):
    m = HEADER.fullmatch(line.strip())
    if not m:
=======
#*-----------------------------------------------------------------------------
async def handle_local_client(reader: asyncio.StreamReader,
                              writer: asyncio.StreamWriter) -> None:
    """
    Listen for a local telnet client (likely N1MM or a local telnet consolidator like WinTelnetX
    All info sent by the client is ignored but the connection is preserved, when a spot
    passes the filter criteria all connected clients will be shared with the spot
    (this is an Observer like design pattern)
    """
    peername = writer.get_extra_info("peername")
    async with clients_lock:
        connected_clients.add(writer)
    print(f"[LOCAL] Client connected {peername}", file=sys.stderr)

    try:
        # Read till the telnet client disconnect.
        while True:
            data = await reader.read(1024)
            if not data:
                break
            # Future expansion for commands here, not implemented yet.
    except Exception as exc:
        print(f"[LOCAL] Error client {peername}: {exc}", file=sys.stderr)
    finally:
        async with clients_lock:
            if writer in connected_clients:
                connected_clients.remove(writer)
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        print(f"[LOCAL] Client disconnected {peername}", file=sys.stderr)


async def broadcast_to_clients(message: str) -> None:
    """
    message is broadcasted to all connected clients
    """
    async with clients_lock:
        if not connected_clients:
            return
        dead_clients = []
        for w in connected_clients:
            try:
                w.write((message + "\n").encode(errors="ignore"))
            except Exception:
                dead_clients.append(w)

        # Drain outside the loop for efficiency
        try:
            await asyncio.gather(
                *(w.drain() for w in connected_clients if w not in dead_clients),
                return_exceptions=True
            )
        except Exception:
            pass

        # Remove dead or unresponsive clients
        for w in dead_clients:
            connected_clients.remove(w)
            try:
                w.close()
            except Exception:
                pass


def parse_dx_line(line: str):
    """
    Parsed the line from the cluster:
        DX DE {FROM} {FREQ} {CALLSIGN} {MODE} ...
    using spaces or tabs as separators.
    """
    # Split according with separator
    tokens = re.split(r'\s+', line.strip())
    if len(tokens) < 2:
>>>>>>> Stashed changes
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

<<<<<<< Updated upstream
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
=======
    if len(tokens) < 12:
        print(f"[REMOTE] Incomplete DX spot ({len(tokens)} fields): {line!r}", file=sys.stderr)
        return None

    from_ = tokens[2].upper()
    freq = tokens[3].upper()
    callsign = tokens[4].upper()
    mode = tokens[5].upper()
    speed = tokens[8].upper()
    snr=tokens[6].upper()
    activity=tokens[10].upper()
    timestamp=tokens[11].upper()
    return from_, freq, callsign, mode,speed,snr,activity,timestamp
>>>>>>> Stashed changes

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
<<<<<<< Updated upstream
    except (OSError, ConnectionError) as exc:
        log(f'[LOCAL] {peer}: {exc!r}')
=======
        return

    print("[REMOTE] Handshake completed, processing spots ...", file=sys.stderr)

    # Main loop receive, process and filter spots

    try:
        while True:
            data = await reader.readline()
            if not data:
                print("[REMOTE] Remote connection closed.", file=sys.stderr)
                break

            line = data.decode(errors="ignore").rstrip("\r\n")
            try:
                # Parse spot 
                parsed = parse_dx_line(line)
                if not parsed:
                    # Irrelevant line, ignore it
                    continue

                from_, freq, callsign, mode, speed, snr, activity, timestamp = parsed

                # Filter callsign
                if filter_callsign != "*" and callsign.upper() != filter_callsign.upper():
                    continue

                # If pass the filter show at stdout and send to clients

                cluster = from_.split("-", 1)[0]
                spot=f"DX de {keyword}-#:"
                spot=spot.ljust(15)
                f=freq.rjust(9)
                cl=f"{callsign if filter_callsign == '*' else filter_callsign}"
                cl=cl.replace("#","")
                cl=cl.ljust(13)
                snr=snr.rjust(2)
                snr=f"{snr} dB"
                speed=speed.rjust(2)
                speed=f"{speed} WPM"
                msg=f"{mode} {snr} {speed} CQ {cluster}-#"
                msg=msg.ljust(31)
                newline=f"{spot}{f}  {cl}{msg}{timestamp}" 
                print(newline,end="\n")
                await broadcast_to_clients(newline)
            except Exception as exc:
                print(f"[REMOTE] Spot processing error: {exc} | {line!r}", file=sys.stderr)
                traceback.print_exc(file=sys.stderr)
                continue

    except Exception as exc:
        print(f"[REMOTE] Connection error: {exc}", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
>>>>>>> Stashed changes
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
            except Exception:
                rejected += 1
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
    print(f"[MAIN] dx_proxy v{VERSION} | {Path(__file__).resolve()} | Python {sys.version.split()[0]}", file=sys.stderr, flush=True)
    args = parse_args()
    log(f'[MAIN] dx_proxy v{VERSION} | {__file__} | Python {sys.version.split()[0]}')
    try:
        asyncio.run(main_async(args))
    except KeyboardInterrupt:
        log('[MAIN] Interrupted by user.')

if __name__ == '__main__':
    main()
