"""AgentDiscover evaluator bundle for an equation board: ad_eval.py RUN_DIR SOLUTION_PY.

One submission = one fit of the board's frozen SR evaluation (the server port of sr_evaluator.py, the same
DEV rows, fitness and sandbox as the open_labnl arm), on the run's own core and lease directory. Hard cap:
RUN_DIR/run.json eval_cap (12) evaluations per run, counted under a lock, independent of AgentDiscover's
own per-session limit; a submission past the cap is refused without being run. Every evaluation is
appended to RUN_DIR/evals/LEDGER.jsonl. Prints one JSON line: score = 10 - log10(DEV NMSE) (higher is
better, as AgentDiscover expects; a failed fit scores 0, below any fitted equation with NMSE < 1e10)."""
import fcntl
import json
import math
from pathlib import Path
import sys
import time

run, solution = Path(sys.argv[1]), Path(sys.argv[2])
conf = json.loads((run / 'run.json').read_text())
board = Path(conf['board_dir'])
sys.path.insert(0, str(board.parent.parent / 'study'))
from sr_evaluator import Adapter  # noqa: E402  (the evaluator pinned in the board's FREEZE.json)


def cpu_slot(conf):
    """Wait for a free evaluation CPU of the pool (conf['eval_cpus']) and hold it: evaluations of concurrent
    runs never share a core, and the evaluator's own non-blocking core lease never collides."""
    import fcntl, os, time
    while True:
        for c in conf['eval_cpus']:
            fd = os.open(os.path.join(conf['slots'], 'adeval-cpu-%d.lock' % c), os.O_RDWR | os.O_CREAT, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return c, fd
            except BlockingIOError:
                os.close(fd)
        time.sleep(0.5)

evals = run / 'evals'
evals.mkdir(exist_ok=True)
source = solution.read_text()
with open(evals / 'COUNT.lock', 'a+') as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    ledger = evals / 'LEDGER.jsonl'
    n = len(ledger.read_text().splitlines()) if ledger.exists() else 0
    if n >= conf['eval_cap']:
        print(json.dumps(dict(score=0.0, stage='budget_exhausted',
                              error=f"this run's evaluation budget ({conf['eval_cap']} submissions) is spent; "
                                    'further candidates are not evaluated')))
        sys.exit(0)
    cfg = json.loads((board / 'mech_branch.json').read_text())['adapter_config']
    cpu, cpu_fd = cpu_slot(conf)
    cfg['cpus'] = [cpu]
    cfg['resource_slots'] = conf['slots']
    t0 = time.time()
    r = Adapter(cfg, evals / f'{n:04d}').evaluate(source)
    rec = dict(n=n, t=round(t0, 3), source_sha256=r['source_sha256'], fitness=r['fitness'], error=r['error'],
               evidence=r['evidence_kind'], cpu=r['receipt']['cpu_seconds'], wall=round(time.time() - t0, 2))
    with ledger.open('a') as f:
        f.write(json.dumps(rec) + '\n')
    if n + 1 >= conf['eval_cap']:  # budget spent: no further session is launched (run.sh honours STOP)
        Path(conf['runs_dir'], 'STOP').touch()
(evals / f'{n:04d}' / 'solution.py').write_text(source)
if r['error'] is None:
    seg = [round(row['cost'], 6 if row['cost'] > 1e-3 else 12) for row in r['raw_rows']]
    out = dict(score=10 - math.log10(max(r['fitness'], 1e-30)), stage='full', nmse_dev=r['fitness'],
               segment_nmse=seg, evaluations_left=conf['eval_cap'] - n - 1)
else:
    out = dict(score=0.0, stage='error', error=r['error'][:1200], evaluations_left=conf['eval_cap'] - n - 1)
print(json.dumps(out))
