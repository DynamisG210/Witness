"""Test scores of one task's delivered programs, run after every method's search on that task has ended.
usage: at_blind.py TASK REP CORE NAME=PROGRAM [NAME=PROGRAM ...]
PROGRAM is a delivered program: plain Python, or a board's carried source (CPP = '...').
100 official test instances (seeds 142..241) x 10 runs, minimum, in two rounds of 5 with all programs and the reference in one
session on one core (order rotated per round), validity by is_solution in both rounds. Task speedup = mean over instances of
reference time / program time; 1.0 if any instance is not accepted or the mean is below 1 (AlgoTune's rule).
Writes WITNESS_ALGOTUNE/BLIND_<task>_<rep>.json once."""
import hashlib, json, os, sys, time
from pathlib import Path
import at_lib
from at_evaluator import unwrap
H = at_lib.B; task, rep, core = sys.argv[1], sys.argv[2], int(sys.argv[3])
OUT = H / f'BLIND_{task}_{rep}.json'; assert not OUT.exists()
n = next(p['n'] for p in json.loads((H / 'SELECTION.json').read_text())['probe'] if p['task'] == task); seeds = list(range(142, 242))
prog = {}
for item in sys.argv[4:]:
    name, path = item.split('=', 1); text = Path(path).read_text()
    prog[name] = unwrap(text) if text.startswith('CPP = ') else text
prog['root'] = (H / 'roots' / f'{task}.py').read_text()
same = {}
for m, p in prog.items(): same.setdefault(hashlib.sha256(p.encode()).hexdigest(), []).append(m)  # one program delivered twice is timed once
names = ['reference'] + [v[0] for v in same.values()]; res = {k: [] for k in names}
c, fd = at_lib.take([core])
for rnd in range(2):
    k = rnd * 2 % len(names)
    for name in names[k:] + names[:k]:
        r = at_lib.run(core, task, n, seeds, 5, program=None if name == 'reference' else prog[name], wall=7200)
        res[name].append(r); print(time.strftime('%T'), rnd, name, r['status'], r['error'], sum(x['judge'] == 'ACCEPTED' for x in r['cases']), r['seconds'], flush=True)
os.close(fd)
ok = lambda r: r['status'] == 'ok' and len(r['cases']) == len(seeds)
assert all(ok(r) for r in res['reference'])
ref = [min(r['cases'][i]['ms'] for r in res['reference']) for i in range(len(seeds))]
out = dict(task=task, rep=rep, n=n, made=time.strftime('%FT%TZ', time.gmtime()), core=core, ref_ms=ref, methods={})
for group in same.values():
    rs = res[group[0]]; row = dict(sha256=hashlib.sha256(prog[group[0]].encode()).hexdigest())
    if all(ok(r) for r in rs):
        ms = [min([x for x in (r['cases'][i]['ms'] for r in rs) if x is not None], default=None) for i in range(len(seeds))]
        bad = [i for i in range(len(seeds)) if any(r['cases'][i]['judge'] != 'ACCEPTED' for r in rs) or ms[i] > 10 * ref[i]]
        sp = [a / x for a, x in zip(ref, ms) if x]; mean = sum(sp) / len(sp)
        row.update(ms=ms, not_accepted=[(i, [r['cases'][i]['message'][:200] for r in rs]) for i in bad], mean_speedup_of_accepted=mean, score=1.0 if bad else max(1.0, mean), below_one=mean < 1)
    else: row.update(error=[r['error'] for r in rs], score=1.0)
    for m in group: out['methods'][m] = dict(row, same_program_as=[x for x in group if x != m])
OUT.write_text(json.dumps(out, indent=1)); print({m: round(v['score'], 3) for m, v in out['methods'].items()})
