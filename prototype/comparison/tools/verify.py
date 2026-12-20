"""Runs the Python references against the stored scenarios, with the fake that the harness uses."""
import importlib.util, json, sys
S = str(__import__('pathlib').Path(__file__).resolve().parents[1]) + '/'
sys.path.insert(0, S + 'tools'); sys.path.insert(0, S + 'spec/reference')
from run_aye import Fake
from interp import Err


class Adapter:
    def __init__(self): self.f = Fake()
    def charge(self, a, c):
        r = self.f.charge([a, c], None)
        return r.value.name.split('.')[1].lower() if isinstance(r, Err) else r
    def refund(self, a, c): return 'unavailable' if isinstance(self.f.refund([a, c], None), Err) else 'ok'


def holds(m, s):
    a = Adapter(); svc = m.Service(a)
    for st in s['steps']:
        b = len(a.f.log)
        if svc.execute(st['in']) != st['out'] or a.f.log[b:] != st['calls']: return False
    return True


load = lambda k: json.load(open(S + f'spec/scenarios/stage{k}.json'))
for k in range(7):
    sp = importlib.util.spec_from_file_location(f'stage{k}', S + f'spec/reference/stage{k}.py')
    m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
    d = load(k); old = load(k - 1) if k else []
    print(f'stage {k}: {sum(holds(m, s) for s in d)}/{len(d)} scenarios hold; {sum(not holds(m, s) for s in old)} of the stage before no longer do')
