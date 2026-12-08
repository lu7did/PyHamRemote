"""Deterministic coalescing tests (no physical UART required)."""
import json, queue, tempfile, unittest, sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import bridge as b

class FakePort:
    def __init__(self): self.writes=[]; self.lines=[]; self.purges=0
    def write(self,data): self.writes.append(bytes(data))
    def set(self,line,value): self.lines.append((line,value))
    def flush_stale(self): self.purges+=1
    def close(self): pass

class Coalesce(unittest.TestCase):
    def setUp(self):
        self.clock=100.0
        self.mock=patch('bridge.time.monotonic',side_effect=lambda:self.clock)
        self.mock.start(); self.addCleanup(self.mock.stop)
    def advance(self,ms): self.clock+=ms/1000
    def worker(self,idle=5,maximum=20):
        cfg={'queue_frames':128,'ports':{1:{}},'retry_seconds':2}
        p={'id':1,'name':'CAT','coalesce_ms':idle,'coalesce_max_ms':maximum,
           'write_lines':{'cts':'rts'},'read_lines':{},'safe_outputs':{},'arm_on_low':[]}
        w=b.Worker(p,cfg,b.Hub()); w.session=b.Session(None,cfg); w.hub.active=w.session
        w.remote_up=True; w.io=FakePort()
        return w
    def deliver(self,w,kind,data):
        w.session.inbox[1].put_nowait((kind,data,self.clock)); w.incoming(); w.flush_due()
    def test_fragmented_cat_reply(self):
        w=self.worker(); self.deliver(w,b.DATA,b'F'); self.advance(1)
        self.deliver(w,b.DATA,b'A28020000;'); self.assertEqual(w.io.writes,[])
        self.advance(6)
        with self.assertLogs('comtcp',level='DEBUG') as log: w.flush_due()
        self.assertEqual(w.io.writes,[b'FA28020000;']); self.assertEqual(w.count['tcp_to_serial'],11)
        self.assertIn('COALESCED 11B chunks=2',log.output[0]); self.assertFalse(w.rx_pending)
    def test_worker_stall_does_not_split_already_received_frames(self):
        w=self.worker()
        self.deliver(w,b.DATA,b'K')
        self.advance(1)
        w.session.dispatch(b.DATA,1,b'P08;')
        self.advance(16)
        w.flush_due()  # second fragment is already in the queue
        self.assertEqual(w.io.writes,[])
        w.incoming(); w.flush_due()
        self.assertEqual(w.io.writes,[b'KP08;'])
    def test_genuine_gap_is_not_merged_by_late_worker(self):
        w=self.worker()
        w.session.dispatch(b.DATA,1,b'K')
        self.advance(8)
        w.session.dispatch(b.DATA,1,b'P08;')
        self.advance(16)
        w.incoming(); w.flush_due()
        self.assertEqual(w.io.writes,[b'K',b'P08;'])
    def test_batch_boundary_preserves_pending_data(self):
        w=self.worker()
        for i in range(9): w.session.dispatch(b.DATA,1,bytes([65+i]))
        self.advance(16)
        w.incoming(); w.flush_due()
        self.assertEqual(w.io.writes,[])
        w.incoming(); w.flush_due()
        self.assertEqual(w.io.writes,[b'ABCDEFGHI'])
    def test_idle_reset_and_maximum(self):
        w=self.worker(); self.deliver(w,b.DATA,b'a')
        for i in range(1,6):
            self.advance(4.1); self.deliver(w,b.DATA,bytes([97+i]))
        self.assertEqual(w.io.writes,[b'abcde']); self.assertEqual(bytes(w.rx_pending),b'f')
        self.advance(6); w.flush_due(); self.assertEqual(w.io.writes,[b'abcde',b'f'])
    def test_single_chunk_and_disabled(self):
        w=self.worker(); self.deliver(w,b.DATA,b'\x00\xff;'); self.advance(6); w.flush_due()
        self.assertEqual(w.io.writes,[b'\x00\xff;'])
        w=self.worker(0); self.deliver(w,b.DATA,b'F'); self.deliver(w,b.DATA,b'A;')
        self.assertEqual(w.io.writes,[b'F',b'A;'])
    def test_control_not_buffered(self):
        w=self.worker(); self.deliver(w,b.DATA,b'F'); self.deliver(w,b.LINES,{'cts':True})
        self.assertEqual(w.io.lines,[('rts',True)]); self.assertEqual(w.io.writes,[])
        self.advance(1); self.deliver(w,b.DATA,b'A;'); self.advance(6); w.flush_due()
        self.assertEqual(w.io.writes,[b'FA;'])
    def test_remote_down_discards(self):
        w=self.worker(); self.deliver(w,b.DATA,b'OLD'); self.deliver(w,b.DOWN,b'')
        self.advance(30); w.flush_due(); self.assertEqual(w.io.writes,[])
        self.assertEqual(w.count['dropped_rx'],3); self.assertFalse(w.rx_pending)
        self.deliver(w,b.UP,b''); self.deliver(w,b.DATA,b'NEW'); self.advance(6); w.flush_due()
        self.assertEqual(w.io.writes,[b'NEW'])
    def test_session_change_and_close(self):
        w=self.worker(); self.deliver(w,b.DATA,b'OLD'); w.session.fail('test'); w.flush_due()
        self.assertEqual(w.io.writes,[]); self.assertEqual(w.count['dropped_rx'],3)
        w=self.worker(); self.deliver(w,b.DATA,b'OLD'); w.hub.active=b.Session(None,w.cfg); w.transition()
        self.assertFalse(w.rx_pending); self.assertEqual(w.count['dropped_rx'],3)
        self.deliver(w,b.UP,b''); self.deliver(w,b.DATA,b'NEW'); self.advance(6); w.flush_due()
        self.assertEqual(w.io.writes,[b'NEW'])
    def test_local_down_and_stop(self):
        w=self.worker(); self.deliver(w,b.DATA,b'OLD'); io=w.io; w.down()
        self.assertFalse(w.rx_pending); self.assertEqual(io.writes,[])
        w=self.worker(); self.deliver(w,b.DATA,b'OLD'); w.hub.stop.set(); w.flush_due()
        self.assertEqual(w.io.writes,[]); self.assertEqual(w.count['dropped_rx'],3)
    def test_bounded_size(self):
        w=self.worker(); data=bytes(range(256))*16
        self.deliver(w,b.DATA,data[:3000]); self.deliver(w,b.DATA,data[3000:])
        self.advance(6); w.flush_due()
        self.assertEqual(b''.join(w.io.writes),data); self.assertLessEqual(max(map(len,w.io.writes)),b.CHUNK)
        w=self.worker(); self.deliver(w,b.DATA,data); self.assertEqual(w.io.writes,[data])
    def test_config(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'cfg.json'
            def load(**kw):
                path.write_text(json.dumps({'keyword':'testing-long-password','ports':[{'id':1,'device':'COM7','require_all_lines':False,**kw}]}))
                return b.load_config(path,False)['ports'][1]
            self.assertEqual(load()['coalesce_ms'],0)
            self.assertEqual(load(coalesce_ms=5)['coalesce_max_ms'],20)
            for kw in ({'coalesce_ms':-1},{'coalesce_ms':True},{'coalesce_ms':21},{'coalesce_max_ms':0},{'coalesce_ms':'5'}):
                with self.assertRaises(ValueError): load(**kw)

if __name__=='__main__': unittest.main()
