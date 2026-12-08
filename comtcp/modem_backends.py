"""Extra modem-line backends. Linux vtty and a two-UART bridge adapter.
No third-party kernel code is bundled. The ordinary UART remains in bridge.py.
"""
import os, select, struct, sys, time, logging
from pathlib import Path
LOG=logging.getLogger('comtcp')

class Vtty:
    # Linux generic ioctl encoding (x86_64, aarch64); other architectures untested.
    def __init__(self,p):
        import fcntl, termios
        self.fcntl=fcntl; self.termios=termios
        self.bits={k:getattr(termios,'TIOCM_'+v) for k,v in {'rts':'RTS','dtr':'DTR','cts':'CTS','dsr':'DSR','cd':'CAR','ri':'RNG'}.items()}
        self.fd=None; self.link=None; self.target=None; self.outputs=0; self.inputs=0
        self.interval=min(p['poll_ms']/1000,p.get('coalesce_ms',0)/1000 or p['poll_ms']/1000)
        self.fd=os.open('/dev/vtmx',os.O_RDWR|os.O_NONBLOCK|os.O_CLOEXEC)
        try:
            num=bytearray(4); fcntl.ioctl(self.fd,0x80045430,num,True)
            self.target='/dev/ttyV'+str(struct.unpack('=I',num)[0]); end=time.monotonic()+3
            while not os.path.exists(self.target):
                if time.monotonic()>end: raise OSError('vtty device node not created')
                time.sleep(.01)
            if p.get('link'):
                link=Path(p['link']).expanduser().absolute(); os.symlink(self.target,link); self.link=link
            LOG.info('[%s] vtty application=%s',p['name'],self.link or self.target)
        except BaseException:
            self.close(); raise
    def _packet(self,timeout):
        if not select.select([self.fd],[],[],timeout)[0]: return b''
        try: data=os.read(self.fd,4097)
        except BlockingIOError: return b''
        if not data: raise OSError('vtty EOF')
        if data[0]==0: return data[1:]
        if data[0]==2:
            if len(data)!=5: raise OSError('invalid vtty modem packet')
            self.outputs=struct.unpack('=I',data[1:])[0]
        elif data[0]==1: pass # local settings; remote UART fixed by JSON
        elif data[0]==3: LOG.debug('vtty BREAK not forwarded')
        else: raise OSError('unknown vtty packet')
        return b''
    def read(self): return self._packet(self.interval)
    def get(self,line): return bool(self.outputs & self.bits[line])
    def set(self,line,value):
        self.inputs=(self.inputs|self.bits[line]) if value else (self.inputs&~self.bits[line])
        self.fcntl.ioctl(self.fd,self.termios.TIOCMSET,struct.pack('=I',self.inputs))
    def write(self,data):
        end=time.monotonic()+.1; view=memoryview(data)
        while view:
            left=end-time.monotonic()
            if left<=0 or not select.select([],[self.fd],[],left)[1]: raise TimeoutError('vtty write blocked')
            try: n=os.write(self.fd,view)
            except BlockingIOError: continue
            if not n: raise OSError('vtty zero write')
            view=view[n:]
    def flush_stale(self):
        # Bound draining even with a continuously writing application.
        for _ in range(256):
            if not select.select([self.fd],[],[],0)[0]: return
            self._packet(0)
        raise OSError('vtty backlog did not drain')
    def close(self):
        if self.link:
            try:
                if os.readlink(self.link)==self.target: self.link.unlink()
            except OSError: pass
        if self.fd is not None: os.close(self.fd); self.fd=None

class DualUART:
    """Bridge-side A handles data/RTS/DTR; B provides two extra outputs.
    A third UART, attached to the application, is wired as documented.
    """
    def __init__(self,p,serial_class):
        self.primary=None; self.aux=None; self.next_probe=0
        try:
            self.primary=serial_class(p)
            q=dict(p,device=p['aux_device'],handshake='none',safe_outputs={'rts':p['safe_outputs'].get('out1',False),'dtr':p['safe_outputs'].get('out2',False)})
            self.aux=serial_class(q)
        except BaseException:
            self.close(); raise
    def read(self):
        if time.monotonic()>=self.next_probe:
            # Detect an unplugged auxiliary UART even if no line has changed.
            self.aux.get('cts'); self.next_probe=time.monotonic()+1
        return self.primary.read()
    def write(self,data): self.primary.write(data)
    def get(self,line): return self.primary.get(line)
    def set(self,line,value):
        if line in ('out1','out2'): self.aux.set({'out1':'rts','out2':'dtr'}[line],value)
        else: self.primary.set(line,value)
    def flush_stale(self): self.primary.flush_stale(); self.aux.flush_stale()
    def close(self):
        for port in (self.primary,self.aux):
            if port:
                try: port.close()
                except OSError: pass
