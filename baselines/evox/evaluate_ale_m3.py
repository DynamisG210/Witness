"""EvoX + the study's full three measurement layers on one ALE-Bench Lite board (combination experiment).

Layer 1 as in evaluate_ale_m.py. Layers 2-3 ride inside the candidate, since EvoX's generator returns only
the program: a trailing C++ comment block /* ANALYZE ... */ may hold a Python analyze(cases) function (and a
line "PURPOSE: ..."); the system runs it in the study's sandbox (ale_analysis.py) on this candidate's DEV
inputs, outputs and scores and returns what it prints, plus a notebook of earlier analyses of this run
(purpose and first 300 characters, last four), in the candidate's feedback.
Layer-1 docstring follows.

Same DEV objective and judge as evaluate_ale.py; in addition the public metrics carry the study's
per-case measurement of the evaluated program (open_alelab layer 1): for each case [index, first input
line, judged score, seconds, judge result when not accepted], the judge's messages, the correlation of
the score with each number on the first input line, and the end of the program's standard error.
EvoX injects these into the next prompt as the candidate's feedback.
"""
import argparse
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
TASK = json.loads((HERE / 'TASK.json').read_text())
sys.path.insert(0, TASK['study'])
import ale_evaluator  # noqa: E402
sys.path.insert(0, TASK['dev'])
import ale_analysis  # noqa: E402
import re


def corr(a, b):
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    va = sum((x - ma) ** 2 for x in a); vb = sum((y - mb) ** 2 for y in b)
    if va <= 0 or vb <= 0:
        return None
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / math.sqrt(va * vb)


def diagnostics(rows):
    cases = [[k, r['header'], r['raw_score'], r['time']] + ([r['judge']] if r['judge'] != 'ACCEPTED' else []) for k, r in enumerate(rows)]
    scores = [float(r['raw_score']) for r in rows]
    nums = []
    for r in rows:
        v = []
        for t in r['header'].split():
            try:
                v.append(float(t))
            except ValueError:
                v.append(None)
        nums.append(v)
    cor = []
    for j in range(min(len(v) for v in nums)):
        col = [v[j] for v in nums]
        if None in col or len(set(col)) < 2:
            continue
        c = corr(col, scores)
        if c is not None:
            cor.append([j, round(c, 3)])
    msgs, tails = {}, {}
    for k, r in enumerate(rows):
        if r['judge'] != 'ACCEPTED':
            msgs.setdefault((r['judge'], (r.get('message') or '').strip()[-160:]), []).append(k)
        t = (r.get('stderr') or '').strip()[-100:]
        if t:
            tails.setdefault(t, []).append(k)
    out = dict(cases=cases, score_vs_first_line_number=cor)
    if msgs:
        out['judge_messages'] = [[ks if len(ks) > 1 else ks[0], j, t] for (j, t), ks in msgs.items()]
    if tails:
        out['stderr_end'] = [[ks if len(ks) > 1 else ks[0], t] for t, ks in tails.items()]
    return out


def analysis(program, out, cfg, rows):
    """Run the candidate's own analyze(cases), if it carries one; keep the run's notebook."""
    blocks = re.findall(r'/\*\s*ANALYZE(.*?)\*/', program, re.S)
    book_path = HERE / 'NOTEBOOK.json'
    book = json.loads(book_path.read_text()) if book_path.exists() else []
    res = {}
    if blocks:
        body = blocks[-1]
        m = re.search(r'^\s*PURPOSE:\s*(.+)$', body, re.M)
        purpose = m.group(1).strip()[:160] if m else None
        import textwrap
        source = textwrap.dedent(re.sub(r'^\s*PURPOSE:.*$', '', body, flags=re.M)).strip('\n') + '\n'
        leaves = sorted((out / 'judge').glob('????-*'))
        try:
            cases = ale_analysis.cases_of(cfg['data_path'], leaves[0], rows)
            r = ale_analysis.run(dict(cfg, cpus=[TASK['cpu']]), out / 'analysis', source, cases)
        except Exception as exc:  # a failed analysis never fails the candidate
            r = dict(text=None, error=type(exc).__name__ + ': ' + str(exc)[:300])
        text = r.get('text') or ('error: ' + str(r.get('error')))
        res['analysis_output'] = text[:1500]
        book.append(dict(n=len(book) + 1, purpose=purpose, output=text[:300]))
        book_path.write_text(json.dumps(book))
    if book:
        res['analysis_notebook'] = book[-4:]
    return res


def main(program_path, results_dir):
    out = Path(results_dir)
    out.mkdir(parents=True, exist_ok=True)
    cfg = TASK['adapter_config']
    result = ale_evaluator.Adapter(cfg, out / 'judge').evaluate(ale_evaluator.wrap(Path(program_path).read_text()))
    rows = result['raw_rows']
    if result['fitness'] is None:
        metrics, correct, error = {'combined_score': 0.0, 'public': {}, 'private': {}}, False, result['error'] or 'failed'
    else:
        mean = cfg['score_cap'] - result['fitness'] if cfg['maximize'] else result['fitness']
        bad = {}
        for r in rows:
            if r['judge'] != 'ACCEPTED':
                bad[r['judge']] = bad.get(r['judge'], 0) + 1
        metrics = {'combined_score': mean if cfg['maximize'] else -mean,
                   'public': {'mean_score': mean, 'not_accepted': bad, 'max_seconds': max(r['time'] for r in rows),
                              'case_diagnostics': diagnostics(rows)},
                   'private': {}}
        lab = analysis(Path(program_path).read_text(), out, cfg, rows)
        if lab:
            metrics['public'].update(lab)
        correct = not (bad and cfg['all_or_nothing'])
        error = '' if correct else 'not accepted on some DEV cases: %s (the contest then scores 0)' % bad
    (out / 'correct.json').write_text(json.dumps({'correct': correct, 'error': error}))
    (out / 'metrics.json').write_text(json.dumps(metrics))
    print('combined_score', metrics['combined_score'], 'error', (error or '')[:200])


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--program_path', required=True)
    ap.add_argument('--results_dir', required=True)
    a = ap.parse_args()
    main(a.program_path, a.results_dir)
