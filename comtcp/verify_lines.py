"""End-to-end bench test. Do NOT connect a transmitter during this test."""
import argparse, itertools, time
from bridge import SerialPort, DualUART

LINES=('cts','dsr','cd','ri')
OUTPUTS=('rts','dtr')
PATTERNS=list(itertools.product((False,True),repeat=2))
RETURN_PATTERNS=list(itertools.product((False,True),repeat=4))
MAGIC=b'\x00\xffCT'
def cfg(port,baud,aux=None):
    return dict(device=port,aux_device=aux,baudrate=baud,bytesize=8,parity='N',stopbits=1,handshake='none',poll_ms=2,safe_outputs={})
def send(io,typ,n): io.write(MAGIC+bytes((typ,n)))
def receive(io,typ,n,timeout=10):
    expected=MAGIC+bytes((typ,n)); buf=bytearray(); end=time.monotonic()+timeout
    while time.monotonic()<end:
        buf.extend(io.read())
        if expected in buf: return
        if len(buf)>8192: raise RuntimeError('unexpected serial traffic')
    raise TimeoutError(f'missing frame {typ}/{n}; received {bytes(buf)!r}')
def wait_lines(io,names,values):
    end=time.monotonic()+3
    while time.monotonic()<end:
        state=tuple(io.get(x) for x in names)
        if state==values: return
        time.sleep(.005)
    raise RuntimeError(f'{names}: expected {values}, got {state}')
def drive(io,names,values):
    for name,value in zip(names,values): io.set(name,value)
def app(io):
    drive(io,OUTPUTS,(False,False)); time.sleep(.3)
    send(io,1,0); receive(io,2,0)
    for i,values in enumerate(PATTERNS):
        drive(io,OUTPUTS,values); time.sleep(.05); send(io,3,i); receive(io,4,i)
        print('RTS/DTR',values,'PASS',flush=True)
    drive(io,OUTPUTS,(False,False))
    for i,values in enumerate(RETURN_PATTERNS):
        send(io,5,i); receive(io,6,i); wait_lines(io,LINES,values); send(io,7,i)
        print('CTS/DSR/DCD/RI',values,'PASS',flush=True)
    send(io,8,0); receive(io,9,0)
def fixture(io):
    receive(io,1,0,60); send(io,2,0)
    for i,values in enumerate(PATTERNS):
        receive(io,3,i); wait_lines(io,('cts','dsr'),values); send(io,4,i)
        print('RTS/DTR',values,'PASS',flush=True)
    for i,values in enumerate(RETURN_PATTERNS):
        receive(io,5,i); drive(io,('rts','dtr','out1','out2'),values); time.sleep(.05); send(io,6,i); receive(io,7,i)
        print('CTS/DSR/DCD/RI',values,'PASS',flush=True)
    receive(io,8,0); send(io,9,0)
def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('role',choices=['app','fixture']); p.add_argument('--port',required=True); p.add_argument('--aux'); p.add_argument('--baud',type=int,default=38400); p.add_argument('--bench-only',action='store_true',required=True); a=p.parse_args()
    if a.role=='fixture' and not a.aux: p.error('fixture requires --aux')
    io=DualUART(cfg(a.port,a.baud,a.aux),SerialPort) if a.role=='fixture' else SerialPort(cfg(a.port,a.baud))
    try:
        (app if a.role=='app' else fixture)(io); print('PASS: binary request/reply, all 20 line combinations')
    finally:
        for line in (('rts','dtr','out1','out2') if a.role=='fixture' else OUTPUTS):
            try: io.set(line,False)
            except Exception: pass
        io.close()
if __name__=='__main__': main()
