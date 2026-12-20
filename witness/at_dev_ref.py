"""Official reference solver times on the DEV instances (seeds 42..61), 10 runs each, minimum. usage: at_dev_ref.py CORE[,CORE] [TASK...]
Writes WITNESS_ALGOTUNE/DEV_REF.json once; DEV evaluations later use 3 runs (AlgoTune: 2 for development, 10 for the reference and the test)."""
import json, sys, time
from concurrent.futures import ThreadPoolExecutor
import at_lib
H = at_lib.B; OUT = H / 'DEV_REF.json'; assert not OUT.exists()
cores = [int(c) for c in sys.argv[1].split(',')]; P = [p for p in json.loads((H / 'SELECTION.json').read_text())['probe'] if len(sys.argv) < 3 or p['task'] in sys.argv[2:]]
seeds = list(range(42, 62))
def one(p):
    import os
    c, fd = at_lib.take(cores)
    try: r = at_lib.run(c, p['task'], p['n'], seeds, 10)
    finally: os.close(fd)
    bad = [x for x in r['cases'] if x['judge'] != 'ACCEPTED']
    assert r['status'] == 'ok' and not bad and len(r['cases']) == len(seeds), (p['task'], r['error'], bad[:2], r['stderr'][-600:])
    ms = [x['ms'] for x in r['cases']]; spread = [sorted(x['all_ms'])[len(x['all_ms']) // 2] / x['ms'] for x in r['cases']]
    print(p['task'], 'mean %.1f ms (published %.1f), min %.1f max %.1f, median/min of runs: mean %.3f worst %.3f, took %.0f s, core %d' % (sum(ms) / len(ms), p['published_reference_ms'], min(ms), max(ms), sum(spread) / len(spread), max(spread), r['seconds'], c), flush=True)
    return p['task'], dict(n=p['n'], seeds=seeds, ref_ms=ms, all_ms=[x['all_ms'] for x in r['cases']], core=c)
with ThreadPoolExecutor(len(cores)) as ex: T = dict(ex.map(one, P))
OUT.write_text(json.dumps(dict(made=time.strftime('%FT%TZ', time.gmtime()), runs=3, ref_runs=10, tasks=T), indent=1))
