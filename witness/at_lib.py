"""Sandboxed runs of at_worker.py for the AlgoTune judge service and the blind scorer. Needs root: every run gets its own
user id, network and mount namespace and one exclusive core.

WITNESS_ALGOTUNE        data directory made by at_bench.py (bench/, roots/, texts/, SELECTION.json, DEV_REF.json);
                        readable by every user and not under /tmp, which each run replaces with its own
WITNESS_ALGOTUNE_PYTHON interpreter with the task packages (default: WITNESS_ALGOTUNE/venv/bin/python)
"""
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

B = Path(os.environ.get('WITNESS_ALGOTUNE', 'data/algotune')).resolve()
PY = os.environ.get('WITNESS_ALGOTUNE_PYTHON') or str(B / 'venv/bin/python')
WORK, LOCKS = '/dev/shm/witness-at', '/run/lock/witness-at'
WORKER = Path(__file__).resolve().parent / 'at_worker.py'


def take(cores):
    """Exclusive lease of one timing core. Keep its SMT sibling and, if possible, the other cores of its L3 cache idle."""
    os.makedirs(LOCKS, exist_ok=True)
    while True:
        for c in cores:
            fd = os.open(f'{LOCKS}/{c}.lock', os.O_RDWR | os.O_CREAT, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return c, fd
            except BlockingIOError:
                os.close(fd)
        time.sleep(0.05)


def run(core, task, n, seeds, runs, program=None, ref_ms=None, warm_seed=41, keep=0, wall=600, init_limit=120):
    """-> dict(status, error, cases=[{seed, ms, all_ms, judge, message}], init_s, seconds, stderr)"""
    os.makedirs(WORK, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='r-', dir=WORK))
    uid = 62200 + core
    try:
        os.chmod(work, 0o755)
        (work / 'tmp').mkdir()
        shutil.copyfile(WORKER, work / 'at_worker.py')
        if program is not None:
            (work / 'program.py').write_text(program)
        spec = dict(bench=str(B / 'bench'), task=task, n=n, seeds=seeds, runs=runs, ref_ms=ref_ms, warm_seed=warm_seed, keep=keep,
                    program=str(work / 'program.py') if program is not None else None, wall=wall, init_limit=init_limit)
        (work / 'SPEC.json').write_text(json.dumps(spec))
        for p in (work, work / 'tmp'):
            os.chown(p, uid, uid)
        env = dict(PATH='/usr/bin:/bin', HOME=str(work / 'tmp'), TMPDIR=str(work / 'tmp'), PYTHONDONTWRITEBYTECODE='1', PYTHONHASHSEED='0',
                   NUMBA_CACHE_DIR=str(work / 'tmp'), MPLBACKEND='Agg',
                   **{k: '1' for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS', 'NUMBA_NUM_THREADS')})
        cmd = ['unshare', '-m', '--propagation', 'unchanged', '-n', 'sh', '-c', 'mount --bind "$0" /tmp && exec "$@"', str(work / 'tmp'),
               'setpriv', f'--reuid={uid}', f'--regid={uid}', '--clear-groups', '--no-new-privs', 'taskset', '-c', str(core),
               'prlimit', '--nproc=256', f'--as={14 << 30}', '--core=0', PY, '-B', str(work / 'at_worker.py'), str(work / 'SPEC.json')]
        with open(work / 'stderr', 'wb') as err:
            p = subprocess.Popen(cmd, cwd=work / 'tmp', env=env, stdin=subprocess.DEVNULL, stdout=err, stderr=err, start_new_session=True)
            try:
                p.wait(wall + init_limit + 120)
            except subprocess.TimeoutExpired:
                pass
        subprocess.run(['pkill', '-9', '-U', str(uid)], check=False)
        p.wait()
        tail = (work / 'stderr').read_bytes()[-3000:].decode(errors='replace')
        try:
            res = json.loads((work / 'RESULT').read_text())
        except (OSError, ValueError):
            res = dict(status='error', error='the program ended the measuring process (exit %s)' % p.returncode, cases=[], init_s=None)
        return dict(res, stderr=tail, core=core)
    finally:
        shutil.rmtree(work, ignore_errors=True)
