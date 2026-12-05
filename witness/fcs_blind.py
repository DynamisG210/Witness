"""Sealed blind for FrontierCS boards: judge each delivered program once on the problem's held-out
(even-numbered) test cases with the same local FrontierCS judge; score = mean per-case checker score (0-100).

usage: fcs_blind.py lock RUN          (study arms: delivery/LOCK.json of each board)
       fcs_blind.py evox RUN_DIR ...  (external runs: SUMMARY.json with best_program and card)
"""
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent


def read(p):
    return json.loads(Path(p).read_bytes())


def blind_cfg(card_path):
    card = read(card_path)
    pair = read(Path(card_path).parent / 'PAIR.json')
    sys.path.insert(0, str(Path(card['adapter_module']).parent))
    import fcs_evaluator as ev
    cfg = dict(card['adapter_config'])
    t = pair['test']
    cfg.update(judge_pid=t['judge_pid'], data_path=t['data_path'], data_sha256=t['data_sha256'], input=t['data_path'],
               context_id=ev.h(ev.canonical([pair['problem'], 'blind', t['data_sha256']])))
    cfg['wall_seconds'] = int(cfg['wall_seconds'] * 1.5)
    return ev, cfg


def score(ev, cfg, cpp, out):
    r = ev.Adapter(cfg, out).evaluate(ev.wrap(cpp))
    if r['fitness'] is None:
        return dict(score=0.0, failure=r['error'])
    return dict(score=cfg['score_cap'] - r['fitness'], cases=len(r['raw_rows']),
                zero_cases=sum(x['score'] == 0 for x in r['raw_rows']))


if __name__ == '__main__':
    mode, paths = sys.argv[1], [Path(p) for p in sys.argv[2:]]
    if mode == 'lock':
        run = paths[0]
        freeze = read(run / 'FREEZE.json')
        for board in freeze['boards']:
            out = run / board / 'delivery'
            if (out / 'BLIND.json').exists():
                continue
            locked = read(out / 'LOCK.json')
            ev, cfg = blind_cfg(Path(freeze['original']) / 'run' / board / 'mech_branch.json')
            recs = {}
            for arm, e in locked['arms'].items():
                if arm == 'root':
                    continue
                src = (out / (e['source'] + '.py')).read_text()
                recs[arm] = score(ev, cfg, ev.unwrap(src), out / ('blind-' + arm))
                print(board, arm, recs[arm], flush=True)
            (out / 'BLIND.json').write_text(json.dumps(recs, indent=1))
    else:
        for d in paths:
            if (d / 'BLIND.json').exists():
                continue
            s = read(d / 'SUMMARY.json')
            ev, cfg = blind_cfg(s['card'])
            cpp = Path(s['best_program']).read_text().replace('// EVOLVE-BLOCK-START', '').replace('// EVOLVE-BLOCK-END', '')
            rec = score(ev, cfg, cpp, d / 'blind')
            rec['program_sha256'] = hashlib.sha256(cpp.encode()).hexdigest()
            (d / 'BLIND.json').write_text(json.dumps(rec, indent=1))
            print(d.name, rec, flush=True)
