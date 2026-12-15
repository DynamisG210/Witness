"""One external-baseline search through SkyDiscover (evox | openevolve | shinkaevolve) on a prepared Witness board card.

Protocol: the same root, task text and DEV evaluator as Witness (the board's frozen adapter, via eval_card.py),
gpt-6.2-sol at reasoning effort low for every LLM role (forced and logged by llm_gate.py), budget = the root plus
12 evaluated candidates (failed ones count; a 13th new candidate is refused and stops the run), sequential
evaluation, delivery = the earliest best correct DEV candidate (the same rule as Witness). Framework settings are
otherwise SkyDiscover defaults, except: ShinkaEvolve runs one job at a time and without the code-embedding novelty
filter (it needs a separate embedding model); OpenEvolve evaluates one candidate at a time.

Environment:
  WITNESS_UPSTREAM_BASE_URL, WITNESS_UPSTREAM_API_KEY   upstream provider for llm_gate.py (required)
  WITNESS_EVAL_PYTHON   interpreter that runs eval_card.py (the board adapter's environment; default: this one)
  WITNESS_NEW           evaluated candidates after the root (default 12)
  WITNESS_CAP_USD       optional per-run spend cap; the gate stops the run once the estimate reaches it

usage: sky_job.py SEARCH CARD OUT GATE_PORT
  -> OUT/SUMMARY.json (trajectory, delivered program, calls, tokens), OUT/LLM_LEDGER.jsonl (one line per model call)
"""
import atexit
import importlib.util
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

SEARCH, CARD, OUT, PORT = sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve(), int(sys.argv[4])
assert SEARCH in ('evox', 'openevolve', 'shinkaevolve'), SEARCH
HERE = Path(__file__).resolve().parent
sys.path = [p for p in sys.path if Path(p or '.').resolve() != HERE]  # keep local files from shadowing installed packages
EVAL_PYTHON = os.environ.get('WITNESS_EVAL_PYTHON') or sys.executable
MODEL, EFFORT, NEW = 'gpt-6.2-sol', 'low', int(os.environ.get('WITNESS_NEW') or 12)
card = json.loads(CARD.read_text())
ale = card['adapter_config'].get('task') == 'ale'
OUT.mkdir(parents=True, exist_ok=False)
task = OUT / 'task'
(task / 'evals').mkdir(parents=True)
(task / 'SPEC.json').write_text(json.dumps(dict(card=str(CARD), python=EVAL_PYTHON, eval_card=str(HERE / 'eval_card.py'),
                                                stop=str(OUT / 'STOP'), limit=NEW + 1, ale=ale)))
EVALUATOR = r'''import json, os, subprocess, time
from pathlib import Path
HERE = Path(%r)  # absolute: frameworks may copy this file elsewhere
S = json.loads((HERE / 'SPEC.json').read_text())
FAIL = 0.0 if S['ale'] else -100.0


def evaluate(program_path):
    ev = HERE / 'evals'
    lock = os.open(str(ev / '.lock'), os.O_CREAT | os.O_RDWR)
    import fcntl
    fcntl.flock(lock, fcntl.LOCK_EX)
    n = len([d for d in ev.iterdir() if d.is_dir()])
    if n >= S['limit']:
        Path(S['stop']).write_text('evaluation budget used')
        fcntl.flock(lock, fcntl.LOCK_UN)
        return {'combined_score': FAIL, 'correct': 0.0, 'artifacts': {'feedback': 'evaluation budget exhausted'}}
    out = ev / ('%%03d' %% n)
    out.mkdir()
    fcntl.flock(lock, fcntl.LOCK_UN)
    src = Path(program_path).read_text()
    (out / 'program').write_text(src)
    t = time.time()
    p = subprocess.run([S['python'], '-B', S['eval_card'], S['card'], str(out / 'program'), str(out)], capture_output=True, text=True, timeout=3000)
    try:
        m = json.loads((out / 'metrics.json').read_text())
    except Exception:
        m = {'combined_score': FAIL, 'correct': False, 'error': 'evaluator crashed: ' + p.stderr[-500:], 'public': {}, 'infra': True}
    m['seconds'] = round(time.time() - t, 1)
    (out / 'metrics.json').write_text(json.dumps(m))
    if n >= S['limit'] - 1 and not Path(S['stop']).exists():  # last budgeted evaluation: no model call after it
        Path(S['stop']).write_text('evaluation budget used')
    feedback = ((m['error'] + ' | ') if m.get('error') else '') + json.dumps(m.get('public', {}))
    return {'combined_score': m['combined_score'], 'correct': float(bool(m['correct'])), 'artifacts': {'feedback': feedback[:2000]}}


if __name__ == '__main__':  # ShinkaEvolve CLI form: --program_path P --results_dir D
    import argparse
    ap = argparse.ArgumentParser(); ap.add_argument('--program_path', required=True); ap.add_argument('--results_dir', required=True)
    a = ap.parse_args()
    os.makedirs(a.results_dir, exist_ok=True)
    r = evaluate(a.program_path)
    ok = bool(r['correct'])
    Path(a.results_dir, 'correct.json').write_text(json.dumps({'correct': ok, 'error': '' if ok else r['artifacts']['feedback']}))
    Path(a.results_dir, 'metrics.json').write_text(json.dumps({'combined_score': r['combined_score'], 'public': {'feedback': r['artifacts']['feedback']}, 'private': {}}))
'''
(task / 'evaluator.py').write_text(EVALUATOR % str(task))
_spec = importlib.util.spec_from_file_location('task_text', HERE / 'task_text.py')
_tt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_tt)
kind = 'ale' if ale else 'sr'
init = task / ('initial_program.cpp' if ale else 'initial_program.py')
init.write_text(_tt.initial_program(kind, card))
system = (_tt.ALE_PREAMBLE if ale else '') + _tt.task_message(kind, card['task_contract'])

gate_log = OUT / 'LLM_LEDGER.jsonl'
import yaml  # noqa: E402
from skydiscover import run_discovery  # noqa: E402
gate = subprocess.Popen([sys.executable, '-B', str(HERE / 'llm_gate.py'), str(PORT), str(gate_log), str(OUT / 'STOP'),
                         os.environ.get('WITNESS_CAP_USD', '')],
                        stdout=open(OUT / 'gate.out', 'w'), stderr=subprocess.STDOUT)
atexit.register(gate.terminate)


def _capwatch():  # the gate wrote STOP at the spend cap: stop now and exit 4
    while True:
        time.sleep(5)
        try:
            t = (OUT / 'STOP').read_text()
        except OSError:
            continue
        if t.startswith('spend cap'):
            (OUT / 'CAP_KILLED').write_text(t)
            try:
                gate.terminate()
            finally:
                os._exit(4)


threading.Thread(target=_capwatch, daemon=True).start()
time.sleep(2)
os.environ.update(OPENAI_API_KEY='gate', OPENAI_BASE_URL=f'http://127.0.0.1:{PORT}/v1')

config = {
    'language': 'cpp' if ale else 'python',
    'max_iterations': NEW,
    'checkpoint_interval': 100,
    'max_solution_length': 60000,
    'llm': {'api_base': f'http://127.0.0.1:{PORT}/v1', 'models': [{'name': MODEL, 'weight': 1.0}], 'reasoning_effort': EFFORT,
            'temperature': None, 'max_tokens': 16384, 'timeout': 1200, 'retries': 3, 'retry_delay': 10},
    'prompt': {'system_message': system},
    'evaluator': {'timeout': 3100, 'max_retries': 0, 'cascade_evaluation': False, 'parallel_evaluations': 1},
}
cfg_path = task / 'config.yaml'
cfg_path.write_text(yaml.safe_dump(config, sort_keys=False, allow_unicode=True))
started = time.time()
status = dict(search=SEARCH, card=str(CARD), started=started)
try:
    if SEARCH == 'shinkaevolve':
        # Drive ShinkaEvolve's own runner directly (newer ShinkaEvolve releases no longer match SkyDiscover's adapter):
        # defaults otherwise, one evaluation and one proposal at a time, no embedding novelty filter.
        # num_generations = root (generation 0) + NEW candidates.
        from shinka.core import EvolutionConfig, ShinkaEvolveRunner
        from shinka.database import DatabaseConfig
        from shinka.launch import LocalJobConfig
        (OUT / 'run').mkdir(exist_ok=True)
        kw = dict(reasoning_efforts=[EFFORT], max_tokens=[16384])
        evo = EvolutionConfig(task_sys_msg=system, num_generations=NEW + 1, language='cpp' if ale else 'python', llm_models=[MODEL],
                              llm_kwargs=kw, meta_llm_models=[MODEL], meta_llm_kwargs=kw, novelty_llm_models=[MODEL],
                              novelty_llm_kwargs=kw, embedding_model=None, init_program_path=str(init),
                              results_dir=str(OUT / 'run' / 'results'), job_type='local')
        runner = ShinkaEvolveRunner(evo_config=evo, job_config=LocalJobConfig(eval_program_path=str(task / 'evaluator.py'), time='00:52:00'),
                                    db_config=DatabaseConfig(db_path=str(OUT / 'run' / 'evolution.sqlite')),
                                    max_evaluation_jobs=1, max_proposal_jobs=1, verbose=False)
        result = runner.run()
    else:
        result = run_discovery(evaluator=str(task / 'evaluator.py'), initial_program=str(init), config=str(cfg_path),
                               iterations=NEW, search=SEARCH, output_dir=str(OUT / 'run'), cleanup=False)
    status['framework_best_score'] = getattr(result, 'best_score', None)
except Exception as e:
    status['framework_error'] = (type(e).__name__ + ': ' + str(e))[-1500:]
finally:
    gate.terminate()
status['seconds'] = round(time.time() - started)
evals = []
for e in sorted(d for d in (task / 'evals').iterdir() if d.is_dir()):
    try:
        m = json.loads((e / 'metrics.json').read_text())
    except Exception:
        m = dict(correct=False, combined_score=None, error='missing metrics', infra=True)
    evals.append(dict(dir=e.name, score=m.get('combined_score'), correct=bool(m.get('correct')), infra=bool(m.get('infra')),
                      error=(m.get('error') or '')[:200], seconds=m.get('seconds')))
good = [x for x in evals if x['correct'] and x['score'] is not None]
best = max(good, key=lambda x: x['score']) if good else None  # max keeps the earliest maximum
calls = [json.loads(line) for line in gate_log.read_text().splitlines()] if gate_log.exists() else []
ok = [c for c in calls if c.get('status') == 200]
status.update(evaluations=len(evals), correct=len(good), infra_failures=sum(x['infra'] for x in evals), trajectory=[x['score'] for x in evals],
              best=best, best_program=str(task / 'evals' / best['dir'] / 'program') if best else None,
              calls=len(ok), failed_calls=sum(1 for c in calls if c.get('status') != 200 and not c.get('refused')),
              input_tokens=sum(c.get('input_tokens') or 0 for c in ok), output_tokens=sum(c.get('output_tokens') or 0 for c in ok),
              cached_tokens=sum(c.get('cached_tokens') or 0 for c in ok), usd=round(sum(c.get('usd') or 0 for c in ok), 4),
              served_models=sorted({str(c.get('served_model')) for c in ok}), served_efforts=sorted({str(c.get('served_effort')) for c in ok}),
              rewrites=sum(1 for c in ok if c.get('rewrite')))
# failed_calls: the gate's STOP refusals after the evaluation budget are free and are not failures
(OUT / 'SUMMARY.json').write_text(json.dumps(status, indent=1))
print(json.dumps({k: status[k] for k in ('evaluations', 'correct', 'infra_failures', 'calls', 'input_tokens', 'output_tokens', 'served_models')}))
sys.exit(0 if status['evaluations'] >= 2 and not status['infra_failures'] and status['calls'] > 0 and status['failed_calls'] <= status['calls'] else 1)
