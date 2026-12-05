"""Author-written analysis in the equation-discovery sandbox (arm open_tool).

The author's function analyze(X, y, pred, names) runs in the same one-core bubblewrap sandbox, cgroup
and core lease as candidate equations, on the DEV rows only: X (inputs), y (targets) and pred (the
best program's fitted DEV predictions). Whatever text it returns is shown to the author next decision.
"""
import json
import os
from pathlib import Path
import subprocess
import time
import uuid

try:
    import sr_evaluator as ev
except ImportError:  # classification boards: the frozen ML evaluator has the same sandbox helpers
    import ml_evaluator as ev

HERE = Path(__file__).resolve().parent
WORKER = '''import contextlib
import io
import json
import numpy as np
from candidate import analyze, NAMES
with np.load('/input.npz', allow_pickle=False) as d:
    X, y, P = d['X_train'], d['y_train'], d['X_eval'][:, 0]
printed = io.StringIO()
with contextlib.redirect_stdout(printed):
    text = analyze(X.copy(), y.copy(), P.copy(), list(NAMES))
out = printed.getvalue() + ('' if text is None else str(text))
print(json.dumps({'text': out[:6000]}))
'''
# The lab variant also hands the author the evaluator's own fit: equation(*inputs, params) fitted by BFGS
# from ones on these DEV rows, returning (nmse, params) exactly as a DEV evaluation would score it.
WORKER_FIT = '''import contextlib
import io
import json
import numpy as np
from scipy.optimize import minimize
from candidate import analyze, NAMES
with np.load('/input.npz', allow_pickle=False) as d:
    X, y, P = d['X_train'], d['y_train'], d['X_eval'][:, 0]
COLS = [X[:, i].copy() for i in range(X.shape[1])]
VAR = float(np.var(y)) or 1.0


def fit(equation):
    def predict(p):
        with np.errstate(all='ignore'):
            v = np.asarray(equation(*COLS, p), dtype=float)
        return np.broadcast_to(v, (len(y),)) if v.ndim == 0 else v

    def loss(p):
        r = predict(p) - y
        value = float(np.mean(r * r))
        return value if np.isfinite(value) else 1e300
    res = minimize(loss, np.ones(10), method='BFGS')
    return float(res.fun) / VAR, [float(v) for v in res.x]


printed = io.StringIO()
with contextlib.redirect_stdout(printed):
    text = analyze(X.copy(), y.copy(), P.copy(), list(NAMES), fit)
out = printed.getvalue() + ('' if text is None else str(text))
print(json.dumps({'text': out[:6000]}))
'''


# The history variant also hands the author the fitted DEV predictions of every program measured so far,
# keyed by its alias (P0 is the root), so it can compare its own candidates row by row.
WORKER_HIST = '''import contextlib
import io
import json
import numpy as np
from candidate import analyze, NAMES
with np.load('/input.npz', allow_pickle=False) as d:
    X, y, P = d['X_train'], d['y_train'], d['X_eval'][:, 0]
    HISTORY = {k[2:]: d[k].copy() for k in d.files if k.startswith('H_')}
printed = io.StringIO()
with contextlib.redirect_stdout(printed):
    text = analyze(X.copy(), y.copy(), P.copy(), list(NAMES), HISTORY)
out = printed.getvalue() + ('' if text is None else str(text))
print(json.dumps({'text': out[:6000]}))
'''


# The probe variant hands the author predict(X_new): the current best program, fitted on these DEV rows
# exactly as a DEV evaluation fits it, evaluated at any input rows the author constructs (off the data,
# beyond its range, at chosen values of one input), so the author can interrogate its own law.
WORKER_PROBE = '''import contextlib
import io
import json
import numpy as np
from scipy.optimize import minimize
from best import equation as _best_equation
from candidate import analyze, NAMES
with np.load('/input.npz', allow_pickle=False) as d:
    X, y, P = d['X_train'], d['y_train'], d['X_eval'][:, 0]


def _cols(A):
    A = np.asarray(A, dtype=float)
    return [A[:, i] for i in range(A.shape[1])]


def _predict(A, p):
    with np.errstate(all='ignore'):
        v = np.asarray(_best_equation(*_cols(A), p), dtype=float)
    return np.broadcast_to(v, (len(A),)) if v.ndim == 0 else v


def _loss(p):
    r = _predict(X, p) - y
    value = float(np.mean(r * r))
    return value if np.isfinite(value) else 1e300


_PARAMS = minimize(_loss, np.ones(10), method='BFGS').x


def predict(X_new):
    X_new = np.atleast_2d(np.asarray(X_new, dtype=float))
    return np.array(_predict(X_new, _PARAMS), dtype=float)


printed = io.StringIO()
with contextlib.redirect_stdout(printed):
    text = analyze(X.copy(), y.copy(), P.copy(), list(NAMES), predict)
out = printed.getvalue() + ('' if text is None else str(text))
print(json.dumps({'text': out[:6000]}))
'''


WORKER_ML = '''import contextlib
import io
import json
import numpy as np
from candidate import analyze
with np.load('/input.npz', allow_pickle=False) as d:
    Xt, yt, Xd, yd, P = d['X_train'], d['y_train'], d['X_dev'], d['y_dev'], d['pred']
printed = io.StringIO()
with contextlib.redirect_stdout(printed):
    text = analyze(Xt.copy(), yt.copy(), Xd.copy(), yd.copy(), P.copy())
out = printed.getvalue() + ('' if text is None else str(text))
print(json.dumps({'text': out[:6000]}))
'''


def run_ml(cfg, out, source, X_train, y_train, X_dev, y_dev, pred):
    """Classification variant: the author's analyze(X_train, y_train, X_dev, y_dev, pred)."""
    import numpy as np
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    np.savez(out / 'input.npz', X_train=X_train, y_train=y_train, X_dev=X_dev, y_dev=y_dev, pred=np.asarray(pred, float),
             X_eval=np.zeros((1, 1)))
    return _sandbox(cfg, out, WORKER_ML, 'NAMES = []\n\n' + source, (90, 40))


def run(cfg, out, source, names, X, y, pred, with_fit=False, history=None, best_source=None):
    """Run one analysis; returns dict(text=..., error=..., cpu_seconds=...)."""
    import numpy as np
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    extra = {f'H_{k}': np.asarray(v, float) for k, v in (history or {}).items()}
    np.savez(out / 'input.npz', X_train=X, y_train=y, X_eval=np.asarray(pred, float).reshape(-1, 1), **extra)
    worker = (WORKER_PROBE if best_source is not None else WORKER_FIT if with_fit
              else WORKER_HIST if history is not None else WORKER)
    caps = (90, 40) if with_fit or best_source is not None else (30, 20)  # 40 s is also the sandbox RLIMIT_CPU
    return _sandbox(cfg, out, worker, f'NAMES = {list(names)!r}\n\n' + source, caps, best_source)


def _sandbox(cfg, out, worker, candidate, caps, best_source=None):
    """Run worker.py with the author's candidate in the one-core sandbox; input.npz is already in out."""
    wall, cpu_cap = caps
    (out / 'worker.py').write_text(worker)
    (out / 'best.py').write_text(best_source or '')
    (out / 'candidate.py').write_text(candidate)
    for f in ('input.npz', 'worker.py', 'candidate.py', 'best.py'):
        (out / f).chmod(0o444)
    group = Path('/sys/fs/cgroup') / ('witness-trial-' + uuid.uuid4().hex)
    group.mkdir()
    (group / 'memory.max').write_text(str(3 << 30))
    (group / 'pids.max').write_text('16')

    def enter_group():
        (group / 'cgroup.procs').write_text(str(os.getpid()))
        ev.caps()
    start = time.monotonic()
    with ev.cpu_lease(cfg) as cpu, (out / 'stdout').open('wb') as stdout, (out / 'stderr').open('wb') as stderr:
        args = ['taskset', '-c', str(cpu), 'bwrap', '--unshare-all', '--die-with-parent', '--new-session', '--cap-drop', 'ALL',
                '--ro-bind', '/usr', '/usr', '--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib64', '/lib64',
                '--ro-bind', str(ev.VENV), '/venv', '--dir', '/job', '--ro-bind', str(out / 'worker.py'), '/job/worker.py',
                '--ro-bind', str(out / 'candidate.py'), '/job/candidate.py', '--ro-bind', str(out / 'best.py'), '/job/best.py',
                '--ro-bind', str(out / 'input.npz'), '/input.npz',
                '--dev', '/dev', '--proc', '/proc', '--size', str(64 << 20), '--tmpfs', '/tmp', '--chdir', '/job',
                '--gid', '65534', '--uid', '65534', '/venv/bin/python', '-B', '/job/worker.py']
        proc = subprocess.Popen(args, stdout=stdout, stderr=stderr, stdin=subprocess.DEVNULL, start_new_session=True,
                                preexec_fn=enter_group,
                                env=dict(PATH='/usr/bin:/bin', HOME='/tmp', TMPDIR='/tmp', OMP_NUM_THREADS='1',
                                         OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1', NUMEXPR_NUM_THREADS='1',
                                         PYTHONHASHSEED='0', PYTHONNOUSERSITE='1'))
        while proc.poll() is None:
            if time.monotonic() - start >= wall or ev.group_cpu(group) >= cpu_cap:
                (group / 'cgroup.kill').write_text('1')
                proc.wait()
                break
            time.sleep(.025)
    (group / 'cgroup.kill').write_text('1')
    while (group / 'cgroup.procs').read_text().strip():
        time.sleep(.005)
    cpu_used = ev.group_cpu(group)
    group.rmdir()
    try:
        if proc.returncode:
            raise ValueError('analysis failed: ' + (out / 'stderr').read_text(errors='replace')[-600:])
        text = json.loads((out / 'stdout').read_bytes().splitlines()[-1])['text']
        result = dict(text=text, error=None)
    except (ValueError, IndexError, KeyError, TypeError) as exc:
        result = dict(text=None, error=str(exc)[-600:])
    result['cpu_seconds'] = round(cpu_used, 3)
    (out / 'RESULT.json').write_text(json.dumps(result))
    return result
