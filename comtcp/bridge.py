"""COM/TCP multiplexed bridge, wire protocol v2. Python >= 3.10."""
from __future__ import annotations
import argparse, collections, errno, hashlib, hmac, json, logging, os, queue
import re, secrets, select, signal, socket, ssl, struct, sys, threading, time
from pathlib import Path

VERSION = '0.4.2'
LOG = logging.getLogger('comtcp')
HEADER = struct.Struct('!BHI')  # type, channel (1..65535), payload length
HELLO, CHALLENGE, PROOF, ACCEPT, DATA, LINES, UP, DOWN, PING = range(1,10)
MAX_FRAME = 65536
CHUNK = 4096
READ_TIMEOUT = 0.02
HEARTBEAT = 2.0
DEADLINE = 8.0
ITERATIONS = 300_000
DOMAIN = b'COMTCP/v2\0'
INPUTS = {'cts','dsr','cd','ri'}
OUTPUTS = {'rts','dtr','out1','out2'}
from modem_backends import Vtty, DualUART

class ProtocolError(Exception): pass

def encode(obj):
    return json.dumps(obj, separators=(',', ':'), sort_keys=True).encode('utf-8')

def decode(raw):
    try: return json.loads(raw.decode('utf-8'))
    except (ValueError, UnicodeError) as exc: raise ProtocolError('invalid JSON') from exc

def frame(kind, channel=0, payload=b''):
    if len(payload)>MAX_FRAME: raise ProtocolError('oversize frame')
    return HEADER.pack(kind,channel,len(payload))+payload

def exact(sock,n,deadline):
    buf=bytearray()
    while len(buf)<n:
        if time.monotonic()>=deadline: raise TimeoutError('receive deadline')
        try: data=sock.recv(n-len(buf))
        except socket.timeout: continue
        if not data: raise EOFError('peer closed')
        buf.extend(data)
    return bytes(buf)

def recv_frame(sock, timeout=DEADLINE):
    deadline=time.monotonic()+timeout
    kind,channel,n=HEADER.unpack(exact(sock,HEADER.size,deadline))
    if n>MAX_FRAME: raise ProtocolError('oversize frame')
    return kind,channel,exact(sock,n,deadline)

def expect(sock,kind):
    k,c,p=recv_frame(sock,15)
    if k!=kind or c: raise ProtocolError('unexpected authentication frame')
    return p

def derive(keyword,challenge):
    return hashlib.pbkdf2_hmac('sha256', keyword.encode('utf-8'), DOMAIN+challenge, ITERATIONS)

def proof(key,role,hello,challenge):
    return hmac.digest(key, DOMAIN+role+b'\0'+hashlib.sha256(hello).digest()+challenge,'sha256')

def authenticate(sock,cfg,server):
    ids=sorted(cfg['ports'])
    # Match both directions, so a legacy/data-only peer cannot silently omit a signal.
    caps={str(i):{'read':sorted(cfg['ports'][i].get('read_lines',{})), 'write':sorted(cfg['ports'][i].get('write_lines',{}))} for i in ids}
    expected={i:{'read':v['write'],'write':v['read']} for i,v in caps.items()}
    if server:
        hello=expect(sock,HELLO)
        obj=decode(hello)
        if not isinstance(obj,dict) or obj.get('version')!=2 or obj.get('channels')!=ids or obj.get('lines')!=expected:
            raise ProtocolError('protocol version, channel IDs or signal contract differ')
        nonce=obj.get('nonce')
        if not isinstance(nonce,str) or not re.fullmatch(r'[0-9a-f]{64}',nonce): raise ProtocolError('invalid nonce')
        challenge=secrets.token_bytes(32)
        sock.sendall(frame(CHALLENGE,0,challenge))
        key=derive(cfg['keyword'],challenge)
        if not hmac.compare_digest(expect(sock,PROOF),proof(key,b'client',hello,challenge)):
            raise ProtocolError('authentication failed')
        sock.sendall(frame(ACCEPT,0,proof(key,b'server',hello,challenge)))
    else:
        hello=encode({'version':2,'channels':ids,'lines':caps,'nonce':secrets.token_hex(32)})
        sock.sendall(frame(HELLO,0,hello))
        challenge=expect(sock,CHALLENGE)
        if len(challenge)!=32: raise ProtocolError('invalid challenge')
        key=derive(cfg['keyword'],challenge)
        sock.sendall(frame(PROOF,0,proof(key,b'client',hello,challenge)))
        if not hmac.compare_digest(expect(sock,ACCEPT),proof(key,b'server',hello,challenge)):
            raise ProtocolError('server authentication failed')

def load_config(path,server):
    with open(path,encoding='utf-8-sig') as f: cfg=json.load(f)
    if not isinstance(cfg,dict) or not isinstance(cfg.get('keyword'),str) or not cfg['keyword']:
        raise ValueError('keyword must be a nonempty string')
    if cfg['keyword']=='CAMBIAR_ESTA_CLAVE' or len(cfg['keyword'])<16:
        LOG.warning('Use a long random keyword on both ends before production')
    ports=cfg.get('ports')
    if not isinstance(ports,list) or not ports: raise ValueError('ports must be a nonempty list')
    result={}; devices=set()
    for original in ports:
        p=dict(original); cid=p.get('id')
        if type(cid) is not int or not 1<=cid<=65535 or cid in result: raise ValueError('invalid/duplicate channel id')
        p.setdefault('name',str(cid)); p.setdefault('backend','serial')
        p.setdefault('baudrate',9600); p.setdefault('bytesize',8); p.setdefault('parity','N'); p.setdefault('stopbits',1)
        p.setdefault('handshake','none'); p.setdefault('poll_ms',5)
        p.setdefault('safe_outputs',{}); p.setdefault('arm_on_low',[])
        p.setdefault('coalesce_ms',0); p.setdefault('coalesce_max_ms',20)
        for key,lo,hi in (('coalesce_ms',0,1000),('coalesce_max_ms',1,1000)):
            if type(p[key]) not in (int,float) or not lo<=p[key]<=hi:
                raise ValueError(f'channel {cid}: {key} must be {lo}..{hi} ms')
        if p['coalesce_ms']>p['coalesce_max_ms']:
            raise ValueError(f'channel {cid}: coalesce_max_ms must be >= coalesce_ms')
        if type(p['baudrate']) is not int or p['baudrate']<=0 or p['bytesize'] not in (5,6,7,8) or p['parity'] not in ('N','E','O','M','S') or p['stopbits'] not in (1,1.5,2): raise ValueError(f'channel {cid}: invalid serial settings')
        if p['handshake'] not in ('none','rtscts','dsrdtr','xonxoff'): raise ValueError(f'channel {cid}: invalid handshake')
        if not 1<=p['poll_ms']<=1000: raise ValueError('poll_ms must be 1..1000')
        p.setdefault('require_all_lines',True)
        if type(p['require_all_lines']) is not bool: raise ValueError('require_all_lines must be boolean')
        if p['backend']=='pty':
            if p['require_all_lines']: raise ValueError('PTY cannot support all six signals; only explicit data-only testing is allowed')
            if os.name=='nt': raise ValueError('PTY not supported on Windows; use serial + virtual driver')
            p.setdefault('read_lines',{}); p.setdefault('write_lines',{})
            if p['read_lines'] or p['write_lines'] or p['handshake']!='none' or p['safe_outputs'] or p['arm_on_low']: raise ValueError('PTY supports bytes only, without modem lines or handshake')
            if p.get('link') and not isinstance(p['link'],str): raise ValueError('link must be a path')
            dev=p.get('link')
        elif p['backend']=='vtty':
            if server or not sys.platform.startswith('linux'): raise ValueError('vtty requires Linux client')
            if p['handshake']!='none': raise ValueError('vtty hardware/software handshake not validated; use manual signals')
            dev=p.get('link')
            p.setdefault('read_lines',{'rts':'rts','dtr':'dtr'})
            p.setdefault('write_lines',{x:x for x in INPUTS})
        elif p['backend'] in ('serial','dual_uart'):
            dev=p.get('device')
            if not isinstance(dev,str) or not dev: raise ValueError(f'channel {cid}: device required')
            p.setdefault('read_lines',{'cts':'cts','dsr':'dsr','cd':'cd','ri':'ri'} if server else {'rts':'cts','dtr':'dsr'})
            p.setdefault('write_lines',{'rts':'rts','dtr':'dtr'} if server else {'cts':'rts','dsr':'dtr','cd':'out1','ri':'out2'} if p.get('com0com_extended') or p['backend']=='dual_uart' else {'cts':'rts','dsr':'dtr'})
            if p['backend']=='dual_uart':
                if server or p['handshake']!='none': raise ValueError('dual_uart requires client with manual signals')
                aux=p.get('aux_device')
                if not isinstance(aux,str) or not aux: raise ValueError('aux_device required')
                key=os.path.normcase(os.path.abspath(aux))
                if key in devices: raise ValueError('duplicate auxiliary device')
                devices.add(key)
            if p['handshake']=='rtscts' and 'rts' in p['write_lines'].values(): raise ValueError('RTS/CTS handshake conflicts with manual RTS mapping; remove mapping explicitly')
            if p['handshake']=='dsrdtr' and 'dtr' in p['write_lines'].values(): raise ValueError('DSR/DTR handshake conflicts with manual DTR mapping; remove mapping explicitly')
            if {'out1','out2'} & set(p['write_lines'].values()) and p['backend']!='dual_uart' and (os.name!='nt' or server or not p.get('com0com_extended',False)):
                raise ValueError('OUT1/OUT2 allowed only on Windows client with com0com_extended=true')
        else: raise ValueError('unknown backend')
        remote_out={'rts','dtr'} if server else INPUTS
        local_out=INPUTS if server else {'rts','dtr'}
        if not isinstance(p['read_lines'],dict) or not set(p['read_lines'])<=local_out or not set(p['read_lines'].values())<=(OUTPUTS if p['backend']=='vtty' else INPUTS): raise ValueError('invalid read_lines map')
        if not isinstance(p['write_lines'],dict) or not set(p['write_lines'])<=remote_out or not set(p['write_lines'].values())<=(INPUTS if p['backend']=='vtty' else OUTPUTS) or len(set(p['write_lines'].values()))!=len(p['write_lines']): raise ValueError('invalid write_lines map (destinations must be unique)')
        if p['require_all_lines'] and (set(p['read_lines'])!=local_out or set(p['write_lines'])!=remote_out or len(set(p['read_lines'].values()))!=len(local_out)):
            raise ValueError(f'channel {cid}: all six independent RS-232 signals required')
        if p['require_all_lines'] and p['handshake']!='none':
            raise ValueError('full manual RS-232 control requires handshake=none (no driver-owned signals or XON/XOFF byte filtering)')
        if not isinstance(p['safe_outputs'],dict) or not set(p['safe_outputs'])<=set(p['write_lines'].values()) or any(type(v) is not bool for v in p['safe_outputs'].values()): raise ValueError('safe_outputs must be booleans for mapped outputs')
        if not isinstance(p['arm_on_low'],list) or not set(p['arm_on_low'])<=set(p['write_lines']): raise ValueError('invalid arm_on_low sources')
        if any(p['safe_outputs'].get(p['write_lines'][x],False) for x in p['arm_on_low']): raise ValueError('arm_on_low requires safe output false')
        if dev:
            key=os.path.normcase(os.path.abspath(os.path.expanduser(dev)))
            if key in devices: raise ValueError('duplicate local device/link')
            devices.add(key)
        result[cid]=p
    cfg['ports']=result
    for name,default,minimum,maximum in [('queue_frames',128,8,4096),('telemetry_seconds',30,1,3600),('retry_seconds',2,0.1,300)]:
        cfg.setdefault(name,default)
        if not isinstance(cfg[name],(int,float)) or not minimum<=cfg[name]<=maximum: raise ValueError(f'invalid {name}')
    if type(cfg['queue_frames']) is not int: raise ValueError('queue_frames must be integer')
    return cfg

class Pty:
    """Data-only POSIX PTY; keep slave alive so applications can reopen it."""
    def __init__(self,p):
        import tty
        self.master,self.slave=os.openpty(); self.link=None; self.target=None
        self.read_timeout=min(READ_TIMEOUT,p.get('coalesce_ms',0)/1000 or READ_TIMEOUT)
        try:
            tty.setraw(self.slave); os.set_blocking(self.master,False)
            self.target=os.ttyname(self.slave)
            if p.get('link'):
                link=Path(p['link']).expanduser().absolute()
                # Never replace an existing file or another process's link.
                os.symlink(self.target,link); self.link=link
            LOG.info('[%s] PTY application=%s actual=%s (data only)',p['name'],self.link or self.target,self.target)
        except BaseException:
            self.close(); raise
    def read(self):
        import select
        if not select.select([self.master],[],[],self.read_timeout)[0]: return b''
        try: return os.read(self.master,CHUNK)
        except BlockingIOError: return b''
    def write(self,data):
        import select
        end=time.monotonic()+0.5; view=memoryview(data)
        while view:
            left=end-time.monotonic()
            if left<=0 or not select.select([],[self.master],[],left)[1]: raise TimeoutError('PTY write blocked')
            try: n=os.write(self.master,view)
            except BlockingIOError: continue
            if not n: raise OSError('zero PTY write')
            view=view[n:]
    def flush_stale(self):
        import termios
        termios.tcflush(self.slave,termios.TCIOFLUSH)
    def get(self,line): raise OSError('PTY modem lines unsupported')
    def set(self,line,value): raise OSError('PTY modem lines unsupported')
    def close(self):
        if self.link:
            try:
                if os.readlink(self.link)==self.target: self.link.unlink()
            except OSError: pass
        for fd in (self.master,self.slave):
            try: os.close(fd)
            except OSError: pass

class SerialPort:
    def __init__(self,p):
        import serial
        self.s=serial.Serial(port=None,baudrate=p['baudrate'],bytesize=p['bytesize'],parity=p['parity'],stopbits=p['stopbits'],timeout=min(READ_TIMEOUT,p['poll_ms']/1000,p.get('coalesce_ms',0)/1000 or READ_TIMEOUT),write_timeout=0.1,xonxoff=p['handshake']=='xonxoff',rtscts=p['handshake']=='rtscts',dsrdtr=p['handshake']=='dsrdtr')
        try:
            if p['handshake']!='rtscts': self.s.rts=p['safe_outputs'].get('rts',False)
            if p['handshake']!='dsrdtr': self.s.dtr=p['safe_outputs'].get('dtr',False)
            self.s.port=p['device']; self.s.open()
            self.flush_stale()
        except BaseException:
            self.s.close(); raise
    def read(self):
        return self.s.read(min(CHUNK,max(1,self.s.in_waiting)))
    def write(self,data):
        if self.s.write(data)!=len(data): raise OSError('short serial write')
    def flush_stale(self):
        self.s.reset_input_buffer(); self.s.reset_output_buffer()
    def get(self,line): return bool(getattr(self.s,line))
    def set(self,line,value):
        if line in ('rts','dtr'): setattr(self.s,line,value)
        else: self._extended(line,value)
    def _extended(self,line,value):
        # com0com-specific UART MCR OUT1/OUT2, not a generic physical UART API.
        import ctypes as C
        from ctypes import wintypes as W
        from serial import win32
        kernel=C.WinDLL('kernel32',use_last_error=True)
        ioctl=kernel.DeviceIoControl
        ioctl.argtypes=[W.HANDLE,W.DWORD,W.LPVOID,W.DWORD,W.LPVOID,W.DWORD,C.POINTER(W.DWORD),C.POINTER(win32.OVERLAPPED)]
        ioctl.restype=W.BOOL
        def call(number,inp,out):
            ov=win32.OVERLAPPED(); ov.hEvent=win32.CreateEvent(None,True,False,None)
            if not ov.hEvent: raise C.WinError()
            count=W.DWORD()
            try:
                ok=ioctl(self.s._port_handle,(0x1b<<16)|(number<<2),C.byref(inp) if inp is not None else None,4 if inp is not None else 0,C.byref(out) if out is not None else None,4 if out is not None else 0,C.byref(count),C.byref(ov))
                if not ok:
                    error=C.get_last_error()
                    if error!=997: raise C.WinError(error)
                    if not win32.GetOverlappedResult(self.s._port_handle,C.byref(ov),C.byref(count),True): raise C.WinError()
                if out is not None and count.value!=4: raise OSError('invalid MCR response')
            finally: win32.CloseHandle(ov.hEvent)
        mcr=W.ULONG(); call(37,None,mcr)
        bit={'out1':4,'out2':8}[line]; mcr.value=(mcr.value|bit) if value else (mcr.value&~bit)
        call(38,mcr,None)
    def close(self): self.s.close()

class Session:
    def __init__(self,sock,cfg):
        self.sock=sock; self.closed=threading.Event(); self.reason='closed'; self.lock=threading.Lock()
        self.out=queue.Queue(maxsize=cfg['queue_frames']*len(cfg['ports']))
        self.inbox={cid:queue.Queue(maxsize=cfg['queue_frames']) for cid in cfg['ports']}
    def fail(self,reason):
        with self.lock:
            if self.closed.is_set(): return
            self.reason=str(reason); self.closed.set()
            # The network loop owns the socket (including TLS). It checks
            # closed at least every 20 ms; no concurrent SSL calls.
    def send(self,k,c,p=b''):
        if self.closed.is_set(): return False
        LOG.debug('TCP TX type=%d channel=%d bytes=%d',k,c,len(p))
        try: self.out.put_nowait(frame(k,c,p)); return True
        except queue.Full: self.fail(f'TCP transmit queue overflow (channel {c})'); return False
    def dispatch(self,k,c,p):
        arrived=time.monotonic()
        LOG.debug('TCP RX type=%d channel=%d bytes=%d',k,c,len(p))
        if k==PING and c==0 and not p: return
        if c not in self.inbox or k not in (DATA,LINES,UP,DOWN): raise ProtocolError('invalid operational frame')
        if (k in (UP,DOWN) and p) or (k==DATA and not 0<len(p)<=CHUNK): raise ProtocolError('invalid frame payload')
        if k==LINES:
            p=decode(p)
            if not isinstance(p,dict) or not set(p)<=(INPUTS|{'rts','dtr'}) or any(type(v) is not bool for v in p.values()): raise ProtocolError('invalid line state')
        try: self.inbox[c].put_nowait((k,p,arrived))
        except queue.Full: raise ProtocolError(f'channel {c} receive queue overflow')
    def run(self,stop):
        sock=self.sock; sock.setblocking(False)
        buf=bytearray(); pending=None; last_rx=last_tx=time.monotonic()
        frame_started=None; write_started=None; write_wants_read=False; read_wants_write=False
        try:
            while not stop.is_set() and not self.closed.is_set():
                now=time.monotonic()
                if now-last_rx>=DEADLINE or (frame_started is not None and now-frame_started>=DEADLINE): raise TimeoutError('receive heartbeat/frame deadline')
                if pending is None:
                    try: pending=memoryview(self.out.get_nowait())
                    except queue.Empty:
                        if now-last_tx>=HEARTBEAT: pending=memoryview(frame(PING))
                    if pending is not None: write_started=now
                elif now-write_started>=DEADLINE: raise TimeoutError('transmit deadline')
                # A single thread operates on the TLS object. Handle the
                # uncommon cross-direction WANT_READ/WANT_WRITE as well.
                want_write=(pending is not None and not write_wants_read) or read_wants_write
                internal=isinstance(sock,ssl.SSLSocket) and sock.pending()>0
                r,w,_=select.select([sock],[sock] if want_write else [],[],0 if internal else 0.002)
                if pending is not None and not read_wants_write and ((write_wants_read and (r or internal)) or (not write_wants_read and w)):
                    try:
                        n=sock.send(pending)
                        if n<=0: raise EOFError('zero TCP write')
                        pending=pending[n:] if n<len(pending) else None
                        last_tx=time.monotonic(); write_wants_read=False
                    except ssl.SSLWantReadError: write_wants_read=True
                    except (ssl.SSLWantWriteError,BlockingIOError): write_wants_read=False
                if not write_wants_read and ((read_wants_write and w) or (not read_wants_write and (r or internal))):
                    try:
                        data=sock.recv(65536)
                        if not data: raise EOFError('peer closed')
                        if not buf: frame_started=time.monotonic()
                        buf.extend(data); read_wants_write=False
                        offset=0
                        while len(buf)-offset>=HEADER.size:
                            k,c,n=HEADER.unpack_from(buf,offset)
                            if n>MAX_FRAME: raise ProtocolError('oversize frame')
                            end=offset+HEADER.size+n
                            if end>len(buf): break
                            self.dispatch(k,c,bytes(buf[offset+HEADER.size:end]))
                            last_rx=time.monotonic(); offset=end
                        if offset:
                            del buf[:offset]
                            frame_started=time.monotonic() if buf else None
                    except ssl.SSLWantWriteError: read_wants_write=True
                    except (ssl.SSLWantReadError,BlockingIOError): read_wants_write=False
        except Exception as exc: self.fail(f'TCP session: {exc}')
        finally:
            self.fail('shutdown'); self.sock.close()

class Hub:
    def __init__(self): self.active=None; self.stop=threading.Event()

class Worker(threading.Thread):
    def __init__(self,p,cfg,hub):
        super().__init__(name=f"serial-{p['id']}",daemon=True)
        self.p=p; self.cid=p['id']; self.cfg=cfg; self.hub=hub; self.io=None; self.session=None; self.remote_up=False
        self.last_lines=None; self.applied={}; self.armed=set(); self.count=collections.Counter(); self.retry_at=0; self.poll_at=0
        self.last_report=time.monotonic(); self.last_error=None; self.advertised=False
        self.serial_reported_up=False
        self.coalesce_idle=p.get('coalesce_ms',0)/1000
        self.coalesce_max=p.get('coalesce_max_ms',20)/1000
        self.rx_pending=bytearray(); self.rx_chunks=0
        self.rx_first=None; self.rx_last=None
    def take_pending(self):
        data=bytes(self.rx_pending); chunks=self.rx_chunks
        self.rx_pending.clear(); self.rx_chunks=0; self.rx_first=None; self.rx_last=None
        return data,chunks
    def discard_pending(self,reason):
        data,_=self.take_pending()
        if data:
            self.count['dropped_rx']+=len(data)
            LOG.debug('[%s:%s] dropped coalesced RX %dB (%s)',self.cid,self.p['name'],len(data),reason)
    def write_received(self,data,chunks=0):
        if not self.io or not self.remote_up or not self.session or self.session.closed.is_set() or self.hub.stop.is_set():
            self.count['dropped_rx']+=len(data)
            return
        self.io.write(data); self.count['tcp_to_serial']+=len(data)
        if chunks:
            LOG.debug('[%s:%s] TCP->serial COALESCED %dB chunks=%d %r',self.cid,self.p['name'],len(data),chunks,data)
        else:
            LOG.debug('[%s:%s] TCP->serial DATA %dB %r',self.cid,self.p['name'],len(data),data)
    def flush_pending(self):
        if not self.rx_pending: return
        data,chunks=self.take_pending()
        self.write_received(data,chunks)
    def flush_due(self,now=None):
        if not self.rx_pending: return
        if not self.io or not self.remote_up or not self.session or self.session.closed.is_set() or self.hub.stop.is_set():
            self.discard_pending('channel unavailable'); return
        if now is None:
            # Do not expire an idle window against worker time while frames
            # already received by the network thread still await processing.
            if not self.session.inbox[self.cid].empty(): return
            now=time.monotonic()
        if now-self.rx_last>=self.coalesce_idle or now-self.rx_first>=self.coalesce_max:
            self.flush_pending()
    def receive_data(self,data,arrived):
        if not self.coalesce_idle:
            self.write_received(data); return
        now=arrived
        self.flush_due(now)
        # Bound each write to CHUNK and preserve every byte in order.
        if self.rx_pending and len(self.rx_pending)+len(data)>CHUNK:
            self.flush_pending()
        if not self.rx_pending: self.rx_first=now
        self.rx_pending.extend(data); self.rx_last=now; self.rx_chunks+=1
        if len(self.rx_pending)>=CHUNK: self.flush_pending()
    def safe(self):
        self.armed.clear(); self.applied.clear()
        if self.io:
            errors=[]
            for out in self.p['write_lines'].values():
                try: self.io.set(out,self.p['safe_outputs'].get(out,False))
                except Exception as exc: errors.append(f'{out}: {exc}')
            if errors: raise OSError('; '.join(errors))
    def send(self,k,p=b''):
        return self.session is not None and self.session.send(k,self.cid,p)
    def snapshot(self,force=False):
        states={wire:self.io.get(src) for wire,src in self.p['read_lines'].items()}
        if force or states!=self.last_lines:
            if states:
                LOG.debug('[%s:%s] serial->TCP LINES %s',self.cid,self.p['name'],states)
                self.send(LINES,encode(states))
            self.last_lines=states
    def transition(self):
        s=self.hub.active
        if s is not None and s.closed.is_set(): s=None
        if s is self.session: return
        self.discard_pending('TCP generation changed')
        self.session=s; self.remote_up=False; self.last_lines=None; self.advertised=False
        if self.io:
            self.safe(); self.io.flush_stale()
            if s: self.advertised=self.send(UP); self.snapshot(True)
    def open_port(self):
        backend=self.p['backend']
        self.io=Pty(self.p) if backend=='pty' else Vtty(self.p) if backend=='vtty' else DualUART(self.p,SerialPort) if backend=='dual_uart' else SerialPort(self.p)
        self.safe(); self.io.flush_stale(); self.last_lines=None
        # Probe input signals before advertising availability.
        states={wire:self.io.get(src) for wire,src in self.p['read_lines'].items()}
        LOG.info('[%s:%s] serial UP device=%s app=%s %s %s%s%s handshake=%s',self.cid,self.p['name'],self.p.get('device',self.p.get('link','dynamic')),self.p.get('application_port','-'),self.p['baudrate'],self.p['bytesize'],self.p['parity'],self.p['stopbits'],self.p['handshake']); self.last_error=None
        self.serial_reported_up=True
        LOG.debug('[%s:%s] initial lines=%s read_map=%s write_map=%s',self.cid,self.p['name'],states,self.p['read_lines'],self.p['write_lines'])
        if self.coalesce_idle:
            LOG.debug('[%s:%s] TCP->serial coalesce idle=%gms max=%gms limit=%dB',self.cid,self.p['name'],self.coalesce_idle*1000,self.coalesce_max*1000,CHUNK)
        if self.session:
            self.advertised=self.send(UP)
            if states:
                LOG.debug('[%s:%s] serial->TCP LINES %s',self.cid,self.p['name'],states)
                self.send(LINES,encode(states))
            self.last_lines=states
    def down(self,exc=None):
        self.discard_pending('serial down')
        if self.io:
            try: self.safe()
            except Exception as e: LOG.warning('[%s] cannot set safe state: %s',self.cid,e)
            try: self.io.close()
            except Exception: pass
            self.io=None
            if self.serial_reported_up:
                LOG.info('[%s:%s] serial DOWN',self.cid,self.p['name'])
                self.serial_reported_up=False
            # Reset the entire TCP generation if an opened endpoint fails.
            # Bytes already in flight cannot otherwise be distinguished from
            # bytes meant for a reopened device. Other endpoints stay open.
            if exc is not None and self.session and self.advertised:
                self.session.fail(f'serial channel {self.cid} failed: {exc}')
            elif self.advertised: self.send(DOWN)
            self.advertised=False
        if exc is not None:
            msg=f'{type(exc).__name__}: {exc}'
            if msg!=self.last_error: LOG.warning('[%s:%s] serial unavailable: %s; retrying',self.cid,self.p['name'],msg); self.last_error=msg
            self.count['errors']+=1
        self.retry_at=time.monotonic()+self.cfg['retry_seconds']
    def apply(self,states):
        for wire,out in self.p['write_lines'].items():
            if wire not in states: continue
            val=states[wire]
            if wire in self.p['arm_on_low']:
                if not val: self.armed.add(wire)
                elif wire not in self.armed:
                    LOG.debug('[%s] blocked %s=1 until inactive state observed',self.cid,wire)
                    continue
            if self.applied.get(out)!=val:
                self.io.set(out,val); self.applied[out]=val; self.count['line_changes']+=1
                LOG.debug('[%s] TCP->serial LINES %s -> %s=%d',self.cid,wire,out,val)
    def incoming(self):
        s=self.session
        if not s or s.closed.is_set(): return
        q=s.inbox[self.cid]
        # Bounded batch so reading the serial port cannot starve.
        for _ in range(8):
            if s.closed.is_set(): return
            try: k,p,arrived=q.get_nowait()
            except queue.Empty: return
            if k==UP:
                if not self.remote_up:
                    LOG.info('[%s:%s] remote UP; local=%s',self.cid,self.p['name'],bool(self.io))
                self.remote_up=True
                if self.io: self.snapshot(True)
            elif k==DOWN:
                LOG.warning('[%s:%s] remote DOWN',self.cid,self.p['name'])
                self.remote_up=False
                self.discard_pending('remote DOWN')
                if self.io: self.safe(); self.io.flush_stale()
            elif k==LINES:
                if self.io and self.remote_up: self.apply(p)
            elif k==DATA:
                if self.io and self.remote_up and not s.closed.is_set():
                    self.receive_data(p,arrived)
                else: self.count['dropped_rx']+=len(p)
    def report(self):
        now=time.monotonic()
        if now-self.last_report>=self.cfg['telemetry_seconds']:
            s=self.session; q=s.inbox[self.cid].qsize() if s and not s.closed.is_set() else 0
            LOG.info('[%s:%s] local=%s remote=%s serial->tcp=%dB tcp->serial=%dB drops=%d/%dB lines=%d errors=%d queue=%d',self.cid,self.p['name'],bool(self.io),self.remote_up,self.count['serial_to_tcp'],self.count['tcp_to_serial'],self.count['dropped_tx'],self.count['dropped_rx'],self.count['line_changes'],self.count['errors'],q)
            self.count.clear(); self.last_report=now
    def run(self):
        try:
            while not self.hub.stop.is_set():
                try:
                    self.transition()
                    if not self.io and time.monotonic()>=self.retry_at: self.open_port()
                    self.incoming()
                    self.flush_due()
                    if self.io:
                        if time.monotonic()>=self.poll_at:
                            self.snapshot(); self.poll_at=time.monotonic()+self.p['poll_ms']/1000
                        data=self.io.read()
                        # Event backends emit every delivered change before consuming the next packet.
                        if self.p['backend']=='vtty': self.snapshot()
                        if data:
                            if self.remote_up and self.send(DATA,data):
                                self.count['serial_to_tcp']+=len(data)
                                LOG.debug('[%s:%s] serial->TCP DATA %dB %r',self.cid,self.p['name'],len(data),data)
                            else:
                                self.count['dropped_tx']+=len(data)
                                LOG.debug('[%s:%s] dropped serial DATA %dB (channel unavailable)',self.cid,self.p['name'],len(data))
                    else: self.hub.stop.wait(READ_TIMEOUT)
                except Exception as exc:
                    # A failed write may have partially reached the device; do not retry it.
                    self.down(exc); self.hub.stop.wait(READ_TIMEOUT)
                self.report()
        finally: self.down()

def tls_context(cfg,server):
    t=cfg.get('tls')
    if not t or not t.get('enabled',False): return None
    if server:
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(t['certfile'],t['keyfile'])
    else:
        ctx=ssl.create_default_context(cafile=t.get('cafile'))
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    return ctx

def handle(sock,cfg,hub,ctx,server,hostname=None):
    try:
        sock.settimeout(2)
        sock.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
        sock.setsockopt(socket.SOL_SOCKET,socket.SO_KEEPALIVE,1)
        if ctx:
            sock.settimeout(10)
            sock=ctx.wrap_socket(sock,server_side=server,server_hostname=None if server else hostname)
        sock.settimeout(1)
        authenticate(sock,cfg,server)
        if hub.stop.is_set(): return
        s=Session(sock,cfg); hub.active=s
        LOG.info('TCP authenticated; %d channels; TLS=%s',len(cfg['ports']),bool(ctx))
        s.run(hub.stop)
        LOG.warning('TCP disconnected: %s',s.reason)
    except Exception as exc: LOG.warning('TCP connection rejected/failed: %s',exc)
    finally:
        hub.active=None
        try: sock.close()
        except OSError: pass

def main(server=False,argv=None):
    parser=argparse.ArgumentParser(description='tcp2com listener' if server else 'com2tcp client')
    parser.add_argument('--config',required=True); parser.add_argument('--port',type=int,default=9000)
    if server: parser.add_argument('--bind',default='0.0.0.0')
    else: parser.add_argument('--ip',required=True)
    parser.add_argument('--verbose',action='store_true'); parser.add_argument('--version',action='version',version=VERSION)
    args=parser.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,format='%(asctime)s.%(msecs)03d %(levelname)s %(message)s',datefmt='%Y-%m-%dT%H:%M:%S')
    if not 1<=args.port<=65535: parser.error('--port must be 1..65535')
    try:
        cfg=load_config(args.config,server); ctx=tls_context(cfg,server)
        if any(p['backend'] in ('serial','dual_uart') for p in cfg['ports'].values()): import serial
    except Exception as exc: parser.error(str(exc))
    if not args.verbose: cfg['telemetry_seconds']=60
    if not ctx: LOG.warning('TLS disabled: serial data and control are NOT encrypted; use a trusted VPN or enable TLS')
    hub=Hub()
    def stop(*_):
        hub.stop.set()
        if hub.active: hub.active.fail('shutdown requested')
    signal.signal(signal.SIGINT,stop)
    if hasattr(signal,'SIGTERM'): signal.signal(signal.SIGTERM,stop)
    workers=[Worker(p,cfg,hub) for p in cfg['ports'].values()]
    for w in workers: w.start()
    LOG.info('%s v%s starting', 'tcp2com' if server else 'com2tcp',VERSION)
    try:
        while not hub.stop.is_set():
            if server:
                try:
                    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as listener:
                        if os.name=='nt': listener.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
                        else: listener.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
                        listener.bind((args.bind,args.port)); listener.listen(4); listener.settimeout(1)
                        while not hub.stop.is_set():
                            LOG.info('TCP listening %s:%d',args.bind,args.port)
                            while not hub.stop.is_set():
                                try: sock,addr=listener.accept(); break
                                except socket.timeout: continue
                            else: break
                            LOG.info('TCP incoming %s:%d',*addr)
                            handle(sock,cfg,hub,ctx,True)
                except OSError as exc: LOG.warning('listener failure: %s',exc); hub.stop.wait(cfg['retry_seconds'])
            else:
                try:
                    LOG.info('TCP connecting %s:%d',args.ip,args.port)
                    sock=socket.create_connection((args.ip,args.port),timeout=5)
                    handle(sock,cfg,hub,ctx,False,cfg.get('tls',{}).get('server_hostname',args.ip))
                except OSError as exc: LOG.warning('TCP connect failed: %s',exc)
                hub.stop.wait(cfg['retry_seconds'])
    finally:
        stop()
        for w in workers: w.join(timeout=3)
        LOG.info('stopped')
    return 0
