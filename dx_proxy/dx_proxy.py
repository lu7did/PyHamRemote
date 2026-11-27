#!/usr/bin/env python3
# dx_proxy - Filter and recast DX cluster spots for local Telnet clients.
# (c) Dr. Pedro E. Colla (LU7DZ/LT7D) 2025
# MIT License - For radioamateur uses only
import argparse
import asyncio
import re
import sys
from typing import Set

connected_clients: Set[asyncio.StreamWriter] = set()
clients_lock = asyncio.Lock()


async def handle_local_client(reader: asyncio.StreamReader,
                              writer: asyncio.StreamWriter) -> None:
    peername = writer.get_extra_info("peername")
    async with clients_lock:
        connected_clients.add(writer)
    print(f"[LOCAL] Client connected {peername}", file=sys.stderr)
    try:
        while True:
            data = await reader.read(1024)
            if not data:
                break
    except Exception as exc:
        print(f"[LOCAL] Error client {peername}: {exc}", file=sys.stderr)
    finally:
        async with clients_lock:
            connected_clients.discard(writer)
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        print(f"[LOCAL] Client disconnected {peername}", file=sys.stderr)


async def broadcast_to_clients(message: str) -> None:
    async with clients_lock:
        if not connected_clients:
            return
        dead_clients = []
        for w in connected_clients:
            try:
                w.write((message + "\n").encode(errors="ignore"))
            except Exception:
                dead_clients.append(w)
        try:
            await asyncio.gather(
                *(w.drain() for w in connected_clients if w not in dead_clients),
                return_exceptions=True
            )
        except Exception:
            pass
        for w in dead_clients:
            connected_clients.discard(w)
            try:
                w.close()
            except Exception:
                pass


def parse_dx_line(line: str):
    """Parse supported RBN spots; ignore incomplete or unsupported records."""
    tokens = line.strip().upper().split()
    if len(tokens) < 12 or tokens[:2] != ["DX", "DE"]:
        return None
    # Standard RBN: DX DE spotter: freq call CW snr DB speed WPM CQ HHMMZ
    # Some records have extra fields between activity and UTC time.
    if tokens[7] != "DB" or tokens[9] != "WPM":
        return None
    if not re.fullmatch(r"(?:[01]\d|2[0-3])[0-5]\dZ", tokens[-1]):
        return None
    if not re.fullmatch(r"\d+(?:\.\d+)?", tokens[3]):
        return None
    if not re.fullmatch(r"[+-]?\d+", tokens[6]):
        return None
    if not re.fullmatch(r"\d+", tokens[8]):
        return None
    return (tokens[2], tokens[3], tokens[4], tokens[5],
            tokens[8], tokens[6], tokens[10], tokens[-1])


async def remote_client_task(host: str, port: int, keyword: str,
                             response: str, filter_callsign: str,
                             init_string: str) -> None:
    print(f"[REMOTE] Connecting to {host}:{port} ...", file=sys.stderr)
    reader, writer = await asyncio.open_connection(host, port)
    print(f"[REMOTE] Connected to {host}:{port}", file=sys.stderr)
    init_string = response
    try:
        writer.write((init_string + "\r\n").encode(errors="ignore"))
        await writer.drain()
        print(f"[REMOTE] >> (init) {repr(init_string)}", file=sys.stderr)
    except Exception as exc:
        print(f"[REMOTE] Error sending initial string: {exc}", file=sys.stderr)
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        return
    print("[REMOTE] Handshake completed, processing spots ...", file=sys.stderr)
    try:
        while True:
            data = await reader.readline()
            if not data:
                print("[REMOTE] Remote connection closed.", file=sys.stderr)
                break
            line = data.decode(errors="ignore").rstrip("\r\n")
            try:
                parsed = parse_dx_line(line)
                if not parsed:
                    continue
                from_, freq, callsign, mode, speed, snr, activity, timestamp = parsed
                if filter_callsign != "*" and callsign.upper() != filter_callsign.upper():
                    continue
                # Preserve N1MM fixed-width output format.
                cluster = from_.split("-", 1)[0]
                spot = f"DX de {keyword}-#:".ljust(15)
                f = freq.rjust(9)
                cl = filter_callsign.replace("#", "").ljust(13)
                snr = f"{snr.rjust(2)} dB"
                speed = f"{speed.rjust(2)} WPM"
                msg = f"{mode} {snr} {speed} CQ {cluster}-#".ljust(31)
                newline = f"{spot}{f}  {cl}{msg}{timestamp}"
            except Exception as exc:
                print(f"[REMOTE] Invalid spot: {exc} | {line!r}", file=sys.stderr)
                continue
            print(newline, end="\n")
            await broadcast_to_clients(newline)
    except Exception as exc:
        print(f"[REMOTE] Connection error: {exc}", file=sys.stderr)
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        print("[REMOTE] Cliente remoto finalizado.", file=sys.stderr)


async def main_async(args):
    server = await asyncio.start_server(handle_local_client, host="0.0.0.0",
                                        port=args.listen_port)
    for sock in server.sockets or []:
        print(f"[LOCAL] Servidor Telnet escuchando en {sock.getsockname()}", file=sys.stderr)
    print(f"Connection arguments remote({args.remote_host}:{args.remote_port}) keyword({args.keyword}) response({args.response}) filter({args.filter_callsign}) init({args.init_string})")
    remote_task = asyncio.create_task(remote_client_task(
        host=args.remote_host, port=args.remote_port, keyword=args.keyword,
        response=args.response, filter_callsign=args.filter_callsign,
        init_string=args.init_string))
    try:
        async with server:
            await remote_task
    finally:
        server.close()
        await server.wait_closed()
        async with clients_lock:
            for w in list(connected_clients):
                try:
                    w.close()
                except Exception:
                    pass
            connected_clients.clear()
        print("[MAIN] Terminando.", file=sys.stderr)


def parse_args():
    parser = argparse.ArgumentParser(description="DX Spot filters. Filter spots looking for a callsign and re-spot as local server")
    parser.add_argument("-R", "--remote-host", required=True, help="Cluster telnet server address")
    parser.add_argument("-P", "--remote-port", type=int, required=True, help="Cluster telnet server port")
    parser.add_argument("-k", "--keyword", required=True, help="Keyword to start the connection")
    parser.add_argument("-r", "--response", required=True, help="Response to send as the connection challenge")
    parser.add_argument("-L", "--listen-port", type=int, required=True, help="Local telnet server port")
    parser.add_argument("-f", "--filter-callsign", required=True, help="Callsign to look after (use '*' to resend all)")
    parser.add_argument("-i", "--init-string", default="", help="Init string usually the station callsign")
    return parser.parse_args()


def main():
    args = parse_args()
    try:
        asyncio.run(main_async(args))
    except KeyboardInterrupt:
        print("\n[MAIN] Interrupted by user.", file=sys.stderr)


if __name__ == "__main__":
    main()
