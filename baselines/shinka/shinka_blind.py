"""Sealed blind for ShinkaEvolve deliveries, with the study's own blind pipelines.

sr:  refit the delivered equation on the board's sealed TEST panel with the study's sr_evaluator
     (same sandbox, same deterministic BFGS) -> in-domain and out-of-domain NMSE.
ale: the toolkit's private evaluation of the delivered C++ program (ale_blind.session_for) -> rank, performance.

usage: shinka_blind.py sr|ale RUN_DIR [RUN_DIR ...]   (each RUN_DIR holds SUMMARY.json from a baseline run;
       ../common/blind.py picks sr or ale from the card)
"""
import hashlib
import json
import os
from pathlib import Path
import sys

STUDY = Path(__file__).resolve().parents[2] / 'witness'


def blind_sr(run):
    summary = json.loads((run / 'SUMMARY.json').read_text())
    card = json.loads(Path(summary['card']).read_text())
    board = Path(summary['card']).parent
    sys.path.insert(0, str(Path(card['adapter_module']).parent))
    from sr_evaluator import Adapter, canonical, h
    meta = json.loads((board / 'PAIR.json').read_text())
    cfg = dict(card['adapter_config'])
    cfg.update(meta['test'])
    cfg['cpus'] = [int(c) for c in os.environ.get('WITNESS_BLIND_CPUS', '0').split(',')]  # cores leased to the blind refit
    cfg['context_id'] = h(canonical([board.name, 'blind', cfg['input_sha256']]))
    source = Path(summary['best_program']).read_text()
    out = run / 'blind'
    result = Adapter(cfg, out).evaluate(source)
    record = dict(board=board.name, evidence=result['evidence_kind'], failure=result['error'])
    if result['evidence_kind'] == 'FULL_PROGRAM':
        cases = json.loads(Path(cfg['data_path']).read_bytes())
        costs = {c['case']: r['cost'] for c, r in zip(cases, result['raw_rows'])}
        record.update(nmse_id=costs['id'], nmse_ood=costs.get('ood'))
    return record


def blind_ale(run):
    sys.path.insert(0, str(STUDY))
    from ale_blind import session_for, unwrap  # noqa: F401
    summary = json.loads((run / 'SUMMARY.json').read_text())
    card = json.loads(Path(summary['card']).read_text())
    cfg = card['adapter_config']
    original = Path(summary['card']).parents[2]
    session = session_for(cfg['problem_id'], original / 'problems' / cfg['problem_id'])
    code = Path(summary['best_program']).read_text()
    result, rank, performance = session.private_eval(code, code_language='cpp20')
    session.close()
    judges = {}
    for c in result.case_results:
        judges[c.judge_result.value] = judges.get(c.judge_result.value, 0) + 1
    return dict(board=Path(summary['card']).parent.name, problem=cfg['problem_id'], rank=rank, performance=performance,
                overall_absolute_score=result.overall_absolute_score, cases=len(result.case_results), judges=judges,
                program_sha256=hashlib.sha256(code.encode()).hexdigest())


if __name__ == '__main__':
    kind, runs = sys.argv[1], [Path(p) for p in sys.argv[2:]]
    for run in runs:
        if (run / 'BLIND.json').exists() or not (run / 'SUMMARY.json').exists():
            continue
        summary = json.loads((run / 'SUMMARY.json').read_text())
        if not summary.get('best_program'):
            (run / 'BLIND.json').write_text(json.dumps(dict(failure='no correct program')))
            continue
        rec = blind_sr(run) if kind == 'sr' else blind_ale(run)
        (run / 'BLIND.json').write_text(json.dumps(rec, indent=1))
        print(run.name, rec, flush=True)
