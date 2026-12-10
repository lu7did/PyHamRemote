"""Bounded channel FIFO scheduler for COMTCP. No wire protocol changes."""
from collections import deque
from dataclasses import dataclass
import queue
import threading
import time
import logging
import os
import math


def validate_priority(p):
    p.setdefault('priority', 50)
    p.setdefault('priority_mode', 'normal')
    p.setdefault('priority_hold_ms', 65)
    p.setdefault('priority_max_ms', 300)
    p.setdefault('priority_lines', ['rts', 'dtr'])
    if type(p['priority']) is not int or not 0 <= p['priority'] <= 100:
        raise ValueError('priority must be integer 0..100')
    if p['priority_mode'] not in ('normal', 'priority', 'exclusive'):
        raise ValueError('priority_mode must be normal, priority or exclusive')
    for k, lo, hi in [('priority_hold_ms', 0, 5000), ('priority_max_ms', 1, 10000)]:
        v=p[k]
        if type(v) not in (int, float) or not math.isfinite(v) or not lo <= v <= hi:
            raise ValueError(f'{k} must be {lo}..{hi} ms')
    if not isinstance(p['priority_lines'], list) or not p['priority_lines'] or any(type(x) is not str or x not in ('rts','dtr','cts','dsr','cd','ri') for x in p['priority_lines']) or len(set(p['priority_lines'])) != len(p['priority_lines']):
        raise ValueError('priority_lines must be a nonempty list of distinct wire signals')


def elevate_worker(p):
    """Best effort only; never use Windows realtime process class."""
    if os.name != 'nt' or p.get('priority_mode','normal') == 'normal':
        return
    import ctypes
    from ctypes import wintypes
    try:
        k=ctypes.WinDLL('kernel32', use_last_error=True)
        k.GetCurrentThread.restype=wintypes.HANDLE
        k.SetThreadPriority.argtypes=[wintypes.HANDLE, ctypes.c_int]
        k.SetThreadPriority.restype=wintypes.BOOL
        if not k.SetThreadPriority(k.GetCurrentThread(), 2): # THREAD_PRIORITY_HIGHEST
            raise ctypes.WinError(ctypes.get_last_error())
    except Exception as exc:
        logging.getLogger('comtcp').warning('[%s] thread priority unavailable: %s',p.get('name'),exc)


@dataclass
class Item:
    seq: int
    kind: int
    payload: bytes
    at: float
    deferred: bool=False


class ChannelScheduler:
    def __init__(self, cfg, data, lines, up, down, clock=None):
        self.ports=cfg['ports']; self.capacity=cfg['queue_frames']
        self.data=data; self.lines=lines; self.up=up; self.down=down
        self.clock=clock or time.monotonic
        self.enabled=any(p.get('priority_mode','normal') != 'normal' for p in self.ports.values())
        self.queues={c:deque() for c in self.ports}
        self.control={c:0 for c in self.ports}
        self.states={}; self.until={}; self.blocked={}; self.seq=0
        self.lock=threading.Lock()
        self.stats={c:self._fresh() for c in self.ports}

    @staticmethod
    def _fresh():
        return dict(edges_tx=0,edges_rx=0,dispatch_count=0,dispatch_sum=0.,dispatch_max=0.,queue_max=0,deferred=0,hold_max=0.,relief=0)

    def _priority(self,c):
        return self.ports[c].get('priority',50) if self.enabled else 0

    def _observe(self,c,direction,kind,states,now):
        p=self.ports[c]
        if p.get('priority_mode','normal') == 'normal': return
        key=(c,direction)
        if kind==self.down:
            self.states.pop(key,None); self.until.pop(key,None); return
        if kind!=self.lines or not isinstance(states,dict): return
        prev=self.states.setdefault(key,{})
        edges=0
        for line in p.get('priority_lines',['rts','dtr']):
            if line not in states: continue
            val=states[line]
            if val != prev.get(line,False): edges+=1
            prev[line]=val
        if edges:
            self.stats[c]['edges_'+direction]+=edges
            if p.get('priority_mode')=='exclusive':
                self.until[key]=now+p.get('priority_hold_ms',65)/1000

    def observe_rx(self,c,kind,states):
        with self.lock: self._observe(c,'rx',kind,states,self.clock())

    def put(self,c,kind,payload,states=None):
        with self.lock:
            q=self.queues[c]
            # Per-channel reserve when prioritizing; old shared capacity in FIFO mode.
            if (len(q)>=self.capacity if self.enabled else sum(map(len,self.queues.values()))>=self.capacity*len(self.queues)):
                raise queue.Full
            now=self.clock(); self.seq+=1
            self._observe(c,'tx',kind,states,now)
            q.append(Item(self.seq,kind,payload,now))
            if kind!=self.data: self.control[c]+=1
            self.stats[c]['queue_max']=max(self.stats[c]['queue_max'],len(q))

    def _gate(self,c,now):
        """Highest exclusive channel above c, active or in its tail window."""
        active=[]
        for key,values in self.states.items():
            other,_=key
            if self.ports[other].get('priority_mode')!='exclusive': continue
            if self._priority(other)<=self._priority(c): continue
            if any(values.values()) or now < self.until.get(key,0): active.append(other)
        return active

    def get_nowait(self):
        with self.lock:
            now=self.clock(); candidates=[]; relief=set()
            for c,q in self.queues.items():
                if not q:
                    self.blocked.pop(c,None); continue
                item=q[0]
                gates=self._gate(c,now) if self.enabled else []
                # A control frame may not jump over earlier same-channel DATA.
                # Allow that FIFO prefix to drain instead of delaying control.
                if gates and item.kind==self.data and not self.control[c]:
                    start=self.blocked.setdefault(c,now)
                    if not item.deferred:
                        item.deferred=True; self.stats[c]['deferred']+=1
                    max_ms=min(self.ports[x].get('priority_max_ms',300) for x in gates)
                    if now-start < max_ms/1000: continue
                    relief.add(c)
                else:
                    self.blocked.pop(c,None)
                # Safety/control still preserves per-channel FIFO. Priority CW
                # beats a relief slot; DOWN heads are urgent across channels.
                urgent=int(self.enabled and item.kind==self.down)
                candidates.append((-urgent,-self._priority(c),item.seq,c))
            if not candidates: raise queue.Empty
            _,_,_,c=min(candidates)
            item=self.queues[c].popleft()
            if item.kind!=self.data: self.control[c]-=1
            if c in relief:
                self.blocked[c]=now; self.stats[c]['relief']+=1
            st=self.stats[c]; age=(now-item.at)*1000
            if item.deferred: st['hold_max']=max(st['hold_max'],age)
            # For priority channels measure only selected line-frame dispatch;
            # for normal channels measure all frames.
            if self.ports[c].get('priority_mode','normal')=='normal' or item.kind==self.lines:
                st['dispatch_count']+=1; st['dispatch_sum']+=age; st['dispatch_max']=max(st['dispatch_max'],age)
            return item.payload

    def report(self,c):
        with self.lock:
            st=self.stats[c]; self.stats[c]=self._fresh()
            self.stats[c]['queue_max']=len(self.queues[c])
            n=st['dispatch_count']; avg=st['dispatch_sum']/n if n else 0.
            return (f"edgesTX={st['edges_tx']} edgesRX={st['edges_rx']} "
                    f"dispatchN={n} dispatchAvg={avg:.2f}ms dispatchMax={st['dispatch_max']:.2f}ms "
                    f"deferred={st['deferred']} holdMax={st['hold_max']:.2f}ms "
                    f"queueMax={st['queue_max']} relief={st['relief']}")
