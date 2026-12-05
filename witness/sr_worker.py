"""Equation-discovery worker. Only this process imports candidate code; no evaluation targets enter it.

The candidate defines equation(*inputs, params). As in LLM-SR, the system fits the ten parameters by
BFGS from ones on the fitting rows, then predicts the evaluation rows.
"""
import json
import time

import numpy as np
from scipy.optimize import minimize

from candidate import equation

MAX_NPARAMS = 10

with np.load('/input.npz', allow_pickle=False) as d:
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
