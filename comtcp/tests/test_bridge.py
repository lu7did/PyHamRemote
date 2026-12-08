import json, os, select, socket, subprocess, sys, tempfile, threading, time, unittest, shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import bridge as b
ROOT=Path(__file__).resolve().parents[1]

class Protocol(unittest.TestCase):
    def auth(self, left, right):
        a,z=socket.socketpair(); a.settimeout(.1); z.settimeout(.1); results=[]
        def run(sock,key,server):
            try: b.authenticate(sock,{'keyword':key,'ports':{1:{},2:{}}},server); results.append(True)
            except Exception: results.append(False)
            finally: sock.close()
        t=threading.Thread(target=run,args=(a,left,True)); t.start(); run(z,right,False); t.join(5)
        return sorted(results)
    def test_auth(self):
        self.assertEqual(self.auth('test-key','test-key'),[True,True])
        self.assertEqual(self.auth('test-key','wrong-key'),[False,False])
    def test_fragmentation(self):
        a,z=socket.socketpair(); a.settimeout(.1)
        raw=b.frame(b.DATA,42,bytes(range(256)))
        def send():
            for i in range(0,len(raw),3): z.sendall(raw[i:i+3])
        t=threading.Thread(target=send); t.start()
        self.assertEqual(b.recv_frame(a),(b.DATA,42,bytes(range(256))))
        t.join(); a.close(); z.close()
    def test_line_mapping_and_rearm(self):
        class Fake:
            def __init__(self): self.state={}
            def set(self,l,v): self.state[l]=v
        p={'id':1,'write_lines':{'rts':'rts','dtr':'dtr'},'safe_outputs':{},'arm_on_low':['rts']}
        w=b.Worker(p,{},b.Hub()); w.io=Fake(); w.safe()
        w.apply({'rts':True,'dtr':True}); self.assertEqual(w.io.state,{'rts':False,'dtr':True})
        w.apply({'rts':False}); w.apply({'rts':True}); self.assertTrue(w.io.state['rts'])
        w.safe(); w.apply({'rts':True}); self.assertFalse(w.io.state['rts'])
    def test_queue_overflow(self):
        a,z=socket.socketpair(); s=b.Session(a,{'queue_frames':1,'ports':{1:{}}})
        self.assertTrue(s.send(b.UP,1)); self.assertFalse(s.send(b.UP,1)); self.assertTrue(s.closed.is_set())
        a.close(); z.close()

@unittest.skipIf(os.name=='nt','POSIX PTY integration')
class Integration(unittest.TestCase):
    def test_two_channels_reconnect(self):
        self.exercise(False)
    def test_coalesced_two_channels_reconnect(self):
        self.exercise(False,coalesce=True)
    @unittest.skipUnless(shutil.which('openssl'),'openssl needed to generate test cert')
    def test_tls_two_channels_reconnect(self):
        self.exercise(True)
    def exercise(self,tls,coalesce=False):
        with tempfile.TemporaryDirectory() as td:
            td=Path(td); ps=[]; fds=[]; logs=[]
            with socket.socket() as tmp: tmp.bind(('127.0.0.1',0)); port=tmp.getsockname()[1]
            if tls:
                subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-addext','subjectAltName=DNS:localhost,IP:127.0.0.1','-keyout',str(td/'key.pem'),'-out',str(td/'cert.pem')],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            for side in ('com2tcp','tcp2com'):
                cfg={'keyword':'integration-key-1234','retry_seconds':.2,'telemetry_seconds':1,'ports':[{'id':i,'name':f'ch{i}','backend':'pty','require_all_lines':False,'link':str(td/f'{side}-{i}')} for i in (1,2)]}
                if coalesce:
                    for ch in cfg['ports']:
                        ch.update(coalesce_ms=5,coalesce_max_ms=20)
                if tls:
                    cfg['tls']={'enabled':True,**({'cafile':str(td/'cert.pem')} if side=='com2tcp' else {'certfile':str(td/'cert.pem'),'keyfile':str(td/'key.pem')})}
                (td/f'{side}.json').write_text(json.dumps(cfg))
            def start(side):
                logfile=td/f'{side}-{len(ps)}.log'; logs.append(logfile)
                with logfile.open('wb') as log:
                    args=[sys.executable,str(ROOT/f'{side}.py'),'--config',str(td/f'{side}.json'),'--port',str(port)]
                    args+=['--ip','127.0.0.1'] if side=='com2tcp' else ['--bind','127.0.0.1']
                    p=subprocess.Popen(args,stdout=log,stderr=log); ps.append(p); return p
            def wait_for(predicate,timeout=10):
                end=time.monotonic()+timeout
                while time.monotonic()<end:
                    if predicate(): return
                    time.sleep(.05)
                self.fail('timeout; logs:\n'+'\n'.join(x.read_text() for x in logs))
            def open_side(side):
                result=[]
                for i in (1,2):
                    path=td/f'{side}-{i}'; wait_for(path.exists)
                    fd=os.open(path,os.O_RDWR|os.O_NOCTTY|os.O_NONBLOCK); fds.append(fd); result.append(fd)
                return result
            def read(fd,n):
                buf=b''; end=time.monotonic()+5
                while len(buf)<n and time.monotonic()<end:
                    if select.select([fd],[],[],.1)[0]: buf+=os.read(fd,n-len(buf))
                return buf
            def ready(log): return 'remote=True' in log.read_text()
            try:
                srv=start('tcp2com'); cli=start('com2tcp')
                x=open_side('com2tcp'); y=open_side('tcp2com')
                wait_for(lambda: all(ready(l) for l in logs))
                p=bytes(range(256))*16; q=b'\0ROTATOR\xff\r\n'
                os.write(x[0],p); os.write(x[1],q); os.write(y[0],q); os.write(y[1],p)
                self.assertEqual(read(y[0],len(p)),p); self.assertEqual(read(y[1],len(q)),q)
                self.assertEqual(read(x[0],len(q)),q); self.assertEqual(read(x[1],len(p)),p)
                srv.terminate(); srv.wait(5)
                wait_for(lambda: 'TCP disconnected' in logs[1].read_text())
                os.write(x[0],b'OLD'); time.sleep(.3)
                srv=start('tcp2com'); y2=open_side('tcp2com')
                wait_for(lambda: ready(logs[-1])); time.sleep(.2)
                os.write(x[0],b'NEW'); self.assertEqual(read(y2[0],3),b'NEW')
                self.assertFalse(select.select([y2[0]],[],[],.15)[0])
            finally:
                for fd in fds: os.close(fd)
                for p in ps:
                    if p.poll() is None: p.terminate()
                for p in ps:
                    try: p.wait(5)
                    except subprocess.TimeoutExpired: p.kill(); p.wait()

if __name__=='__main__': unittest.main()
