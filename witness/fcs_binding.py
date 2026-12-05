"""Bind per-case FrontierCS checker scores (0-100) to the harness's paired verifier: cost = cap - score."""
from operator import itemgetter
from statistics import mean

from research_task import TaskBinding, direct


def certify(case, row):
    s = row['score']
    if type(s) not in (int, float) or not 0 <= s <= 100 or row['raw_score'] != s:
        raise ValueError('Invalid judged case score')
    if abs(row['cost'] - (case['cap'] - s)) > 1e-9:
        raise ValueError('Case cost differs from its judged score')


BINDING = TaskBinding(direct, certify, itemgetter('score'), mean)
