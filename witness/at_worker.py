"""One program on AlgoTune instances, on the one core this process is pinned to. Runs inside the judge's sandbox.

usage: at_worker.py SPEC.json   SPEC = {bench, task, n, seeds, warm_seed, runs, ref_ms|null, program|null, keep, wall}
Follows the official measurement (AlgoTuner/utils/isolated_benchmark.py): problems from the task's own generator, BLAS on one
thread, every run in a fresh process image with one untimed call on a different instance before the one timed call, lazy outputs
materialized inside the timed region, minimum over the runs, validity by the task's own is_solution. Differences, for all programs
alike: the process image is a fork of a parent that imported the program, built Solver() and called it once on a spare instance
(so compilation is paid once, untimed as in the official protocol), and the solution of the last run is the one checked.
program = null times the official reference solver (Task.solve). Prints one JSON line."""
import gc
import importlib
import importlib.util
import json
import logging
import os
import pickle
import select
import signal
import sys
import time
import traceback

CLOCK = time.perf_counter_ns
SPEC = json.load(open(sys.argv[1]))
WORK = os.path.dirname(os.path.abspath(sys.argv[1]))
T_START = time.monotonic()
_fork, _exit, _kill, _waitpid, _dump, _load = os.fork, os._exit, os.kill, os.waitpid, pickle.dump, pickle.load


def materialize(obj):  # AlgoTuner's deep_materialize_fast
    if hasattr(obj, '__array__'):
        return np.asarray(obj)
    if isinstance(obj, dict):
        return {k: materialize(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [materialize(v) for v in obj]
    if isinstance(obj, tuple):
        done = tuple(materialize(v) for v in obj)
        if hasattr(obj, '_fields'):
            try:
                return obj.__class__(*done)
            except TypeError:
                return done
        return done
    return obj


def last_error():
    """Traceback lines of the program itself, without host paths."""
    et, ev, tb = sys.exc_info()
    frames = [f for f in traceback.extract_tb(tb) if f.filename.endswith('program.py')]
    where = '; '.join('line %d in %s: %s' % (f.lineno, f.name, (f.line or '').strip()) for f in frames[-3:])
    return ('%s: %s' % (et.__name__, str(ev)[:700])) + (' [' + where[:600] + ']' if where else '')


def recv(fd, limit):
    """One length-prefixed message from a pipe, or None at timeout/EOF."""
    buf, end = b'', time.monotonic() + limit
    while True:
        if len(buf) >= 8 and len(buf) >= 8 + int.from_bytes(buf[:8], 'little'):
            return buf[8:8 + int.from_bytes(buf[:8], 'little')]
        left = end - time.monotonic()
        if left <= 0 or not select.select([fd], [], [], left)[0]:
            return None
        part = os.read(fd, 1 << 16)
        if not part:
            return None
        buf += part


def send(fd, obj):
    raw = json.dumps(obj).encode()
    os.write(fd, len(raw).to_bytes(8, 'little') + raw)


sys.path.insert(0, SPEC['bench'])
import numpy as np  # noqa: E402
logging.disable(logging.NOTSET)
logging.getLogger().addHandler(logging.NullHandler())
importlib.import_module('AlgoTuneTasks.%s.%s' % (SPEC['task'], SPEC['task']))
from AlgoTuneTasks.base import TASK_REGISTRY  # noqa: E402
TASK = TASK_REGISTRY[SPEC['task']]()


def problem(seed):
    return TASK.generate_problem(SPEC['n'], random_seed=seed)


# The checker: forked before the program is imported, so nothing the program does can reach it. Idle while a run is timed.
q_r, q_w = os.pipe()
a_r, a_w = os.pipe()
checker = _fork()
if checker == 0:
    os.close(q_w), os.close(a_r)

    class Keep(logging.Handler):
        lines = []

        def emit(self, record):
            if record.levelno >= logging.WARNING:
                Keep.lines.append(record.getMessage()[:300])
    logging.getLogger().addHandler(Keep())
    while True:
        m = recv(q_r, 1e6)
        if m is None:
            _exit(0)
        m = json.loads(m)
        Keep.lines = []
        try:
            with open(m['path'], 'rb') as f:
                sol = _load(f)
            ok = bool(TASK.is_solution(problem(m['seed']), sol))
            send(a_w, dict(ok=ok, message='' if ok else ' | '.join(Keep.lines[-3:])[:700] or 'is_solution returned False'))
        except BaseException as e:
            send(a_w, dict(ok=False, message=('is_solution failed: %s: %s' % (type(e).__name__, e))[:700]))
os.close(q_r), os.close(a_w)
out = dict(status='ok', error=None, cases=[], init_s=None)


def finish():
    out['seconds'] = round(time.monotonic() - T_START, 2)
    try:
        _kill(checker, signal.SIGKILL)
        _waitpid(checker, 0)
    except OSError:
        pass
    with open(WORK + '/RESULT', 'w') as f:
        json.dump(out, f)
    _exit(0)


warm = problem(SPEC['warm_seed'])
t0 = time.monotonic()


def too_long(*_):
    raise TimeoutError('import, Solver() and the first (untimed) call together took more than %d s' % SPEC['init_limit'])


signal.signal(signal.SIGALRM, too_long)
signal.alarm(SPEC['init_limit'])
try:
    if SPEC.get('program'):
        spec = importlib.util.spec_from_file_location('program', SPEC['program'])
        module = importlib.util.module_from_spec(spec)
        sys.modules['program'] = module
        spec.loader.exec_module(module)
        if not hasattr(module, 'Solver'):
            raise AttributeError('the program defines no class named Solver')
        solve = module.Solver().solve
    else:
        solve = TASK.solve
    materialize(solve(problem(SPEC['warm_seed'] - 1)))
except BaseException:
    out.update(status='error', error=last_error())
    signal.alarm(0)
    finish()
signal.alarm(0)
out['init_s'] = round(time.monotonic() - t0, 2)

for i, seed in enumerate(SPEC['seeds']):
    prob = problem(seed)
    ref = SPEC['ref_ms'][i] if SPEC.get('ref_ms') else None
    limit = (2 * 10 * ref / 1000 if ref else 60) + 10
    times, err, state = [], '', 'ACCEPTED'
    for run in range(SPEC['runs']):
        r, w = os.pipe()
        pid = _fork()
        if pid == 0:
            try:
                os.close(r)
                first = materialize(solve(warm))
                if first is None:
                    raise ValueError('solve returned None')
                del first
                gc.collect()
                t = CLOCK()
                res = materialize(solve(prob))
                dt = CLOCK() - t
                if run == SPEC['runs'] - 1:
                    with open(WORK + '/tmp/sol.pkl', 'wb') as f:
                        _dump(res, f, protocol=5)
                send(w, dict(ns=dt))
            except BaseException:
                try:
                    send(w, dict(error=last_error()))
                except BaseException:
                    pass
            _exit(0)
        os.close(w)
        m = recv(r, limit)
        os.close(r)
        if m is None:
            try:
                _kill(pid, signal.SIGKILL)
            except OSError:
                pass
        _, code = _waitpid(pid, 0)
        m = json.loads(m) if m else dict(error='the process died or ran past the limit (wait status %d)' % code, gone=True)
        if 'ns' not in m:
            state, err = ('TIMEOUT' if m.get('gone') else 'ERROR'), m['error']
            break
        times.append(m['ns'] / 1e6)
    ms = min(times) if times else None
    if state == 'ACCEPTED' and ref and ms > 10 * ref:
        state, err = 'TIMEOUT', 'slower than 10 times the reference (%.1f ms against %.1f ms)' % (ms, ref)
    if state == 'ACCEPTED':
        send(q_w, dict(seed=seed, path=WORK + '/tmp/sol.pkl'))
        a = recv(a_r, 300)
        a = json.loads(a) if a else dict(ok=False, message='validity check did not finish')
        if not a['ok']:
            state, err = 'INVALID', a['message']
        if SPEC.get('keep') and ms is not None:
            with open(WORK + '/tmp/sol.pkl', 'rb') as f:
                out.setdefault('shown', []).append(repr(_load(f))[:SPEC['keep']])
    try:
        os.unlink(WORK + '/tmp/sol.pkl')
    except OSError:
        pass
    out['cases'].append(dict(seed=seed, ms=ms, all_ms=[round(x, 4) for x in times], judge=state, message=err[:900]))
    warm = prob
    if time.monotonic() - T_START > SPEC['wall']:
        out.update(status='error', error='the whole evaluation ran past %d s' % SPEC['wall'])
        break
    if sum(c['judge'] != 'ACCEPTED' for c in out['cases']) >= 5 and SPEC.get('ref_ms'):  # decided already: any case not accepted = no speedup
        for s in SPEC['seeds'][i + 1:]:
            out['cases'].append(dict(seed=s, ms=None, all_ms=[], judge='SKIPPED', message='not run: five cases had already failed'))
        break
finish()
