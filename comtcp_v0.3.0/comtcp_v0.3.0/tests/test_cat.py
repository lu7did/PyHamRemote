import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from cat_test import exchange

class FakePort:
    def __init__(self,reply): self.reply=bytearray(reply); self.written=[]
    def write(self,data): self.written.append(data); return len(data)
    def read(self,n):
        data=bytes(self.reply[:n]); del self.reply[:n]; return data

class CatTest(unittest.TestCase):
    def test_fa(self):
        p=FakePort(b'FA;FB07000000;FA14250000;'); messages=[]
        self.assertIsNotNone(exchange(p,b'FA;',.1,messages.append))
        self.assertEqual(p.written,[b'FA;']); self.assertTrue(any('14250000 Hz' in s for s in messages))
    def test_if(self):
        p=FakePort(b'IF00114250000+000000200000;')
        self.assertIsNotNone(exchange(p,b'IF;',.1,lambda _:None))
    def test_timeout_partial(self):
        p=FakePort(b'FA1425'); messages=[]
        self.assertIsNone(exchange(p,b'FA;',.01,messages.append))
        self.assertIn('FA1425',messages[-1])
    def test_error(self):
        self.assertIsNone(exchange(FakePort(b'?;'),b'IF;',.1,lambda _:None))
    def test_malformed(self):
        self.assertIsNone(exchange(FakePort(b'FAABC;'),b'FA;',.1,lambda _:None))
