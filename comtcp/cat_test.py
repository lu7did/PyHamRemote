#!/usr/bin/env python3
"""FT-2000 read-only CAT probe: FA; then IF;, timing and raw replies."""
import argparse
import datetime
import re
import sys
import time

COMMANDS=(b'FA;', b'IF;')

def log(message):
    print(f'{datetime.datetime.now().astimezone().isoformat(timespec="milliseconds")} {message}', flush=True)

def exchange(port, command, timeout, report=log):
    """Match a complete semicolon-terminated response; ignore unsolicited frames."""
    start=time.monotonic()
    deadline=start+timeout
    report(f'[TX] {command.decode("ascii")}')
    if port.write(command)!=len(command):
        raise OSError('short serial write')
    partial=bytearray()
    while time.monotonic()<deadline:
        part=port.read(1)
        if not part:
            continue
        partial.extend(part)
        if len(partial)>4096:
            report(f'[ERROR] oversized response: {bytes(partial[:80])!r}')
            return None
        if part!=b';':
            continue
        reply=bytes(partial); partial.clear()
        elapsed=(time.monotonic()-start)*1000
        if reply in (b'?;',b'E;',b'O;'):
            report(f'[ERROR] CAT {reply!r} ({elapsed:.2f} ms)')
            return None
        if reply==command or not reply.startswith(command[:2]):
            report(f'[UNEXPECTED/ECHO] {reply!r}')
            continue
        if command==b'FA;' and not re.fullmatch(rb'FA[0-9]{8};',reply):
            report(f'[ERROR] malformed FA reply {reply!r}')
            return None
        report(f'[RX] {reply!r} RTT={elapsed:.2f} ms')
        if command==b'FA;': report(f'[FA] VFO-A={int(reply[2:-1])} Hz')
        return elapsed
    report(f'[TIMEOUT] {command!r} after {timeout:.2f}s partial={bytes(partial)!r}')
    return None

def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--port',required=True,help='COM6 or /dev/tty...')
    ap.add_argument('--baud','--baudrate',type=int,default=38400)
    ap.add_argument('--stopbits',type=float,choices=(1,1.5,2),default=2)
    ap.add_argument('--count',type=int,default=5,help='number of FA/IF cycles; 0=until Ctrl+C')
    ap.add_argument('--timeout',type=float,default=2.0,help='seconds per command')
    ap.add_argument('--delay',type=float,default=.25,help='seconds between commands')
    a=ap.parse_args(argv)
    if a.count<0 or a.baud<=0 or a.timeout<=0 or a.delay<0:
        ap.error('invalid count/baud/timeout/delay')
    try:
        import serial
    except ImportError:
        log('[ERROR] install pyserial: python -m pip install pyserial'); return 2
    port=None; ok=errors=cycles=0; total=0.0; status=0
    try:
        port=serial.Serial(port=None,baudrate=a.baud,bytesize=8,parity='N',stopbits=a.stopbits,timeout=min(.05,a.timeout),write_timeout=a.timeout,rtscts=False,dsrdtr=False,xonxoff=False)
        port.rts=False; port.dtr=False; port.port=a.port; port.open()
        log(f'[OPEN] {a.port} {a.baud} 8N{a.stopbits:g} RTS=0 DTR=0 handshake=none')
        time.sleep(.2)
        port.reset_input_buffer()
        while a.count==0 or cycles<a.count:
            cycles+=1
            for cmd in COMMANDS:
                elapsed=exchange(port,cmd,a.timeout)
                if elapsed is None: errors+=1
                else: ok+=1; total+=elapsed
                time.sleep(a.delay)
    except KeyboardInterrupt:
        log('[STOP] Ctrl+C')
    except (OSError,ValueError) as exc:
        log(f'[ERROR] {type(exc).__name__}: {exc}'); status=2
    finally:
        if port is not None:
            try: port.close()
            except OSError as exc: log(f'[ERROR] close: {exc}'); status=2
        avg=f'{total/ok:.2f} ms' if ok else 'N/A'
        log(f'[SUMMARY] cycles={cycles} ok={ok} errors={errors} avg_RTT={avg}')
    return status or int(errors>0)

if __name__=='__main__':
    sys.exit(main())
