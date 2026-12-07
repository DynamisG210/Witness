"""Write an AgentDiscover problem for one equation board: make_problem.py REPO BOARD_DIR RUN_DIR PYTHON.

PROBLEM.md carries the board's own task contract (the text the open_labnl author is given: problem,
variables, interface, objective, parameters, runtime, visibility), rephrased only for AgentDiscover's
submission loop and score; solution.py is the board's root equation; the evaluator bundle calls
ad_eval.py (the frozen DEV evaluation, hard cap of RUN_DIR/run.json eval_cap submissions)."""
import json
from pathlib import Path
import sys

repo, board, run, py = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]
card = json.loads((board / 'mech_branch.json').read_text())
c = card['task_contract']
rc = json.loads((run / 'run.json').read_text())
cap = rc['eval_cap']
if rc.get('variant', 'nodata') == 'data':
    data_note = f"""## Data (for your own analysis)

The exact DEV data the evaluator uses is in `{rc['data_dir']}/dev.npz` (read-only; load it with
`numpy.load`): `X_train`, `y_train` ({c['fit_rows']} fitting rows), `X_eval`, `y_eval` (the scored DEV rows)
and the eight scoring segments `segment_start`, `segment_n`, `segment_scale`. Columns of `X_*` are the
equation inputs in the order of the interface. The evaluator fits the parameters by BFGS from ones on
`X_train`, `y_train`, predicts `X_eval`, and `nmse_dev` is the mean over segments of MSE / `segment_scale`.
You may fit and score equations locally with Python (NumPy, SciPy) as often as you like; local runs do not
use the submission budget. `solution.py` itself must not read any file: it is evaluated in a sandbox
without the data.

"""
    data_line = 'Only the {cap} evaluated submissions count; local fits on the data above are free.'
else:
    data_note = ''
    data_line = 'You do not have the data: only the evaluator sees it.'
name = 'sr_' + board.name.replace('-', '_')
p = repo / 'problems' / name
(p / 'evaluator').mkdir(parents=True, exist_ok=True)
(p / 'solution.py').write_text(Path(card['initial_source_path']).read_text())
(p / 'PROBLEM.md').write_text(f"""# Equation discovery: {c['task']}

{c['problem']}

## Variables

{c['variables']}

## Interface

{c['interface']}

`solution.py` must define that `equation` function (NumPy only). The seed in `solution.py` is a linear
baseline.

## Objective and score

{c['objective']}

{c['parameters']}

The evaluator fits your equation on the {c['fit_rows']} training rows and reports the normalized mean
squared error on them (`nmse_dev`, lower is better) and per segment (`segment_nmse`, eight equal
segments). The score is `10 - log10(nmse_dev)`: higher is better; a submission that fails (exception,
invalid prediction, time limit) scores 0 and reports the error.

{data_note}## Runtime

{c['runtime']}

## Rules

{c['visibility']}

{data_line.format(cap=cap)} The whole run has a budget of {cap} evaluated
submissions in total (across all sessions); submissions past it are not evaluated. Each reply reports
`evaluations_left`.
""")
(p / 'problem.toml').write_text('[limits]\nwall_seconds = 300\n')
(p / 'evaluator' / 'evaluate.sh').write_text(f"""#!/bin/sh
# Frozen DEV evaluation of the board ({board}); see ad_eval.py.
exec {py} -B {run}/bin/ad_eval.py {run} "$1"
""")
print(name)
