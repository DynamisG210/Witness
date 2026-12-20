"""Sealed blind for any external-baseline run whose SUMMARY.json names the board card and the delivered program
(sky_job.py, coral/run_coral.py, shinka/run_shinka.py). Dispatches on the card's task and uses the same blind
pipelines as Witness (see shinka/shinka_blind.py): equations are refit on the board's sealed TEST panel; ALE
programs go through the toolkit's private evaluation. Run it with an interpreter that has the corresponding
evaluator's dependencies (ale_bench for ALE boards). AlgoTune programs are timed together, not one run at a time: use
witness/at_blind.py for them.

usage: blind.py RUN_DIR [RUN_DIR ...]   -> RUN_DIR/BLIND.json
"""
import importlib.util
import json
from pathlib import Path
import sys

_spec = importlib.util.spec_from_file_location('shinka_blind', Path(__file__).resolve().parents[1] / 'shinka' / 'shinka_blind.py')
sb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sb)

if __name__ == '__main__':
    for run in (Path(p) for p in sys.argv[1:]):
        if (run / 'BLIND.json').exists() or not (run / 'SUMMARY.json').exists():
            continue
        summary = json.loads((run / 'SUMMARY.json').read_text())
        if not summary.get('best_program'):
            (run / 'BLIND.json').write_text(json.dumps(dict(failure='no correct DEV program')))
            continue
        card = json.loads(Path(summary['card']).read_text())
        if card['task_contract'].get('task', '').startswith('AlgoTune: '):
            print(run.name, 'AlgoTune board: score it with witness/at_blind.py', flush=True)
            continue
        rec = sb.blind_ale(run) if card['adapter_config'].get('task') == 'ale' else sb.blind_sr(run)
        (run / 'BLIND.json').write_text(json.dumps(rec, indent=1))
        print(run.name, json.dumps(rec), flush=True)
