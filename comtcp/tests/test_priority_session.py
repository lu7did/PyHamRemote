"""Run on an installed patch with actual bridge.py; no serial devices required."""
import pathlib
import sys
import unittest
import queue
import socket
import threading
import time
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import bridge as b

class SessionPriority(unittest.TestCase):
    def test_bidirectional_exclusive(self):
        cfg={'ports':{1:{'priority':10},2:{'priority':100,'priority_mode':'exclusive','priority_hold_ms':65,'priority_max_ms':500}},'queue_frames':16}
        a,z=socket.socketpair(); left,right=b.Session(a,cfg),b.Session(z,cfg)
        stop=threading.Event()
        threads=[threading.Thread(target=s.run,args=(stop,)) for s in (left,right)]
        try:
            # Queue CAT first; CW must overtake it before any network write.
            self.assertTrue(left.send(b.DATA,1,b'FA;'))
            self.assertTrue(left.send(b.LINES,2,b.encode({'rts':True})))
            for t in threads: t.start()
            self.assertEqual(right.inbox[2].get(timeout=1)[:2],(b.LINES,{'rts':True}))
            self.assertTrue(right.send(b.DATA,1,b'FA123;'))
            with self.assertRaises(queue.Empty): right.inbox[1].get(timeout=.015)
            with self.assertRaises(queue.Empty): left.inbox[1].get(timeout=.015)
            self.assertTrue(left.send(b.LINES,2,b.encode({'rts':False})))
            self.assertEqual(right.inbox[2].get(timeout=1)[:2],(b.LINES,{'rts':False}))
            with self.assertRaises(queue.Empty): right.inbox[1].get(timeout=.015)
            self.assertEqual(right.inbox[1].get(timeout=1)[:2],(b.DATA,b'FA;'))
            self.assertEqual(left.inbox[1].get(timeout=1)[:2],(b.DATA,b'FA123;'))
        finally:
            stop.set(); left.fail('test stop'); right.fail('test stop')
            for t in threads:
                if t.ident is not None: t.join(2)
            a.close(); z.close()
        self.assertFalse(any(t.is_alive() for t in threads))

if __name__=='__main__': unittest.main()
