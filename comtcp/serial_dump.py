#!/usr/bin/env python3
"""Monitor serial RX and modem input states using pySerial (Python 3)."""
import argparse
import datetime as dt
import sys
import time

VERSION = "1.0.0"
# Conventional UART modem status register (MSR), current-state bits only.
MODEM = (("CTS", "cts", 0x10), ("DSR", "dsr", 0x20),
         ("RI", "ri", 0x40), ("DCD", "cd", 0x80))


def stamp():
    return dt.datetime.now().astimezone().isoformat(timespec="milliseconds")


def log(message):
    print(f"{stamp()} {message}", flush=True)


def dump(data, offset=0):
    for i in range(0, len(data), 16):
        chunk = data[i:i+16]
        hx = " ".join(f"{b:02X}" for b in chunk)
        asc = "".join(chr(b) if 32 <= b <= 126 else "." for b in chunk)
        log(f"[RX] {offset+i:08X}  {hx:<47}  |{asc}|")


def modem_state(port):
    values = {}
    for name, attr, bit in MODEM:
        try:
            values[name] = bool(getattr(port, attr))
        except (OSError, NotImplementedError, AttributeError):
            values[name] = None
    return values


def control_text(state, previous=None):
    value = sum(bit for name, _, bit in MODEM if state[name] is True)
    known = sum(bit for name, _, bit in MODEM if state[name] is not None)
    fields = " ".join(f"{name}={'?' if state[name] is None else int(state[name])}" for name, _, _ in MODEM)
    changed = [] if previous is None else [f"{n}:{'?' if previous[n] is None else int(previous[n])}->{ '?' if state[n] is None else int(state[n])}" for n, _, _ in MODEM if previous[n] != state[n]]
    return f"[CTRL] MSR=0x{value:02X} KNOWN=0x{known:02X} {fields}" + (" changes=" + ",".join(changed) if changed else " initial")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port", required=True, help="COM6, /dev/ttyUSB0, /dev/cu.usbserial-...")
    p.add_argument("--baud", "--baudrate", type=int, default=38400)
    p.add_argument("--bits", type=int, choices=(5, 6, 7, 8), default=8)
    p.add_argument("--parity", type=str.upper, choices=("N", "E", "O", "M", "S"), default="N")
    p.add_argument("--stopbits", type=float, choices=(1, 1.5, 2), default=2)
    p.add_argument("--poll-ms", type=float, default=2, help="modem sampling interval in ms")
    p.add_argument("--rts", type=int, choices=(0, 1), default=0, help="initial local RTS output")
    p.add_argument("--dtr", type=int, choices=(0, 1), default=0, help="initial local DTR output")
    p.add_argument("--version", action="version", version=VERSION)
    a = p.parse_args()
    if not (0.1 <= a.poll_ms <= 10000) or a.baud <= 0:
        p.error("--poll-ms must be between 0.1 and 10000; --baud must be positive")
    try:
        import serial
    except ImportError:
        print("Install pySerial: python -m pip install pyserial", file=sys.stderr)
        return 1
    port = None
    offset = 0
    changes = 0
    try:
        # Configure desired output levels before opening; some drivers may glitch anyway.
        port = serial.Serial(port=None, baudrate=a.baud, bytesize=a.bits,
                             parity=a.parity, stopbits=a.stopbits, timeout=0,
                             xonxoff=False, rtscts=False, dsrdtr=False)
        port.rts = bool(a.rts)
        port.dtr = bool(a.dtr)
        port.port = a.port
        port.open()
        log(f"[OPEN] {a.port} {a.baud} {a.bits}{a.parity}{a.stopbits:g} poll={a.poll_ms:g}ms")
        log(f"[LOCAL OUT] RTS={a.rts} DTR={a.dtr} (requested, not measured)")
        old = modem_state(port)
        log(control_text(old))
        while True:
            state = modem_state(port)
            if state != old:
                log(control_text(state, old))
                old = state
                changes += 1
            waiting = port.in_waiting
            if waiting:
                data = port.read(min(waiting, 4096))
                if data:
                    dump(data, offset)
                    offset += len(data)
            else:
                time.sleep(a.poll_ms / 1000.0)
    except KeyboardInterrupt:
        log("[STOP] Ctrl+C")
    except (serial.SerialException, OSError, ValueError) as exc:
        log(f"[ERROR] {type(exc).__name__}: {exc}")
        return 1
    finally:
        if port is not None and port.is_open:
            try:
                port.close()
            except (serial.SerialException, OSError) as exc:
                log(f"[ERROR] closing: {exc}")
        log(f"[SUMMARY] rx_bytes={offset} control_changes={changes}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
