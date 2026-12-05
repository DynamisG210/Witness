"""ShinkaEvolve evaluator for one equation-discovery board: the study's DEV objective, unchanged.

Shinka calls: evaluate.py --program_path P --results_dir D. The task config (TASK.json next to this
file) points at the board's frozen DEV panel. The fit runs in the study's ML venv (sr_fit.py), the
cost is the mean over DEV segments of MSE / segment variance, and combined_score = -log10(cost).
"""
import argparse
import json
import math
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
TASK = json.loads((HERE / 'TASK.json').read_text())


def main(program_path, results_dir):
    out = Path(results_dir)
    out.mkdir(parents=True, exist_ok=True)
    metrics, correct, error = {'combined_score': -100.0, 'public': {}, 'private': {}}, False, ''
    try:
        proc = subprocess.run([TASK['python'], '-B', str(HERE / 'sr_fit.py'), program_path, TASK['input']],
                              capture_output=True, text=True, timeout=60)
        if proc.returncode:
            raise ValueError('fit failed: ' + proc.stderr[-800:])
        pred = json.loads(proc.stdout.splitlines()[-1])['predictions']
        cases = json.loads(Path(TASK['data_path']).read_text())
        costs = []
        for case in cases:
            pp = pred[case['start']:case['start'] + case['n']]
            yy = case['labels']
            costs.append(sum((a - b) ** 2 for a, b in zip(pp, yy)) / len(yy) / case['scale'])
        nmse = sum(costs) / len(costs)
        if not math.isfinite(nmse) or nmse <= 0:
            raise ValueError('non-finite or zero error')
        metrics = {'combined_score': -math.log10(nmse), 'public': {'dev_nmse': nmse}, 'private': {}}
        correct = True
    except subprocess.TimeoutExpired:
        error = 'fit exceeded 60 s'
    except Exception as exc:  # any failure is a failed measurement, reported to the search
        error = str(exc)[-1000:]
    (out / 'correct.json').write_text(json.dumps({'correct': correct, 'error': error}))
    (out / 'metrics.json').write_text(json.dumps(metrics))
    print('combined_score', metrics['combined_score'], 'error', error[:200])


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--program_path', required=True)
    ap.add_argument('--results_dir', required=True)
    a = ap.parse_args()
    main(a.program_path, a.results_dir)
