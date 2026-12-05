"""Bind per-segment equation predictions to the harness's paired verifier (normalized squared error)."""
from operator import itemgetter
from statistics import mean

from research_task import TaskBinding, direct


def certify(case, row):
    y, p = case['labels'], row['predictions']
    if len(p) != case['n'] or len(y) != case['n']:
        raise ValueError('Segment size differs')
    cost = sum((a - b) ** 2 for a, b in zip(p, y)) / len(y) / case['scale']
    if not abs(cost - row['cost']) <= 1e-9 * max(1.0, abs(cost)):
        raise ValueError('Independently recomputed normalized error differs')


BINDING = TaskBinding(direct, certify, itemgetter('predictions'), mean)
