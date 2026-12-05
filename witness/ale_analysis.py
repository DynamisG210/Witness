"""Author-written analysis for ALE-Bench boards (arm open_alelab).

The author's analyze(cases) runs in the same one-core bubblewrap sandbox, cgroup and core lease as the
equation-discovery analyses, on the DEV cases only: one dict per case with the full input file, the
current best program's output and standard error, its score, judge result and time. No program is
compiled or run here; whatever analyze prints or returns is shown to the author next decision.
"""
import json
import os
from pathlib import Path
import subprocess
import time
import uuid

import sr_evaluator as ev

WORKER = '''import contextlib
import io
import json
from candidate import analyze
with open('/cases.json') as f:
    CASES = json.load(f)
printed = io.StringIO()
with contextlib.redirect_stdout(printed):
    text = analyze(CASES)
out = printed.getvalue() + ('' if text is None else str(text))
print(json.dumps({'text': out[:6000]}))
'''


def cases_of(data_path, leaf, rows):
    """DEV cases of one measured program: frozen inputs plus its judged outputs, scores and times."""
    frozen = json.loads(Path(data_path).read_bytes())
    outputs = json.loads((Path(leaf) / 'OUTPUTS.json').read_bytes())
    if not (len(frozen) == len(outputs) == len(rows)):
        raise ValueError('best program outputs unavailable')
    return [dict(input=c['input'], output=o['output'], stderr=o['stderr'][-4000:], score=r['raw_score'], judge=r['judge'],
                 message=(o.get('message') or '')[-1000:], time=r['time']) for c, o, r in zip(frozen, outputs, rows)]


def run(cfg, out, source, cases, caps=(90, 40)):
    """Run one analysis; returns dict(text=..., error=..., cpu_seconds=...)."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    (out / 'cases.json').write_text(json.dumps(cases))
    (out / 'worker.py').write_text(WORKER)
    (out / 'candidate.py').write_text(source)
    for f in ('cases.json', 'worker.py', 'candidate.py'):
        (out / f).chmod(0o444)
    wall, cpu_cap = caps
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
                '--ro-bind', str(out / 'candidate.py'), '/job/candidate.py', '--ro-bind', str(out / 'cases.json'), '/cases.json',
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
    (out / 'cases.json').unlink()  # the frozen inputs and the program's outputs are kept elsewhere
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
