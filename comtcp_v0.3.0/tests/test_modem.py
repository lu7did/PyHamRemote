import itertools,json, tempfile, unittest,sys,struct,os
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import bridge as b
from modem_backends import Vtty,DualUART

class Modem(unittest.TestCase):
    def load(self,p,server=False):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'x.json'; path.write_text(json.dumps({'keyword':'test-long-secret','ports':[dict(id=1,**p)]})); return b.load_config(path,server)['ports'][1]
    def test_strict(self):
        for p in ({'backend':'pty'},{'device':'x'},{'backend':'dual_uart','device':'x','aux_device':'y','handshake':'rtscts'}):
            with self.assertRaises(ValueError): self.load(p)
        p=self.load({'backend':'dual_uart','device':'x','aux_device':'y'})
        self.assertEqual(p['write_lines'],{'cts':'rts','dsr':'dtr','cd':'out1','ri':'out2'})
    def test_dual_uart_all_patterns(self):
        class Fake:
            def __init__(self,p): self.state={}; self.p=p
            def set(self,n,v): self.state[n]=v
            def close(self): pass
        p=self.load({'backend':'dual_uart','device':'A','aux_device':'B'})
        io=DualUART(p,Fake); w=b.Worker(p,{},b.Hub()); w.io=io; w.safe()
        for vals in itertools.product((False,True),repeat=4):
            w.apply(dict(zip(('cts','dsr','cd','ri'),vals)))
            self.assertEqual(tuple(io.primary.state[x] for x in ('rts','dtr'))+tuple(io.aux.state[x] for x in ('rts','dtr')),vals)
        w.safe(); self.assertEqual(io.primary.state,{'rts':False,'dtr':False}); self.assertEqual(io.aux.state,{'rts':False,'dtr':False})
    @unittest.skipUnless(sys.platform.startswith('linux'),'Linux backend')
    def test_vtty_packet_and_mask(self):
        io=Vtty.__new__(Vtty); io.fd=1; io.bits={'rts':4,'dtr':2,'cts':32,'dsr':256,'cd':64,'ri':128}; io.inputs=io.outputs=0
        from unittest.mock import Mock
        io.fcntl=Mock(); io.termios=Mock(); io.termios.TIOCMSET=0x5418
        for values in itertools.product((False,True),repeat=4):
            for k,v in zip(('cts','dsr','cd','ri'),values): io.set(k,v)
            self.assertEqual(struct.unpack('=I',io.fcntl.ioctl.call_args.args[2])[0],sum(io.bits[k] for k,v in zip(('cts','dsr','cd','ri'),values) if v))
        with patch('modem_backends.select.select',return_value=([1],[],[])):
            with patch('modem_backends.os.read',return_value=b'\x02'+struct.pack('=I',6)):
                self.assertEqual(io._packet(0),b''); self.assertTrue(io.get('rts')); self.assertTrue(io.get('dtr'))
            with patch('modem_backends.os.read',return_value=b'\x02'+struct.pack('=I',2)):
                io._packet(0); self.assertFalse(io.get('rts')); self.assertTrue(io.get('dtr'))
            with patch('modem_backends.os.read',return_value=b'\x00\x00\xff'):
                self.assertEqual(io._packet(0),b'\x00\xff')
    def test_server_mapping(self):
        p=self.load({'device':'remote'},True)
        self.assertEqual(p['read_lines'],{x:x for x in ('cts','dsr','cd','ri')}); self.assertEqual(p['write_lines'],{x:x for x in ('rts','dtr')})
