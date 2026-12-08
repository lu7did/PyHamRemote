#!/usr/bin/env python3
"""Actualiza exclusivamente la telemetría de comtcp 0.4.1 a 0.4.2."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import tempfile

BASE_BLOB = '246db9d385b2805cfad5d0b179525350ba0c140c'
EDITS = (
    ("VERSION = '0.4.1'", "VERSION = '0.4.2'"),
    ("self.last_report=time.monotonic(); self.last_error=None; self.advertised=False",
     "self.last_report=time.monotonic(); self.last_error=None; self.advertised=False\n        self.serial_reported_up=False"),
    ("        LOG.debug('[%s:%s] initial lines=%s read_map=%s write_map=%s'",
     "        self.serial_reported_up=True\n        LOG.debug('[%s:%s] initial lines=%s read_map=%s write_map=%s'"),
    ("LOG.info('[%s:%s] TCP->serial coalesce idle=%gms max=%gms limit=%dB'",
     "LOG.debug('[%s:%s] TCP->serial coalesce idle=%gms max=%gms limit=%dB'"),
    ("            self.io=None\n            # Reset the entire TCP generation",
     "            self.io=None\n            if self.serial_reported_up:\n                LOG.info('[%s:%s] serial DOWN',self.cid,self.p['name'])\n                self.serial_reported_up=False\n            # Reset the entire TCP generation"),
    ("    if not ctx: LOG.warning('TLS disabled:",
     "    if not args.verbose: cfg['telemetry_seconds']=60\n    if not ctx: LOG.warning('TLS disabled:"),
)


def blob_sha(data):
    return hashlib.sha1(b'blob '+str(len(data)).encode('ascii')+b'\0'+data).hexdigest()


def transform(source):
    for old, new in EDITS:
        if source.count(old) != 1:
            raise ValueError(f'No se encontró exactamente una vez: {old!r}')
        source = source.replace(old, new, 1)
    compile(source, 'bridge.py', 'exec')
    return source


def update(path, check=False):
    raw = path.read_bytes()
    normalized = raw.replace(b'\r\n', b'\n')
    digest = blob_sha(normalized)
    if digest != BASE_BLOB:
        raise ValueError(f'La base no coincide con bridge.py 0.4.1 verificado.\n'
                         f'Esperado: {BASE_BLOB}\nEncontrado: {digest}\n'
                         'No se realizó ningún cambio.')
    result = transform(normalized.decode('utf-8')).encode('utf-8')
    if b'\r\n' in raw:
        result = result.replace(b'\n', b'\r\n')
    if check:
        print('OK: base 0.4.1 exacta; seis modificaciones verificadas; sintaxis válida.')
        return
    backup = path.with_name(path.name+'.v0.4.1.bak')
    if backup.exists():
        raise ValueError(f'Ya existe {backup}; no se sobrescribirá.')
    fd, tmp = tempfile.mkstemp(prefix='.bridge-',suffix='.py',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(result)
            f.flush()
            os.fsync(f.fileno())
        shutil.copymode(path,tmp)
        shutil.copy2(path,backup)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
    print(f'OK: {path} actualizado a 0.4.2. Respaldo: {backup}')
    print('com2tcp.py y tcp2com.py comparten este módulo; no se cambiaron los JSON.')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bridge',type=Path,default=Path('bridge.py'))
    p.add_argument('--check',action='store_true',help='Verificar sin escribir')
    args=p.parse_args()
    try:
        update(args.bridge.resolve(),args.check)
    except (OSError,ValueError,SyntaxError) as exc:
        p.exit(1,f'ERROR: {exc}\n')
    return 0

if __name__=='__main__':
    raise SystemExit(main())
