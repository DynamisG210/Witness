"""One CORAL search (one Codex agent, local session) on a prepared Witness board card (Linux).

Protocol: the same task text and root as every other method, DEV evaluator = the board's frozen adapter
(../common/eval_card.py), gpt-6.2-sol at reasoning effort low (Codex runtime option, and forced by
../common/llm_gate.py, which also holds the key), budget = 12 graded submissions counting tune and real ones
alike (the grader refuses a 13th and the run stops) plus the root, measured first as for every method, no web
research step, delivery = the earliest best correct submission. The agent runs under a Landlock allowlist
(system directories, Codex, the CORAL venv, its own run directory) with outbound proxies pointed at a closed
local port, so only the gate on 127.0.0.1 is reachable. Submissions are graded on the host, outside the agent's
sandbox, one at a time. On ALE boards the agent gets a free `g++` (gxx_service.py). Wall clock cap 4 h per 12
submissions.

Environment:
  CORAL_VENV            venv with CORAL installed (its `coral` command and Python run the session) (required)
  CORAL_CODEX_BIN       the Codex CLI executable used as CORAL's runtime (required)
  CORAL_SRC             CORAL source tree, when CORAL is an editable install (readable by the agent)
  WITNESS_CORAL_READ    extra read-only paths for the agent, separated by os.pathsep
  WITNESS_UPSTREAM_BASE_URL, WITNESS_UPSTREAM_API_KEY   upstream provider for llm_gate.py (required)
  WITNESS_EVAL_PYTHON   interpreter that runs eval_card.py (default: this one)
  WITNESS_NEW           graded submissions (default 12)
  WITNESS_CAP_USD       optional per-run spend cap
  CORAL_GXX_IMAGE       see gxx_service.py

usage: run_coral.py CARD OUT GATE_PORT     (then ../common/blind.py OUT)
"""
import importlib.util
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
COMMON = HERE.parent / 'common'
CARD, OUT, PORT = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), int(sys.argv[3])
EVAL_PYTHON = os.environ.get('WITNESS_EVAL_PYTHON') or sys.executable
VENV = Path(os.environ['CORAL_VENV']).resolve()
CODEX = Path(os.environ['CORAL_CODEX_BIN']).resolve()
CORAL_SRC = os.environ.get('CORAL_SRC')
EXTRA_READ = [p for p in os.environ.get('WITNESS_CORAL_READ', '').split(os.pathsep) if p]
MODEL, EFFORT = 'gpt-6.2-sol', 'low'
NEW = int(os.environ.get('WITNESS_NEW') or 12)
WALL = 4 * 3600 * NEW // 12


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tt = load('task_text', COMMON / 'task_text.py')
gx = load('gxx_service', HERE / 'gxx_service.py')
card = json.loads(CARD.read_text())
ale = card['adapter_config'].get('task') == 'ale'
kind = 'ale' if ale else 'sr'
prog = 'solution.cpp' if ale else 'solution.py'

OUT.mkdir(parents=True, exist_ok=False)
task = OUT / 'task'
seed = task / 'seed'
seed.mkdir(parents=True)
root = tt.initial_program(kind, card)
for m in ('// EVOLVE-BLOCK-START\n', '// EVOLVE-BLOCK-END\n', '# EVOLVE-BLOCK-START\n', '# EVOLVE-BLOCK-END\n'):
    root = root.replace(m, '')
(seed / prog).write_text(root)
gsrc = task / 'grader' / 'src' / 'witness_grader'
gsrc.mkdir(parents=True)
(gsrc / '__init__.py').write_text('')
(task / 'grader' / 'pyproject.toml').write_text('''[project]
name = "witness-grader"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = ["coral"]
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"
[tool.hatch.build.targets.wheel]
packages = ["src/witness_grader"]
''')
(OUT / 'GRADER.json').write_text(json.dumps(dict(card=str(CARD), limit=NEW, evals=str(OUT / 'evals'), program=prog, ale=ale)))
(OUT / 'evals').mkdir()
(gsrc / 'grader.py').write_text('''import fcntl, json, os, time
from pathlib import Path
from coral.grader import TaskGrader
S = json.loads(Path(%r).read_text())


class Grader(TaskGrader):
    """Every submission (real or tune) is one evaluation of the shared budget; the one past it is refused."""

    def evaluate(self):
        ev = Path(S['evals'])
        with open(ev / '.lock', 'a') as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            n = len([d for d in ev.iterdir() if d.is_dir()])
            if n >= S['limit']:
                (ev.parent / 'STOP').write_text('evaluation budget used')
                return self.fail('evaluation budget exhausted: no more submissions are graded')
            out = ev / ('%%03d' %% n)
            out.mkdir()
        path = Path(self.codebase_path) / S['program']
        if not path.exists():
            (out / 'metrics.json').write_text(json.dumps(dict(combined_score=None, correct=False, error='missing ' + S['program'])))
            return self.fail('missing ' + S['program'])
        src = path.read_text()
        (out / 'program').write_text(src)
        (out / 'meta.json').write_text(json.dumps(dict(tune=bool(self.tune), t=time.time())))
        # Graded outside the agent's sandbox: the host-side grader in run_coral.py picks up REQUEST and writes DONE.
        (out / 'REQUEST').write_text('1')
        t0 = time.time()
        while not (out / 'DONE').exists() and time.time() - t0 < 3000:
            time.sleep(2)
        try:
            m = json.loads((out / 'metrics.json').read_text())
        except Exception:
            return self.fail('evaluator crashed: ' + (out / 'eval.err').read_text(errors='replace')[-400:] if (out / 'eval.err').exists() else 'evaluator timed out')
        if not m.get('correct'):
            return self.fail((m.get('error') or 'failed')[:1500])
        return self.score(m['combined_score'], json.dumps(m.get('public', {}))[:1500])
''' % str(OUT / 'GRADER.json'))

description = (tt.ALE_PREAMBLE if ale else '') + tt.task_message(kind, card['task_contract']).replace(
    'Rules: the whole program lives inside the EVOLVE-BLOCK; write complete, compilable C++20.\n',
    f'Rules: write one complete, compilable C++20 program in `{prog}`.\n').replace(
    'Rules: only modify code inside the EVOLVE-BLOCK; keep the function name equation and its signature; use NumPy only.\n',
    f'Rules: keep the function name equation and its signature in `{prog}`; use NumPy only.\n')
tips = (f'You have a hard budget of {NEW} graded submissions in total (tune submissions count too); a submission past it is '
        'refused and the run ends. The grader scores the program on the DEV cases only. No internet access.')
if ale:
    tips += (' A `g++` command is available in your shell for compile checks (C++20; it links statically so you can also '
             'run the binary). Compiling is free: it is not a submission.')
cfg = {
    'task': {'name': 'witness-' + CARD.parent.name, 'description': description, 'tips': tips},
    'grader': {'entrypoint': 'witness_grader.grader:Grader', 'setup': [f'uv pip install -e {task / "grader"}'],
               'timeout': 3100, 'direction': 'maximize', 'args': {}},
    'agents': {'count': 1, 'runtime': 'codex', 'model': MODEL, 'runtime_options': {'model_reasoning_effort': EFFORT, 'web_search': 'disabled'},
               'research': False, 'timeout': 3600},
    'workspace': {'results_dir': str(OUT / 'results'), 'repo_path': str(seed)},
    'run': {'session': 'local', 'stop': {'max_real_attempts': NEW}},
}
(task / 'task.yaml').write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))

# Codex as CORAL sees it: the gate as its only provider, effort low, a Landlock allowlist, closed proxies.
readable = ['/usr', '/lib', '/lib64', '/bin', '/sbin', '/etc', '/proc', '/sys', str(CODEX.parent), str(VENV)] + EXTRA_READ
if CORAL_SRC:
    readable.append(str(Path(CORAL_SRC).resolve()))  # an editable install: `coral eval` imports its source tree
binp = OUT / 'bin'
binp.mkdir()
(binp / 'codex').write_text(f'''#!{VENV}/bin/python
import ctypes, os, sys
LIBC = ctypes.CDLL(None, use_errno=True)
class RA(ctypes.Structure): _fields_ = [('h', ctypes.c_uint64)]
class PB(ctypes.Structure): _pack_ = 1; _fields_ = [('a', ctypes.c_uint64), ('fd', ctypes.c_int32)]
def ck(r):
    if r < 0: raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()))
    return r
def landlock(rd, wr):
    a = RA((1 << 13) - 1); fd = ck(LIBC.syscall(444, ctypes.byref(a), ctypes.sizeof(a), 0))
    for paths, rights in ((rd, (1 << 0) | (1 << 2) | (1 << 3)), (wr, (1 << 13) - 1)):
        for p in paths:
            if not os.path.exists(p): continue
            pfd = os.open(p, os.O_PATH | os.O_CLOEXEC)
            r = PB(rights if os.path.isdir(p) else rights & 0b111, pfd); ck(LIBC.syscall(445, fd, 1, ctypes.byref(r), 0)); os.close(pfd)
    ck(LIBC.prctl(38, 1, 0, 0, 0)); ck(LIBC.syscall(446, fd, 0))
args = sys.argv[1:]
prov = 'model_providers.gate={{name="gate",base_url="http://127.0.0.1:{PORT}/v1",env_key="GATE_KEY",wire_api="responses"}}'
# All `-c` overrides go before the subcommand, ours last: when CORAL's own `-c` (effort, web_search) sit after `exec`,
# Codex takes that exec-level list instead of ours and falls back to its default provider.
cfgs, rest, i = [], [], 0
while i < len(args):
    if args[i] in ('-c', '--config') and i + 1 < len(args):
        cfgs += ['-c', args[i + 1]]; i += 2
    else:
        rest.append(args[i]); i += 1
argv = [{str(CODEX)!r}] + cfgs + ['-c', 'model_provider="gate"', '-c', prov, '-c', 'model_reasoning_effort="{EFFORT}"'] + rest[:1] + [
    '--skip-git-repo-check'] + rest[1:]
dead = 'http://127.0.0.1:9'
env = dict(os.environ, GATE_KEY='gate', HTTPS_PROXY=dead, HTTP_PROXY=dead, https_proxy=dead, http_proxy=dead, ALL_PROXY=dead,
           NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost', CODEX_HOME='{OUT}/codex_home', TMPDIR='{OUT}/tmp')
os.makedirs('{OUT}/codex_home', exist_ok=True); os.makedirs('{OUT}/tmp', exist_ok=True)
null = os.open('/dev/null', os.O_RDONLY); os.dup2(null, 0)
landlock({readable!r}, ['{OUT}', '/dev'])
os.execve(argv[0], argv, env)
''')
os.chmod(binp / 'codex', 0o755)
if ale:  # compile entrance: the agent's g++ requests are compiled host-side
    for name in ('g++', 'c++'):
        (binp / name).write_text(gx.agent_wrapper(OUT, VENV))
        os.chmod(binp / name, 0o755)

gate_log = OUT / 'LLM_LEDGER.jsonl'
gate = subprocess.Popen([str(VENV / 'bin' / 'python'), '-B', str(COMMON / 'llm_gate.py'), str(PORT), str(gate_log), str(OUT / 'STOP'),
                         os.environ.get('WITNESS_CAP_USD', '')], stdout=open(OUT / 'gate.out', 'w'), stderr=subprocess.STDOUT)
time.sleep(2)
(OUT / 'home').mkdir()
(OUT / 'tmp').mkdir(exist_ok=True)
env = dict(os.environ, PATH=f'{binp}:{VENV}/bin:/usr/local/bin:/usr/bin:/bin', VIRTUAL_ENV=str(VENV), TMPDIR=str(OUT / 'tmp'),
           UV_CACHE_DIR=str(OUT / 'uvcache'), PIP_CACHE_DIR=str(OUT / 'pipcache'), HOME=str(OUT / 'home'),
           SETUPTOOLS_SCM_PRETEND_VERSION='0.0.0')  # a CORAL source copy without .git
# Older git ignores GIT_CONFIG_* variables: put safe.directory and an identity in $HOME/.gitconfig.
(OUT / 'home' / '.gitconfig').write_text('[safe]\n\tdirectory = *\n[user]\n\tname = CORAL\n\temail = coral@local\n')
subprocess.run(['git', 'init', '-q'], cwd=seed, env=env)
subprocess.run(['git', 'add', '-A'], cwd=seed, env=env)
subprocess.run(['git', 'commit', '-qm', 'seed'], cwd=seed, env=env)


def run_eval(out):
    p = subprocess.run([EVAL_PYTHON, '-B', str(COMMON / 'eval_card.py'), str(CARD), str(out / 'program'), str(out)],
                       capture_output=True, text=True, timeout=3000)
    (out / 'eval.err').write_text(p.stderr[-4000:])


def host_grader():  # serial grading of the agent's submissions outside its sandbox (the same evaluator as every method)
    while True:
        for e in sorted(d for d in (OUT / 'evals').iterdir() if d.is_dir()):
            if (e / 'REQUEST').exists() and not (e / 'DONE').exists():
                try:
                    run_eval(e)
                except Exception as x:
                    (e / 'eval.err').write_text(repr(x))
                (e / 'DONE').write_text('1')
        try:
            done = sum(1 for d in (OUT / 'evals').iterdir() if d.is_dir() and (d / 'DONE').exists())
            if done >= NEW and not (OUT / 'STOP').exists():
                (OUT / 'STOP').write_text('evaluation budget used (last graded)')
        except Exception:
            pass
        time.sleep(2)


# the root is the first candidate, as for every other method (root + 12 evaluations; the earliest best is delivered)
(OUT / 'root_eval').mkdir()
(OUT / 'root_eval' / 'program').write_text((seed / prog).read_text())
run_eval(OUT / 'root_eval')
threading.Thread(target=host_grader, daemon=True).start()
if ale:
    threading.Thread(target=gx.serve, args=(OUT, sorted(os.sched_getaffinity(0))[:1], OUT / 'gxx.log'), daemon=True).start()
started = time.time()
status = dict(search='coral', card=str(CARD), started=started)
proc = subprocess.Popen([str(VENV / 'bin' / 'coral'), 'start', '-c', str(task / 'task.yaml')], cwd=task, env=env,
                        stdout=open(OUT / 'coral.out', 'w'), stderr=subprocess.STDOUT, start_new_session=True)
try:
    while proc.poll() is None:
        time.sleep(15)
        if (time.time() - started > 300 and not (gate_log.exists() and gate_log.stat().st_size)
                and 'Traceback (most recent call last)' in (OUT / 'coral.out').read_text(errors='replace')):
            (OUT / 'STOP').write_text('coral start failed before any model call (see coral.out)')
        if time.time() - started > WALL or (OUT / 'STOP').exists():
            status['stopped'] = 'wall clock' if time.time() - started > WALL else (OUT / 'STOP').read_text().strip()
            subprocess.run([str(VENV / 'bin' / 'coral'), 'stop'], cwd=task, env=env, timeout=120, capture_output=True)
            time.sleep(20)
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                time.sleep(10)
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
            break
finally:
    gate.terminate()
status['returncode'] = proc.poll()
status['seconds'] = round(time.time() - started)
evals = []
for e in sorted(d for d in (OUT / 'evals').iterdir() if d.is_dir()):
    try:
        m = json.loads((e / 'metrics.json').read_text())
    except Exception:
        m = dict(correct=False, combined_score=None, error='missing metrics', infra=True)
    evals.append(dict(dir=e.name, score=m.get('combined_score'), correct=bool(m.get('correct')), infra=bool(m.get('infra')),
                      error=(m.get('error') or '')[:200], seconds=m.get('seconds')))
try:
    rm = json.loads((OUT / 'root_eval' / 'metrics.json').read_text())
except Exception:
    rm = dict(correct=False, combined_score=None, infra=True)
root = dict(dir='../root_eval', score=rm.get('combined_score'), correct=bool(rm.get('correct')), infra=bool(rm.get('infra')),
            error=(rm.get('error') or '')[:200])
good = [x for x in [root] + evals if x['correct'] and x['score'] is not None]
best = max(good, key=lambda x: x['score']) if good else None  # max() keeps the earliest among ties
status['root'] = root
calls = [json.loads(line) for line in gate_log.read_text().splitlines()] if gate_log.exists() else []
ok = [c for c in calls if c.get('status') == 200]
status.update(evaluations=len(evals), correct=len(good), infra_failures=sum(x['infra'] for x in evals), trajectory=[x['score'] for x in evals],
              best=best, best_program=str(OUT / 'evals' / best['dir'] / 'program') if best else None,
              calls=len(ok), failed_calls=len(calls) - len(ok), input_tokens=sum(c.get('input_tokens') or 0 for c in ok),
              output_tokens=sum(c.get('output_tokens') or 0 for c in ok), cached_tokens=sum(c.get('cached_tokens') or 0 for c in ok),
              usd=round(sum(c.get('usd') or 0 for c in ok), 4),
              served_models=sorted({str(c.get('served_model')) for c in ok}), served_efforts=sorted({str(c.get('served_effort')) for c in ok}))
(OUT / 'SUMMARY.json').write_text(json.dumps(status, indent=1))
print(json.dumps({k: status[k] for k in ('evaluations', 'correct', 'calls', 'input_tokens', 'output_tokens', 'usd', 'seconds')}))
if (OUT / 'STOP').exists() and (OUT / 'STOP').read_text().startswith('spend cap'):
    sys.exit(4)
sys.exit(0 if status['evaluations'] >= 2 and not status['infra_failures'] else 1)
