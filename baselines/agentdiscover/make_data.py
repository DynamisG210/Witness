"""DEV data for the "data" variant: make_data.py BOARD_DIR OUT_DIR (run as root with the SR venv python).

Writes OUT_DIR/dev.npz with exactly what the frozen DEV evaluation uses and nothing else (no blind/test
rows): X_train, y_train (the fitting rows), X_eval, y_eval (the scored DEV rows, = labels.json) and the
eight scoring segments (segment_start, segment_n, segment_scale; cost = mean over segments of
MSE / scale). Every input file is checked against the board's PAIR.json dev sha256 first."""
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

board, out = Path(sys.argv[1]), Path(sys.argv[2])
dev = json.loads((board / 'PAIR.json').read_text())['dev']
for k in ('data_path', 'input', 'labels'):
    sha = {'data_path': 'data_sha256'}.get(k, k + '_sha256')
    assert hashlib.sha256(Path(dev[k]).read_bytes()).hexdigest() == dev[sha], k
cases = json.loads(Path(dev['data_path']).read_bytes())
labels = json.loads(Path(dev['labels']).read_bytes())
for c in cases:
    assert c['labels'] == labels[c['start']:c['start'] + c['n']]
with np.load(dev['input'], allow_pickle=False) as d:
    X_train, y_train, X_eval = d['X_train'], d['y_train'], d['X_eval']
y_eval = np.asarray(labels, dtype=float)
assert len(y_eval) == len(X_eval) == sum(c['n'] for c in cases)
out.mkdir(parents=True, exist_ok=True)
np.savez(out / 'dev.npz', X_train=X_train, y_train=y_train, X_eval=X_eval, y_eval=y_eval,
         segment_start=np.array([c['start'] for c in cases]), segment_n=np.array([c['n'] for c in cases]),
         segment_scale=np.array([c['scale'] for c in cases], dtype=float))
print(json.dumps(dict(rows_train=len(X_train), rows_eval=len(X_eval), columns=X_train.shape[1], segments=len(cases))))
