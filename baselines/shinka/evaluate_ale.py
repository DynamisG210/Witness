"""ShinkaEvolve evaluator for one ALE-Bench Lite board: the study's DEV objective, unchanged.

Uses the study's own judge adapter (ale_evaluator.Adapter from the board's frozen ORIGINAL) on the 32
DEV cases with the contest's scoring rule. combined_score = mean DEV score under that rule; a program
that does not compile, or that is not accepted on some case of an all-or-nothing contest, is incorrect.
"""
import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
TASK = json.loads((HERE / 'TASK.json').read_text())
sys.path.insert(0, TASK['study'])
import importlib  # noqa: E402
ale_evaluator = importlib.import_module(TASK.get('module', 'ale_evaluator'))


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
                   'public': {'mean_score': mean, 'not_accepted': bad, 'max_seconds': max(r['time'] for r in rows)},
                   'private': {}}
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
