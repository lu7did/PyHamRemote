import pathlib
import sys
import unittest
import queue
import json

sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from priority_scheduler import ChannelScheduler, validate_priority

DATA,LINES,UP,DOWN=5,6,7,8

class Clock:
    def __init__(self): self.t=0.
    def __call__(self): return self.t
    def ms(self,n): self.t=n/1000

class SchedulerTests(unittest.TestCase):
    def setup_scheduler(self,mode='exclusive',capacity=8):
        self.clock=Clock()
        self.s=ChannelScheduler({'ports':{1:{'priority':10},2:{'priority':100,'priority_mode':mode,'priority_hold_ms':65,'priority_max_ms':300}},'queue_frames':capacity},DATA,LINES,UP,DOWN,self.clock)
        return self.s
    def put(self,c,k,p,states=None): self.s.put(c,k,p,states)
    def get(self): return self.s.get_nowait()
    def empty(self):
        with self.assertRaises(queue.Empty): self.get()
    def test_fifo_legacy(self):
        self.setup_scheduler('normal'); self.put(1,DATA,b'a'); self.put(2,LINES,b'on',{'rts':True}); self.put(1,DATA,b'b'); self.put(2,DOWN,b'down');
        self.assertEqual([self.get() for _ in range(4)],[b'a',b'on',b'b',b'down'])
    def test_priority_no_hold(self):
        self.setup_scheduler('priority'); self.put(1,DATA,b'a'); self.put(2,UP,b'up'); self.put(2,LINES,b'on',{'rts':True}); self.put(2,LINES,b'off',{'rts':False});
        self.assertEqual([self.get() for _ in range(4)],[b'up',b'on',b'off',b'a'])
    def test_hold_across_character(self):
        self.setup_scheduler(); self.put(1,DATA,b'cat'); self.put(2,LINES,b'on',{'rts':True}); self.assertEqual(self.get(),b'on'); self.empty()
        self.clock.ms(40); self.put(2,LINES,b'off',{'rts':False}); self.assertEqual(self.get(),b'off'); self.empty()
        self.clock.ms(80); self.put(2,LINES,b'on2',{'rts':True}); self.assertEqual(self.get(),b'on2'); self.empty()
        self.clock.ms(200); self.put(2,LINES,b'off2',{'rts':False}); self.assertEqual(self.get(),b'off2'); self.empty()
        self.clock.ms(264); self.empty(); self.clock.ms(266); self.assertEqual(self.get(),b'cat')
    def test_remote_activity_and_release(self):
        self.setup_scheduler(); self.s.observe_rx(2,LINES,{'dtr':True}); self.put(1,DATA,b'cat'); self.empty()
        self.clock.ms(50); self.s.observe_rx(2,LINES,{'dtr':False}); self.clock.ms(114); self.empty(); self.clock.ms(116); self.assertEqual(self.get(),b'cat')
    def test_initial_low_and_unselected_status(self):
        self.setup_scheduler(); self.s.observe_rx(2,LINES,{'rts':False,'cts':True}); self.put(1,DATA,b'cat'); self.assertEqual(self.get(),b'cat')
    def test_relief_is_one_frame_and_edges_first(self):
        self.setup_scheduler(); self.put(1,DATA,b'a'); self.put(1,DATA,b'b'); self.put(2,LINES,b'on',{'rts':True}); self.assertEqual(self.get(),b'on'); self.empty()
        self.clock.ms(301); self.put(2,LINES,b'edge',{'dtr':True}); self.assertEqual(self.get(),b'edge'); self.assertEqual(self.get(),b'a'); self.empty()
        self.clock.ms(602); self.assertEqual(self.get(),b'b')
    def test_control_not_held_or_reordered(self):
        self.setup_scheduler(); self.put(2,LINES,b'on',{'rts':True}); self.assertEqual(self.get(),b'on'); self.put(1,DATA,b'a'); self.put(1,LINES,b'off',{'dtr':False}); self.put(1,DATA,b'b'); self.put(1,DOWN,b'down')
        self.assertEqual([self.get() for _ in range(4)],[b'a',b'off',b'b',b'down'])
    def test_independent_capacity(self):
        self.setup_scheduler(capacity=2); self.put(1,DATA,b'a'); self.put(1,DATA,b'b');
        with self.assertRaises(queue.Full): self.put(1,DATA,b'c')
        self.put(2,LINES,b'on',{'rts':True}); self.put(2,LINES,b'off',{'rts':False}); self.assertEqual([self.get(),self.get()],[b'on',b'off'])
    def test_equal_priority_fifo(self):
        self.setup_scheduler('priority'); self.s.ports[1]['priority']=100; self.put(1,DATA,b'a'); self.put(2,LINES,b'on',{'rts':True}); self.put(1,DATA,b'b'); self.assertEqual([self.get() for _ in range(3)],[b'a',b'on',b'b'])
    def test_down_releases(self):
        self.setup_scheduler(); self.s.observe_rx(2,LINES,{'rts':True}); self.put(1,DATA,b'cat'); self.empty(); self.s.observe_rx(2,DOWN,b''); self.assertEqual(self.get(),b'cat')
    def test_metrics_and_reset(self):
        self.setup_scheduler(); self.put(2,LINES,b'on',{'rts':True}); self.clock.ms(2); self.assertEqual(self.get(),b'on'); self.assertIn('edgesTX=1',self.s.report(2)); self.assertIn('edgesTX=0',self.s.report(2))
    def test_validate(self):
        p={}; validate_priority(p); self.assertEqual(p['priority'],50)
        for x in [{'priority':True},{'priority_mode':'invalid'},{'priority_hold_ms':float('nan')},{'priority_max_ms':0},{'priority_lines':['x']},{'priority_lines':['rts','rts']}]:
            with self.assertRaises(ValueError): validate_priority(x)
    def test_configs(self):
        root=pathlib.Path(__file__).resolve().parents[1]
        def no_duplicates(pairs):
            result={}
            for k,v in pairs:
                if k in result: raise ValueError(k)
                result[k]=v
            return result
        client,server=[json.loads((root/f).read_text(),object_pairs_hook=no_duplicates) for f in ('com2tcp.json','tcp2com.json')]
        for cfg in (client,server):
            self.assertEqual(len(cfg['ports']),2)
            for p in cfg['ports']: validate_priority(p)
            self.assertEqual(cfg['ports'][1]['priority_mode'],'exclusive'); self.assertEqual(cfg['ports'][1]['poll_ms'],1)
        for c,s in zip(client['ports'],server['ports']):
            self.assertEqual(set(c['read_lines']),set(s['write_lines'])); self.assertEqual(set(c['write_lines']),set(s['read_lines']))

if __name__=='__main__': unittest.main()
