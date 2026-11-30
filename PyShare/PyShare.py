#!/usr/bin/env python3
"""PyShare 0.1.3 - strict FIFO serial CAT multiplexer for Yaesu FT-2000."""
import argparse
from collections import deque
from dataclasses import dataclass
from datetime import datetime
import sys
import threading
import time

VERSION = '0.1.3'
TRACE_OPCODES = {b'IF', b'FA', b'FB', b'OI'}


# FT-2000 CAT reference EH025H124, pp. 3-17.
# Read parameter lengths (excluding opcode and semicolon).
# SET-only opcodes are listed separately. Unknown commands wait conservatively.
READ_LENGTH = {}
for n, codes in {
    0: 'AC AI BI BY CS DA DP DS FA FB FR FS FT ID IF KP KR KS LK MC MG MS MX NX OI PC PL PR PS RO RS RT SC SD SF TS TX UL VD VG VS VX XT',
    1: 'AG AN BC CN CT GT IS KM LM MD ML NA NB NL NR OS PA PB RA RF RG RI RL RM SH SM SQ VF',
    2: 'BP CO',
    3: 'EX MR',
}.items():
    READ_LENGTH.update({code.encode(): n for code in codes.split()})
SET_ONLY = set(b'AB AM BD BS BU CH DN ED EK EU FK KY MA MK MW QI QR QS RC RD RU SV UP VM'.split())
READ_ONLY = set(b'BY ID IF MR OI RI RM RS SM UL'.split())


def command_kind(command):
    op = command[:2].upper()
    if op in SET_ONLY:
        return 'SET'
    if op in READ_LENGTH:
        if len(command) == READ_LENGTH[op] + 3:
            return 'READ'
        if op not in READ_ONLY and len(command) > READ_LENGTH[op] + 3:
            return 'SET'
    return 'UNKNOWN'


def timestamp():
    return datetime.now().astimezone().isoformat(timespec='milliseconds')


class Framer:
    def __init__(self):
        self.buffer = bytearray()

    def feed(self, data):
        self.buffer.extend(data)
        while True:
            end = self.buffer.find(b';')
            if end < 0:
                return
            frame = bytes(self.buffer[:end + 1])
            del self.buffer[:end + 1]
            yield frame


@dataclass(frozen=True)
class Request:
    sequence: int
    source: str
    command: bytes
    received: str


class Sharer:
    def __init__(self, ports, radio, warn_seconds=2.0, log=print, queue_limit=15, verbose=False, quiet=False):
        self.ports = ports
        self.radio = radio
        self.warn_seconds = warn_seconds
        self.queue_limit = queue_limit
        self.quiet = quiet
        self.verbose = verbose and not quiet
        self.sent = dict.fromkeys("ABC", 0)
        self.response_count = dict.fromkeys("ABC", 0)
        self.response_seconds = dict.fromkeys("ABC", 0.0)
        self.queue_peak = 0
        self.syncing = True
        self.sync_reason = "startup"
        self.log = log
        self.stop = threading.Event()
        self.cv = threading.Condition()
        self.pending = deque()
        self.counts = {'A': 0, 'B': 0, 'C': 0}
        self.sequence = 0
        self.error = None
        self.threads = []
        self.active = None
        self.radio_framer = Framer()

    def emit(self, event, text='', ts=None):
        if self.quiet and event not in {"SUMMARY", "SYNC LOST", "ERROR"}:
            return
        with self.cv:
            self.log(f'{ts or timestamp()} [{event}] {text} '
                     f'queue[{self.counts["A"]}|{self.counts["B"]}|{self.counts["C"]}]')

    def finish_sample(self, source, elapsed=None):
        # Called by the sole CAT worker, under cv, after a sent transaction.
        if elapsed is not None:
            self.response_count[source] += 1
            self.response_seconds[source] += elapsed
        if sum(self.sent.values()) == 100:
            parts = []
            for channel in "ABC":
                n = self.response_count[channel]
                avg = f'{1000 * self.response_seconds[channel] / n:.2f}ms' if n else 'N/A'
                parts.append(f'[{channel}] {self.sent[channel]} avg={avg}')
            self.log(f'{timestamp()} ' + ' | '.join(parts) + f' | maxQ={self.queue_peak} '
                     f'queue[{self.counts["A"]}|{self.counts["B"]}|{self.counts["C"]}]')
            self.sent = dict.fromkeys("ABC", 0)
            self.response_count = dict.fromkeys("ABC", 0)
            self.response_seconds = dict.fromkeys("ABC", 0.0)
            self.queue_peak = len(self.pending)

    def traffic(self, source, outgoing, frame, command=None):
        if not self.verbose and (command if command is not None else frame)[:2].upper() not in TRACE_OPCODES:
            return
        direction = f'Tx{source}->CAT' if outgoing else f'CAT->Tx{source}'
        self.emit(direction, '[cmd] ' + frame.decode('ascii', errors='backslashreplace'))

    def submit(self, source, command):
        with self.cv:
            if self.stop.is_set():
                return
            if self.syncing:
                if self.verbose:
                    reason = 'not synchronized'
                    self.emit(f'Tx{source}->DROP', '[cmd] ' + command.decode('ascii', errors='backslashreplace') + f' ({reason})')
                return
            self.sequence += 1
            req = Request(self.sequence, source, command, timestamp())
            self.pending.append(req)
            self.counts[source] += 1
            self.queue_peak = max(self.queue_peak, len(self.pending))
            if self.verbose:
                self.emit(f'Tx{source}->QUEUE', '[cmd] ' + command.decode('ascii', errors='backslashreplace'))
            if len(self.pending) > self.queue_limit:
                total = len(self.pending)
                self.emit('SYNC LOST', f'queue overflow: {total}>{self.queue_limit}; resynchronizing')
                self.pending.clear()
                self.counts = {'A': 0, 'B': 0, 'C': 0}
                self.syncing = True
                self.sync_reason = 'queue overflow'
                self.emit('QUEUE', f'{total}>{self.queue_limit}; queues cleared; resynchronizing')
            self.cv.notify_all()

    def fail(self, where, exc):
        with self.cv:
            if not self.stop.is_set():
                self.error = f'{where}: {type(exc).__name__}: {exc}'
                self.emit('ERROR', self.error)
            self.stop.set()
            self.cv.notify_all()

    def reader(self, source):
        framer = Framer()
        port = self.ports[source]
        try:
            while not self.stop.is_set():
                # Read one byte at a time to enqueue each delimiter promptly.
                data = port.read(1)
                if data:
                    for command in framer.feed(data):
                        self.submit(source, command)
        except Exception as exc:
            self.fail('INPUT ' + source, exc)

    @staticmethod
    def write(port, data):
        if port.write(data) != len(data):
            raise IOError('Incomplete serial write')

    def take(self):
        with self.cv:
            while not self.pending and not self.syncing and not self.stop.is_set():
                self.cv.wait(0.05 if self.verbose else 0.1)
                if self.verbose and not self.pending:
                    return None
            if self.stop.is_set() or self.syncing:
                return None
            req = self.pending.popleft()
            self.counts[req.source] -= 1
            self.active = req
            return req

    def synchronize(self):
        # Only the CAT worker accesses the physical serial port.
        with self.cv:
            self.active = None
            self.emit('SYNC', f'{self.sync_reason}; waiting for IF response')
        while not self.stop.is_set():
            self.radio_framer = Framer()
            self.radio.reset_input_buffer()
            self.write(self.radio, b'IF;')
            self.emit('SYNC->CAT', '[cmd] IF;')
            deadline = time.monotonic() + self.warn_seconds
            while not self.stop.is_set() and time.monotonic() < deadline:
                data = self.radio.read(1)
                if data:
                    for frame in self.radio_framer.feed(data):
                        if frame[:2].upper() == b'IF' and len(frame) > 3:
                            with self.cv:
                                if self.stop.is_set():
                                    return False
                                self.emit('CAT->SYNC', '[cmd] ' + frame.decode('ascii', errors='backslashreplace'))
                                self.syncing = False
                                self.cv.notify_all()
                            return True
                        if self.verbose:
                            self.emit('CAT->SYNC', '[cmd] ' + frame.decode('ascii', errors='backslashreplace') + ' (unexpected response)')
            if not self.stop.is_set():
                self.emit('SYNC LOST', 'IF response timeout; retrying')
        return False

    def read_response(self, req):
        next_warning = time.monotonic() + self.warn_seconds
        while not self.stop.is_set():
            with self.cv:
                if self.syncing:
                    return None
            data = self.radio.read(1)
            if data:
                for frame in self.radio_framer.feed(data):
                    if frame in (b'?;', b'E;', b'O;') or frame[:2].upper() in ({b'MX', b'NX'} if req.command[:2].upper() in (b'MX', b'NX') else {req.command[:2].upper()}):
                        return frame
                    if self.verbose:
                        self.emit('CAT->UNMATCHED', '[cmd] ' + frame.decode('ascii', errors='backslashreplace') + f' (waiting for Tx{req.source} {req.command!r})')
            if time.monotonic() >= next_warning:
                with self.cv:
                    if not self.syncing and not self.stop.is_set():
                        self.emit('SYNC LOST', f'no matching response for Tx{req.source} {req.command!r}; clearing queues and resynchronizing')
                        self.pending.clear()
                        self.counts = dict.fromkeys("ABC", 0)
                        self.syncing = True
                        self.sync_reason = 'CAT response timeout'
                        self.cv.notify_all()
                return None
        return None

    def worker(self):
        try:
            while not self.stop.is_set():
                if self.syncing:
                    if not self.synchronize():
                        return
                    continue
                req = self.take()
                if req is None:
                    if self.verbose and not self.syncing and not self.stop.is_set():
                        data = self.radio.read(1)
                        if data:
                            for frame in self.radio_framer.feed(data):
                                self.emit('CAT->UNSOLICITED', '[cmd] ' + frame.decode('ascii', errors='backslashreplace'))
                    continue
                kind = command_kind(req.command)
                with self.cv:
                    if self.syncing or self.stop.is_set():
                        self.active = None
                        continue
                    started = time.monotonic()
                    self.write(self.radio, req.command)
                    self.sent[req.source] += 1
                    self.traffic(req.source, True, req.command)
                if kind == 'SET':
                    # No CAT response is expected for a SET.
                    self.radio.flush()
                    with self.cv:
                        self.active = None
                        self.finish_sample(req.source)
                    continue
                response = self.read_response(req)
                elapsed = time.monotonic() - started
                with self.cv:
                    self.active = None
                    if response is None or self.syncing or self.stop.is_set():
                        self.finish_sample(req.source)
                        continue
                    self.write(self.ports[req.source], response)
                    self.traffic(req.source, False, response, req.command)
                    self.finish_sample(req.source, elapsed)
        except Exception as exc:
            self.fail('CAT transaction', exc)

    def start(self):
        self.threads = [threading.Thread(target=self.reader, args=(s,), name='RX-'+s)
                        for s in self.ports]
        self.threads.append(threading.Thread(target=self.worker, name='CAT'))
        for thread in self.threads:
            thread.start()

    def shutdown(self):
        self.stop.set()
        with self.cv:
            self.cv.notify_all()
        for thread in self.threads:
            thread.join()
        with self.cv:
            active = self.active.sequence if self.active else '-'
            self.emit('END', f'active={active}; pending requests discarded on exit')


def positive_int(value):
    result = int(value)
    if result <= 0:
        raise argparse.ArgumentTypeError('must be positive')
    return result


def arguments(argv=None):
    p = argparse.ArgumentParser(description=f'PyShare {VERSION}: strict FT-2000 CAT FIFO')
    p.add_argument('--inA', '-inA', help='Optional input A')
    p.add_argument('--inB', '-inB', help='Optional input B')
    p.add_argument('--inC', '-inC', help='Optional input C')
    for channel in 'ABC':
        p.add_argument('--b' + channel, type=positive_int, default=115200)
    p.add_argument('--out', '-out', required=True)
    p.add_argument('--bOut', '-bOut', type=int, choices=(4800,9600,19200,38400), default=38400)
    p.add_argument('--stopIn', type=int, choices=(1,2), default=1)
    p.add_argument('--stopOut', type=int, choices=(1,2), default=2)
    p.add_argument('--rtsctsIn', action='store_true')
    p.add_argument('--rtsctsOut', action='store_true')
    p.add_argument('--warn-ms', type=positive_int, default=2000,
                   help='CAT response timeout and interval between IF synchronization attempts')
    p.add_argument('--queue', type=positive_int, default=15,
                   help='Maximum combined pending requests before resynchronizing')
    p.add_argument('--verbose', action='store_true', help='Show all observed CAT traffic and synchronization diagnostics')
    p.add_argument('--quiet', action='store_true', help='Show summaries every 100 client CAT commands and synchronization failures')
    p.add_argument('--version', action='version', version=VERSION)
    a = p.parse_args(argv)
    if not (a.inA or a.inB or a.inC):
        p.error('at least one of --inA, --inB or --inC is required')
    names = [name.casefold() for name in (a.inA, a.inB, a.inC, a.out) if name]
    if len(set(names)) != len(names):
        p.error('all configured serial ports must be distinct')
    return a


def main(argv=None):
    a = arguments(argv)
    try:
        import serial
    except ImportError:
        print('PySerial required: python -m pip install pyserial', file=sys.stderr)
        return 1
    from contextlib import ExitStack
    splitter = None
    def log(line):
        print(line, flush=True)
    try:
        with ExitStack() as stack:
            def open_port(name, baud, stopbits, flow):
                return stack.enter_context(serial.Serial(
                    name, baudrate=baud, bytesize=8, parity='N', stopbits=stopbits,
                    timeout=0.05, write_timeout=1.0, rtscts=flow, xonxoff=False,
                    dsrdtr=False))
            ports = {s: open_port(getattr(a, 'in' + s), getattr(a, 'b' + s), a.stopIn, a.rtsctsIn)
                     for s in 'ABC' if getattr(a, 'in' + s)}
            radio = open_port(a.out, a.bOut, a.stopOut, a.rtsctsOut)
            splitter = Sharer(ports, radio, a.warn_ms/1000, log, a.queue, a.verbose, a.quiet)
            splitter.emit('START', f"PyShare {VERSION} A={a.inA or 'OFF'} B={a.inB or 'OFF'} C={a.inC or 'OFF'} bA={a.bA} bB={a.bB} bC={a.bC} "
                          f'8N{a.stopIn} CAT={a.out} {a.bOut} 8N{a.stopOut} '
                          f'RTSCTS in={a.rtsctsIn} out={a.rtsctsOut}; queue={a.queue}; verbose={a.verbose}; quiet={a.quiet}; strict FIFO; AI must be OFF')
            try:
                splitter.start()
                while not splitter.stop.wait(0.1):
                    pass
            except KeyboardInterrupt:
                splitter.emit('CANCEL', 'Ctrl+C')
                return 130
            finally:
                splitter.shutdown()
            return 1 if splitter.error else 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f'{timestamp()} [ERROR] {type(exc).__name__}: {exc} queue[0|0|0]', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
