"""One external-baseline search through SkyDiscover (evox | openevolve | shinkaevolve) on a prepared Witness board card.

Protocol: the same root, task text and DEV evaluator as Witness (the board's frozen adapter, via eval_card.py),
gpt-6.2-sol at reasoning effort low for every LLM role (forced and logged by llm_gate.py), budget = the root plus
12 evaluated candidates (failed ones count; a 13th new candidate is refused and stops the run), sequential
evaluation, delivery = the earliest best correct DEV candidate (the same rule as Witness). Framework settings are
otherwise SkyDiscover defaults, except: ShinkaEvolve runs one job at a time and without the code-embedding novelty
filter (it needs a separate embedding model); OpenEvolve evaluates one candidate at a time, and its own code-length limit
(10,000 characters by default) is raised to 200,000.

Witness as a plug-in: on equation boards WITNESS_PLUGIN adds Witness's evidence to OpenEvolve or ShinkaEvolve through the
host's own feedback channel, without touching its search. HS = the residual diagnostics of every correct program; HW = the same
plus an optional analyze(X, y, pred, names) inside the program, run in the Witness sandbox after the evaluation. Both start from
a root with the same empty analyze() stub; only HW runs it and tells the model about it (plugin_feedback.py).

Environment:
  WITNESS_UPSTREAM_BASE_URL, WITNESS_UPSTREAM_API_KEY   upstream provider for llm_gate.py (required)
  WITNESS_EVAL_PYTHON   interpreter that runs eval_card.py (the board adapter's environment; default: this one)
  WITNESS_NEW           evaluated candidates after the root (default 12)
  WITNESS_PLUGIN        off (default) | HS | HW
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
_spec = importlib.util.spec_from_file_location('task_text', HERE / 'task_text.py')
_tt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_tt)
sys.path = [p for p in sys.path if Path(p or '.').resolve() != HERE]  # keep local files from shadowing installed packages
EVAL_PYTHON = os.environ.get('WITNESS_EVAL_PYTHON') or sys.executable
MODEL, EFFORT, NEW = 'gpt-6.2-sol', 'low', int(os.environ.get('WITNESS_NEW') or 12)
card = json.loads(CARD.read_text())
kind = _tt.board_kind(card)  # sr | ale | algotune
ale = kind != 'sr'  # program boards share the ALE score convention
language = 'cpp' if kind == 'ale' else 'python'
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
PLUGIN = os.environ.get('WITNESS_PLUGIN') or 'off'  # off | HS (residual diagnostics) | HW (HS + analyze())
assert PLUGIN in ('off', 'HS', 'HW') and (PLUGIN == 'off' or (SEARCH in ('openevolve', 'shinkaevolve') and kind == 'sr')), (PLUGIN, SEARCH)
if PLUGIN != 'off':  # wrap the unchanged native evaluate(); feedback goes to the host's own channel (plugin_feedback.py)
    (task / 'PLUGIN_SPEC.json').write_text(json.dumps(dict(mode=PLUGIN, host=SEARCH, helper=str(HERE / 'plugin_feedback.py'),
                                                         slots=os.environ.get('WITNESS_PLUGIN_SLOTS') or str(OUT / 'slots'))))
    _head, _main = EVALUATOR.split("\n\nif __name__ == '__main__':", 1)
    _old = "'public': {'feedback': r['artifacts']['feedback']}, 'private': {}}))"
    assert _main.count(_old) == 1
    _main = _main.replace(_old, _old[:-3] + ", **({'text_feedback': r['plugin_feedback']} if r.get('plugin_feedback') else {})}))"
                          + "\n    _plugin_mark(r.get('plugin_dir'), r.get('plugin_feedback'))")
    EVALUATOR = _head + r'''


PLUG = json.loads((HERE / 'PLUGIN_SPEC.json').read_text())
_native_evaluate = evaluate


def _plugin_mark(out, feedback):  # the feedback string is now in the host's native channel
    if out and feedback:
        p = Path(out) / 'PLUGIN.json'
        rec = json.loads(p.read_text())
        rec['written_back'] = True
        p.write_text(json.dumps(rec, indent=1))


def evaluate(program_path):
    ev = HERE / 'evals'
    before = {d.name for d in ev.iterdir() if d.is_dir()}
    r = _native_evaluate(program_path)
    new = sorted(d for d in ev.iterdir() if d.is_dir() and d.name not in before)
    if not new:  # budget refusal: no evaluation
        return r
    out = new[-1]
    try:
        p = subprocess.run([S['python'], '-B', PLUG['helper'], PLUG['mode'], S['card'], str(out), PLUG['slots']],
                           capture_output=True, text=True, timeout=300)
        fb = json.loads((out / 'PLUGIN.json').read_text()).get('feedback') or ''
    except Exception as e:
        (out / 'PLUGIN.json').write_text(json.dumps({'program': out.name, 'helper_error': repr(e)[-800:], 'written_back': False, 'feedback': ''}))
        fb = ''
    if not fb:
        return r
    if PLUG['host'] == 'shinkaevolve':  # __main__ writes it to metrics.json text_feedback (use_text_feedback=True)
        return dict(r, plugin_feedback=fb, plugin_dir=str(out))
    from openevolve.evaluation_result import EvaluationResult  # same metrics dict; artifacts reach the next prompt
    _plugin_mark(out, fb)
    return EvaluationResult(metrics=r, artifacts={'plugin_feedback': fb})


if __name__ == '__main__':''' + _main
    compile(EVALUATOR % str(task), 'evaluator.py', 'exec')
(task / 'evaluator.py').write_text(EVALUATOR % str(task))
init = task / ('initial_program.cpp' if language == 'cpp' else 'initial_program.py')
init.write_text(_tt.initial_program(kind, card))
ANALYZE_STUB = """

def analyze(X, y, pred, names):
    \"\"\"Optional data analysis of this program, run on the DEV rows after its evaluation (it does not change the score).

    X: DEV inputs, NumPy array of shape (rows, variables), one column per input in the order of names.
    y: DEV targets, NumPy array of shape (rows,).
    pred: this program's fitted predictions on the DEV rows, NumPy array of shape (rows,).
    names: list of the input variable names.
    Print your findings (a returned string is shown too): the output comes back in this program's evaluation
    feedback (first 1500 characters). NumPy and the Python standard library only.
    \"\"\"
    return None
"""
if PLUGIN != 'off':  # HS and HW roots carry the same empty analyze() stub; only HW runs it (and tells the model)
    _root = init.read_text()
    assert _root.count('\n# EVOLVE-BLOCK-END\n') == 1
    init.write_text(_root.replace('\n# EVOLVE-BLOCK-END\n', '\n' + ANALYZE_STUB + '# EVOLVE-BLOCK-END\n'))
system = (_tt.ALE_PREAMBLE if kind == 'ale' else '') + _tt.task_message(kind, card['task_contract'])
if PLUGIN == 'HW':  # Witness labnl TOOL text (witness/lean.py), adapted to the in-program mechanics
    HW_NOTE = '''
The program may also define a Python function analyze(X, y, pred, names) using NumPy and the
Python standard library only. After the program is evaluated the system runs it in the
sandbox on the DEV rows: X is the input array (one column per input, in the order of names), y the
targets and pred this program's fitted DEV predictions. What it prints and what it
returns (as text) appear in this program's evaluation feedback (the first 1500 characters). It costs
no evaluation (at most 20 CPU seconds). Use it to measure whatever would help you find the law.
'''
    system += HW_NOTE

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
    'language': language,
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
status = dict(search=SEARCH, plugin=PLUGIN, card=str(CARD), started=started)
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
        evo = EvolutionConfig(task_sys_msg=system, num_generations=NEW + 1, language=language, llm_models=[MODEL],
                              llm_kwargs=kw, meta_llm_models=[MODEL], meta_llm_kwargs=kw, novelty_llm_models=[MODEL],
                              novelty_llm_kwargs=kw, embedding_model=None, init_program_path=str(init),
                              results_dir=str(OUT / 'run' / 'results'), job_type='local',
                              **({'use_text_feedback': True} if PLUGIN != 'off' else {}))  # ShinkaEvolve's own feedback channel
        runner = ShinkaEvolveRunner(evo_config=evo, job_config=LocalJobConfig(eval_program_path=str(task / 'evaluator.py'), time='00:52:00'),
                                    db_config=DatabaseConfig(db_path=str(OUT / 'run' / 'evolution.sqlite')),
                                    max_evaluation_jobs=1, max_proposal_jobs=1, verbose=False)
        result = runner.run()
    else:
        if SEARCH == 'openevolve':  # not mapped from SkyDiscover's max_solution_length
            import skydiscover.optimize.extras.external.openevolve_backend as _oeb
            _map = _oeb._map_config

            def _map_long(*a, **k):
                oe = _map(*a, **k)
                oe.max_code_length = 200_000
                return oe
            _oeb._map_config = _map_long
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
