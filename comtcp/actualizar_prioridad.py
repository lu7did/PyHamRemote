#!/usr/bin/env python3
"""Apply COMTCP v0.4.3 to the exact v0.4.2 GitHub baseline; no network needed."""
import argparse
import hashlib
from pathlib import Path
import os
import shutil
import tempfile

BASE_BLOB='0da42bdfc1cf4718ed134019222e2a1a6bb6579c'
BASE_COMMIT='ab0e44ca1745cebdbf16c46f7ab9e3c29f32cb47'
EDITS=[
("VERSION = '0.4.2'", "VERSION = '0.4.3'"),
('from modem_backends import Vtty, DualUART', 'from modem_backends import Vtty, DualUART\nfrom priority_scheduler import ChannelScheduler, validate_priority, elevate_worker'),
("        p.setdefault('safe_outputs',{}); p.setdefault('arm_on_low',[])", "        p.setdefault('safe_outputs',{}); p.setdefault('arm_on_low',[])\n        validate_priority(p)"),
("        self.out=queue.Queue(maxsize=cfg['queue_frames']*len(cfg['ports']))", "        self.out=ChannelScheduler(cfg,DATA,LINES,UP,DOWN)\n        self.wake_tx=None"),
("    def fail(self,reason):\n        with self.lock:", "    def notify(self):\n        wake_tx=self.wake_tx\n        if wake_tx is not None:\n            try: wake_tx.send(b'\\x01')\n            except OSError: pass\n    def fail(self,reason):\n        with self.lock:"),
("            self.reason=str(reason); self.closed.set()", "            self.reason=str(reason); self.closed.set()\n            self.notify()"),
("        try: self.out.put_nowait(frame(k,c,p)); return True", "        try:\n            self.out.put(c,k,frame(k,c,p),decode(p) if k==LINES else None)\n            self.notify()\n            return True"),
("        try: self.inbox[c].put_nowait((k,p,arrived))", "        self.out.observe_rx(c,k,p)\n        try: self.inbox[c].put_nowait((k,p,arrived))"),
("        frame_started=None; write_started=None; write_wants_read=False; read_wants_write=False\n        try:\n            while not stop.is_set() and not self.closed.is_set():", "        frame_started=None; write_started=None; write_wants_read=False; read_wants_write=False\n        wake_rx=None\n        try:\n            if self.out.enabled:\n                try:\n                    wake_rx,self.wake_tx=socket.socketpair()\n                    wake_rx.setblocking(False); self.wake_tx.setblocking(False)\n                except OSError as exc:\n                    if wake_rx is not None: wake_rx.close()\n                    if self.wake_tx is not None: self.wake_tx.close()\n                    wake_rx=None; self.wake_tx=None\n                    LOG.warning('scheduler wake socket unavailable; using timed polling: %s',exc)\n            while not stop.is_set() and not self.closed.is_set():"),
("                r,w,_=select.select([sock],[sock] if want_write else [],[],0 if internal else 0.002)", "                readers=[sock] if wake_rx is None else [sock,wake_rx]\n                r,w,_=select.select(readers,[sock] if want_write else [],[],0 if internal else (0.001 if self.out.enabled else 0.002))\n                if wake_rx is not None and wake_rx in r:\n                    try: wake_rx.recv(4096)\n                    except BlockingIOError: pass\n                    r.remove(wake_rx)"),
("            self.fail('shutdown'); self.sock.close()", "            self.fail('shutdown'); self.sock.close()\n            wake_tx=self.wake_tx; self.wake_tx=None\n            if wake_rx is not None: wake_rx.close()\n            if wake_tx is not None: wake_tx.close()"),
("            self.count.clear(); self.last_report=now", "            if s is not None and s.out.enabled:\n                LOG.info('[%s:%s] SCHED %s',self.cid,self.p['name'],s.out.report(self.cid))\n            self.count.clear(); self.last_report=now"),
("    def run(self):\n        try:\n            while not self.hub.stop.is_set():", "    def run(self):\n        elevate_worker(self.p)\n        try:\n            while not self.hub.stop.is_set():"),
]

def git_blob(data):
    return hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()


def transform(source):
    for old,new in EDITS:
        if source.count(old)!=1:
            raise ValueError(f'Expected one anchor: {old[:100]!r}; got {source.count(old)}')
        source=source.replace(old,new,1)
    compile(source,'bridge.py','exec')
    return source


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true',help='validate baseline and changes without writing')
    args=parser.parse_args()
    root=Path(__file__).resolve().parent
    target=root/'bridge.py'; raw=target.read_bytes()
    data=raw.replace(b'\r\n',b'\n')
    if git_blob(data)!=BASE_BLOB:
        raise SystemExit(f'ERROR: bridge.py does not match GitHub v0.4.2 blob {BASE_BLOB}; got {git_blob(data)}. No changes made.')
    out=transform(data.decode('utf-8')).encode('utf-8')
    module=root/'priority_scheduler.py'
    compile(module.read_text(encoding='utf-8'),str(module),'exec')
    if args.check:
        print('OK: exact baseline, all anchors, Python syntax'); return
    backup=root/'bridge.py.v0.4.2.bak'
    if backup.exists() and backup.read_bytes()!=raw:
        raise SystemExit('ERROR: existing backup differs; no changes made.')
    if not backup.exists(): shutil.copy2(target,backup)
    with tempfile.NamedTemporaryFile(dir=root,delete=False) as f:
        tmp=Path(f.name); f.write(out.replace(b'\n',b'\r\n') if b'\r\n' in raw else out)
    try: os.replace(tmp,target)
    finally:
        if tmp.exists(): tmp.unlink()
    print(f'OK: bridge.py updated to 0.4.3; backup: {backup.name}')

if __name__=='__main__': main()
