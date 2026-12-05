"""The equation-discovery fit of sr_worker.py with explicit paths (run with the same ML venv as the study).

usage: sr_fit.py PROGRAM INPUT_NPZ  -> prints one JSON line {"predictions": [...], ...}
The candidate's equation(*inputs, params) is fitted by BFGS from ten ones on the fitting rows and then
predicts the evaluation rows, exactly as the study's DEV evaluation does.
"""
import importlib.util
import json
import sys
import time

import numpy as np
from scipy.optimize import minimize

MAX_NPARAMS = 10
spec = importlib.util.spec_from_file_location('candidate', sys.argv[1])
candidate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(candidate)
equation = candidate.equation

with np.load(sys.argv[2], allow_pickle=False) as d:
    X_train, y_train, X_eval = d['X_train'], d['y_train'], d['X_eval']
started = time.process_time()


def columns(X):
    return [X[:, i] for i in range(X.shape[1])]


def predict(X, params):
    with np.errstate(all='ignore'):
        y = np.asarray(equation(*columns(X), params), dtype=float)
    return np.broadcast_to(y, (len(X),)) if y.ndim == 0 else y


def loss(params):
    r = predict(X_train, params) - y_train
    value = float(np.mean(r * r))
    return value if np.isfinite(value) else 1e300


result = minimize(loss, np.ones(MAX_NPARAMS), method='BFGS')
y = predict(X_eval, result.x)
if y.shape != (len(X_eval),) or not np.isfinite(y).all():
    raise ValueError('equation must return one finite value per row after fitting')
print(json.dumps({'predictions': y.tolist(), 'params': result.x.tolist(), 'fit_mse': float(result.fun),
                  'fit_cpu': time.process_time() - started}, allow_nan=False))
