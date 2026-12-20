"""One DEV evaluation of a candidate program with a Witness board's own frozen adapter (the evaluator every arm uses).
usage: eval_card.py CARD PROGRAM OUTDIR    -> OUTDIR/metrics.json {combined_score, correct, error, public}
ALE: combined_score = mean DEV score (maximize) or −mean (minimize), 0 for incorrect (any case not accepted under
all-or-nothing, or compile error). AlgoTune: the same, with per-case scores and times in public. SR: combined_score = −log10(DEV NMSE), −100 for a failed fit.
"""
import importlib.util
import json
import math
import os
import sys
from pathlib import Path

card = json.loads(Path(sys.argv[1]).read_text())
source = Path(sys.argv[2]).read_text()
out = Path(sys.argv[3])
spec = importlib.util.spec_from_file_location('card_adapter', card['adapter_module'])
ev = importlib.util.module_from_spec(spec)
sys.path.insert(0, str(Path(card['adapter_module']).parent))
spec.loader.exec_module(ev)
cfg = dict(card['adapter_config'])
ale = cfg.get('task') == 'ale'
algotune = card['task_contract'].get('task', '').startswith('AlgoTune: ')
if cfg.get('cpus'):  # the card's cores belong to the Witness lane it was prepared on: use this job's own lane instead
    mine = sorted(os.sched_getaffinity(0))
    cfg['cpus'] = mine[:len(cfg['cpus'])]
rec = dict(correct=False, error='', public={})
try:
    if ale:
        result = ev.Adapter(cfg, out / 'judge').evaluate(ev.wrap(source))
        rows = result.get('raw_rows') or []
        if result.get('fitness') is None:
            rec.update(combined_score=0.0, error=result.get('error') or 'failed')
        else:
            mean = cfg['score_cap'] - result['fitness'] if cfg['maximize'] else result['fitness']
            bad = {}
            for r in rows:
                if r['judge'] != 'ACCEPTED':
                    bad[r['judge']] = bad.get(r['judge'], 0) + 1
            correct = not (bad and cfg['all_or_nothing'])
            public = dict(mean_score=mean, not_accepted=bad)
            if algotune:
                public.update(case_scores=[r['raw_score'] for r in rows], case_seconds=[r['time'] for r in rows],
                              evaluator_error=[r['message'] for r in rows if r['judge'] != 'ACCEPTED'][:1])
            else:
                public['max_seconds'] = max(r['time'] for r in rows)
            rec.update(combined_score=(mean if cfg['maximize'] else -mean) if correct else 0.0, correct=correct, public=public,
                       error='' if correct else 'not accepted on some DEV cases: %s (%s scores 0)' % (
                           bad, 'the program then has no speedup and' if algotune else 'the contest then'))
        rec['infra'] = bool(rec['error']) and rec['error'].startswith(('judge did not finish', 'judge worker exit', 'judge returned'))
    else:
        result = ev.Adapter(cfg, out / 'fit').evaluate(source)
        fit = result.get('fitness')
        if fit is None or not math.isfinite(fit) or fit <= 0:
            rec.update(combined_score=-100.0, error=(result.get('error') or 'non-finite or zero error')[-1000:])
        else:
            rec.update(combined_score=-math.log10(fit), correct=True, public=dict(dev_nmse=fit))
except Exception as e:  # a crash of the evaluation is a failed measurement
    rec.update(combined_score=0.0 if ale else -100.0, error=(type(e).__name__ + ': ' + str(e))[-1000:], infra=True)
(out / 'metrics.json').write_text(json.dumps(rec))
print(json.dumps(rec)[:300])
