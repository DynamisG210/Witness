"""Author-written analysis on AlgoTune boards: the counterpart of ale_analysis.py (same two functions, same caller).

analyze(cases) runs in the one-core bubblewrap sandbox and core lease of the other analyses, with the task's packages and
with the current best program importable as `program`. Problems are rebuilt from the official generator when a case's
"problem" is read; nothing here touches test instances or the evaluation count.
"""
import json
import os
from pathlib import Path
import resource
import shutil
import subprocess
import time
import uuid

import sr_evaluator as ev

B = Path(os.environ.get('WITNESS_ALGOTUNE', 'data/algotune')).resolve()
PY = Path(os.environ.get('WITNESS_ALGOTUNE_PYTHON') or B / 'venv/bin/python')
VENV = PY.parent.parent
WORKER = r'''import contextlib, importlib, io, json, logging, numpy, os, sys
JOB = '/job'
sys.path[:0] = [JOB, '/bench']
logging.disable(logging.CRITICAL)
with open(JOB + '/cases.json') as f:
    D = json.load(f)
importlib.import_module('AlgoTuneTasks.%s.%s' % (D['task'], D['task']))
from AlgoTuneTasks.base import TASK_REGISTRY
_task = TASK_REGISTRY[D['task']]()


class Case(dict):
    """A DEV case; its "problem" is generated when read (the two latest are kept)."""
    _kept = {}

    def __getitem__(self, key):
        if key != 'problem':
            return dict.__getitem__(self, key)
        seed = dict.__getitem__(self, '_seed')
        if seed not in Case._kept:
            while len(Case._kept) >= 2:
                Case._kept.pop(next(iter(Case._kept)))
            Case._kept[seed] = _task.generate_problem(D['n'], random_seed=seed)
        return Case._kept[seed]

    def get(self, key, default=None):
        return self[key] if key == 'problem' or key in self else default


from candidate import analyze
printed = io.StringIO()
with contextlib.redirect_stdout(printed):
    text = analyze([Case(c) for c in D['cases']])
out = printed.getvalue() + ('' if text is None else str(text))
for _p in (JOB + '/', os.path.dirname(os.path.dirname(json.__file__)) + '/', os.path.dirname(os.path.dirname(numpy.__file__)) + '/'):  # shorter profiles, no host paths
    out = out.replace(_p, '')
sys.__stdout__.write(json.dumps({'text': out[:6000]}) + '\n')
'''


def cases_of(data_path, leaf, rows):
    """DEV cases of one measured program, with the program itself."""
    frozen = json.loads(Path(data_path).read_bytes())
    if len(frozen) != len(rows):
        raise ValueError('best program measurements unavailable')
    return dict(task=frozen[0]['task'], n=frozen[0]['n'], program=(Path(leaf) / 'program.py').read_text(), cases=[
        dict(problem=None, _seed=c['seed'], reference_ms=c['ref_ms'], time_ms=round(r['time'] * 1000, 4), score=r['raw_score'], judge=r['judge'],
             message=r['message']) for c, r in zip(frozen, rows)])


def limits():
    for key, value in ((resource.RLIMIT_CPU, 40), (resource.RLIMIT_AS, 14 << 30), (resource.RLIMIT_FSIZE, 1 << 20),
                       (resource.RLIMIT_CORE, 0), (resource.RLIMIT_NPROC, 12)):
        resource.setrlimit(key, (value, value))


def run(cfg, out, source, cases, caps=(90, 40)):
    """Run one analysis; returns dict(text=..., error=..., cpu_seconds=...)."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    (out / 'candidate.py').write_text(source)
    wall, cpu_cap = caps
    cases = dict(cases)
    job = Path('/dev/shm') / ('witness-analysis-' + uuid.uuid4().hex)
    job.mkdir()
    for name, text in (('program.py', cases.pop('program')), ('cases.json', json.dumps(cases)), ('worker.py', WORKER), ('candidate.py', source)):
        (job / name).write_text(text)
        (job / name).chmod(0o444)
    job.chmod(0o755)
    group = Path('/sys/fs/cgroup') / ('witness-trial-' + uuid.uuid4().hex)
    group.mkdir()
    (group / 'memory.max').write_text(str(8 << 30))
    (group / 'pids.max').write_text('16')
    base = Path(os.path.realpath(PY)).parent.parent  # the interpreter a venv points to, when it lives outside /usr

    def enter_group():
        (group / 'cgroup.procs').write_text(str(os.getpid()))
        limits()
    start = time.monotonic()
    try:
        with ev.cpu_lease(cfg) as cpu, (out / 'stdout').open('wb') as stdout, (out / 'stderr').open('wb') as stderr:
            args = ['taskset', '-c', str(cpu), 'bwrap', '--unshare-all', '--die-with-parent', '--new-session', '--cap-drop', 'ALL',
                    '--ro-bind', '/usr', '/usr', '--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib64', '/lib64']
            for path in dict.fromkeys((str(base), str(VENV))):
                if not path.startswith('/usr'):
                    args += ['--ro-bind', path, path]
            args += ['--ro-bind', str(B / 'bench'), '/bench', '--ro-bind', str(job), '/job', '--dev', '/dev', '--proc', '/proc',
                     '--size', str(64 << 20), '--tmpfs', '/tmp', '--chdir', '/tmp', '--gid', '65534', '--uid', '65534',
                     str(PY), '-B', '/job/worker.py']
            proc = subprocess.Popen(args, stdout=stdout, stderr=stderr, stdin=subprocess.DEVNULL, start_new_session=True,
                                    preexec_fn=enter_group,
                                    env=dict(PATH='/usr/bin:/bin', HOME='/tmp', TMPDIR='/tmp', OMP_NUM_THREADS='1',
                                             OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1', NUMEXPR_NUM_THREADS='1',
                                             NUMBA_NUM_THREADS='1', NUMBA_CACHE_DIR='/tmp', PYTHONHASHSEED='0', PYTHONNOUSERSITE='1'))
            while proc.poll() is None:
                if time.monotonic() - start >= wall or ev.group_cpu(group) >= cpu_cap:
                    (group / 'cgroup.kill').write_text('1')
                    proc.wait()
                    break
                time.sleep(.025)
    finally:
        (group / 'cgroup.kill').write_text('1')
        while (group / 'cgroup.procs').read_text().strip():
            time.sleep(.005)
        cpu_used = ev.group_cpu(group)
        group.rmdir()
        shutil.rmtree(job, ignore_errors=True)
    try:
        if proc.returncode:
            capped = 'stopped at the %d CPU-second limit. ' % cpu_cap if cpu_used >= cpu_cap - 1 else ''
            raise ValueError('analysis failed: ' + capped + (out / 'stderr').read_text(errors='replace').replace('/job/', '')[-600:])
        text = json.loads((out / 'stdout').read_bytes().splitlines()[-1])['text']
        result = dict(text=text, error=None)
    except (ValueError, IndexError, KeyError, TypeError) as exc:
        result = dict(text=None, error=str(exc)[-600:])
    result['cpu_seconds'] = round(cpu_used, 3)
    (out / 'RESULT.json').write_text(json.dumps(result))
    return result
