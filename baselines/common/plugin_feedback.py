"""Witness evidence for one evaluation inside another framework (called by the evaluator that sky_job.py writes; no model call).

usage: plugin_feedback.py MODE CARD EVALDIR SLOTS     (MODE = HS | HW; run with the eval_card.py interpreter)
Reads EVALDIR/metrics.json, EVALDIR/program and the fit leaf EVALDIR/fit/<leaf>/RESULT.json written by eval_card.py.
HS: lean.residual_diagnostics of the program. HW: HS plus, if the program defines analyze(X, y, pred, names), its output from the
Witness analysis sandbox (sr_analysis.run) on the DEV rows and this program's fitted predictions; SLOTS is a private lease folder.
Correct evaluations only. Writes EVALDIR/PLUGIN.json (written_back is set once the text is in the host's own channel) and
prints the feedback text.
"""
import ast
import importlib.util
import json
import os
import sys
from pathlib import Path

MODE, CARD, OUT, SLOTS = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]
CAP = 1500
WITNESS = Path(__file__).resolve().parents[2] / 'witness'
card = json.loads(CARD.read_text())
pid = OUT.name
rec = dict(mode=MODE, program=pid, correct=False,
           diag=dict(requested=False, parsed=False, executed=False, chars=0),
           analyze=dict(submitted=False, parsed=False, executed=False, error=None, cpu_seconds=None, chars=0),
           written_back=False, feedback='')


def save():
    (OUT / 'PLUGIN.json').write_text(json.dumps(rec, indent=1))


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


try:
    m = json.loads((OUT / 'metrics.json').read_text())
    rec['correct'] = bool(m.get('correct'))
    source = (OUT / 'program').read_text()
    if MODE == 'HW':  # submitted = analyze() whose body differs from the pre-placed empty stub (docstring + return None/pass)
        rec['analyze']['submitted'] = 'def analyze' in source
        try:
            fns = [n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == 'analyze']
            if fns:
                body = fns[-1].body
                if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], 'value', None), ast.Constant) \
                        and isinstance(body[0].value.value, str):
                    body = body[1:]
                stub = all(isinstance(b, ast.Pass) or (isinstance(b, ast.Return) and (b.value is None or (
                    isinstance(b.value, ast.Constant) and b.value.value is None))) for b in body)
                rec['analyze']['stub_only'] = stub
                rec['analyze']['submitted'] = not stub
        except SyntaxError:
            pass
    if not rec['correct']:
        save(); sys.exit(0)
    parts = []
    rec['diag']['requested'] = True
    leaves = sorted((OUT / 'fit').glob('*/RESULT.json'))
    rows = json.loads(leaves[-1].read_text()).get('raw_rows') or [] if leaves else []
    rec['diag']['parsed'] = bool(rows) and 'predictions' in rows[0]
    L = load(WITNESS / 'lean.py', 'witness_lean')
    config = {'adapter_config': card['adapter_config'], 'task_contract': card['task_contract']}
    diag = L.residual_diagnostics(config, {'eligible_for_frontier': True, 'raw_rows': rows})
    if diag is not None:
        rec['diag']['executed'] = True
        s = ('[diagnostics for program %s] ' % pid + json.dumps(diag, separators=(',', ':')))[:CAP]
        rec['diag']['chars'] = len(s)
        parts.append(s)
    if MODE == 'HW' and rec['analyze']['submitted']:
        a = rec['analyze']
        try:
            tree = ast.parse(source)
            fn = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'analyze']
            a['parsed'] = bool(fn) and len(fn[-1].args.args) == 4
            if not a['parsed']:
                a['error'] = 'no top-level analyze(X, y, pred, names) with 4 arguments'
        except SyntaxError as e:
            a['error'] = 'SyntaxError: %s' % e
        if a['parsed']:
            import numpy as np
            cfg = card['adapter_config']
            pred = np.asarray([v for r in rows for v in r['predictions']], dtype=float)
            y = np.asarray(json.loads(Path(cfg['labels']).read_bytes()), dtype=float)
            with np.load(cfg['input']) as d:
                X = np.asarray(d['X_eval'], dtype=float)
            names = card['task_contract'].get('variables', '')
            cols = [c.strip().split(':')[0] for c in names.split(';')] if names else []
            if len(cols) != X.shape[1]:
                cols = ['x%d' % i for i in range(X.shape[1])]
            sys.path.insert(0, str(WITNESS))
            import sr_analysis
            os.makedirs(SLOTS, exist_ok=True)
            res = sr_analysis.run(dict(cpus=[sorted(os.sched_getaffinity(0))[0]], resource_slots=SLOTS), OUT / 'plugin_analyze',
                                  source, cols, X, y, pred)
            a['cpu_seconds'] = res.get('cpu_seconds')
            if res.get('error'):
                a['error'] = res['error']
                body = 'error: ' + res['error']
            else:
                a['executed'] = True
                body = res.get('text') or ''
            s = '[analyze() output for program %s] ' % pid + body[:CAP]
            a['chars'] = len(s)
            parts.append(s)
    rec['feedback'] = '\n'.join(parts)
except SystemExit:
    raise
except Exception as e:  # never break the host's evaluation: record and return no feedback
    rec['helper_error'] = (type(e).__name__ + ': ' + str(e))[-800:]
save()
print(rec['feedback'])
