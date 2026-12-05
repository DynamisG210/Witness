"""Bind per-case ALE-Bench judge scores to the harness's paired verifier (mean per-case cost, see ale_evaluator)."""
from operator import itemgetter
from statistics import mean

from research_task import TaskBinding, direct


def certify(case, row):
    if type(row['score']) is not int or type(row['raw_score']) is not int or row['raw_score'] < 0:
        raise ValueError('Invalid judged case score')
    if row['judge'] != 'ACCEPTED' and row['raw_score'] != 0:
        raise ValueError('A case that is not accepted must score 0')
    if row['score'] not in ((0, row['raw_score']) if case['all_or_nothing'] else (row['raw_score'],)):
        raise ValueError('Counted score differs from the contest rule')
    if case['maximize']:
        if row['cost'] != case['cap'] - row['score']:
            raise ValueError('Case cost differs from its judged score')
    elif row['cost'] not in ((row['score'], case['cap']) if row['judge'] == 'ACCEPTED' else (case['cap'],)):
        raise ValueError('Case cost differs from its judged score')


BINDING = TaskBinding(direct, certify, itemgetter('score'), mean)
