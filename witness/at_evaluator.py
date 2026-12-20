"""AlgoTune board adapter: one DEV case = one official training instance of the task.

The candidate is a Python program (class Solver with solve) carried as CPP = '<program>' (the same carrier as the ALE boards). The judge service (at_judge.py) times it on the DEV instances on one exclusive core and checks every answer with
the task's own is_solution. Case score = round(1000 x reference time / program time). As in AlgoTune, a program with any case
that is not accepted has no speedup: every case then counts 0. Cost = cap - score, as for ALE boards."""
import ast
import hashlib
import json
from pathlib import Path
import time
import urllib.request
from statistics import mean


def h(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def wrap(code):
    return 'CPP = ' + repr(code) + '\n'


def unwrap(source):
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise ValueError('candidate is not a carried program') from exc
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id == 'CPP'):
            value = ast.literal_eval(node.value)
            if isinstance(value, str) and value.strip():
                return value
    raise ValueError('candidate carries no program')


def judge(url, task, code, cases, timeout):
    req = urllib.request.Request(url, data=json.dumps(dict(task=task, code=code, cases=cases)).encode(),
                                 headers={'Content-Type': 'application/json'})
    return json.loads(urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=timeout).read())


class Adapter:
    def __init__(self, config, out):
        self.cfg, self.out = config, Path(out)
        self.out.mkdir(parents=True, exist_ok=False)
        self.index = 0
        self.cumulative = 0
        raw = Path(config['data_path']).read_bytes()
        if h(raw) != config['data_sha256']:
            raise ValueError('Frozen DEV cases changed')
        self.cases = json.loads(raw)

    def evaluate(self, source):
        cfg = self.cfg
        sid = h(source.encode())
        leaf = self.out / f'{self.index:04d}-{sid[:12]}'
        self.index += 1
        leaf.mkdir()
        start, own = time.monotonic(), time.process_time()
        rows, error = [], None
        try:
            code = unwrap(source)
            (leaf / 'program.py').write_text(code)
            try:
                r = judge(cfg['judge_url'], cfg['problem_id'], code, [c['index'] for c in self.cases], cfg['wall_seconds'])
            except Exception as exc:  # the judge service, not the program
                raise ValueError('judge did not finish: %r' % (exc,))
            (leaf / 'JUDGE.json').write_text(json.dumps(r))
            if r.get('status') != 'ok':
                raise ValueError('the program failed: ' + str(r.get('error'))[:1200])
            if len(r['cases']) != len(self.cases):
                raise ValueError('judge returned %d of %d cases' % (len(r['cases']), len(self.cases)))
            counted = not (cfg['all_or_nothing'] and any(c['judge'] != 'ACCEPTED' for c in r['cases']))
            for case, c in zip(self.cases, r['cases']):
                raw = int(round(1000 * c['speedup'])) if c['judge'] == 'ACCEPTED' else 0
                score = raw if counted else 0
                rows.append(dict(case_sha256=h(json.dumps(case, sort_keys=True).encode()), valid=True, score=score, raw_score=raw,
                                 cost=cfg['score_cap'] - score, judge=c['judge'], time=round((c['ms'] or 0) / 1000, 6),
                                 header=case['header'], stderr='', message=(c.get('message') or '')[:240]))
            (leaf / 'OUTPUTS.json').write_text(json.dumps([dict(output='', stderr='', message=c.get('message') or '') for c in r['cases']]))
        except (ValueError, OSError, KeyError, TypeError) as exc:
            error, rows = str(exc)[:1500], []
        elapsed = time.monotonic() - start
        cost = dict(api_calls=0, input_tokens=0, output_tokens=0, gpu_seconds=0, cpu_seconds=time.process_time() - own)
        result = dict(source_sha256=sid, context_id=cfg['context_id'], data_sha256=cfg['data_sha256'], protocol_sha256=h(canonical(cfg)),
                      minimize=True, evidence_kind='FAILURE' if error else 'FULL_PROGRAM', error=error,
                      error_type='WorkerFailure' if error else None, fatal_error=False, raw_rows=rows if not error else [],
                      fitness=None if error else mean(x['cost'] for x in rows), cost=cost,
                      adapter_cumulative_cpu=self.cumulative, remote_original_cost={'cpu_seconds': 0.0},
                      receipt=dict(cpu_seconds=0.0, wall_seconds=elapsed, returncode=0,
                                   native_exit=dict(exit_code=0, worker_cpu_seconds=0.0, wall_timeout=False)),
                      transport=dict(local_ssh_child_cpu_seconds=0, remote_helper_cpu_seconds=0,
                                     remote_entry={'additional_cpu_seconds': 0}, wall_seconds=elapsed, unresolved=False))
        (leaf / 'RESULT.json').write_bytes(canonical(result))
        return result


def factory(config, out):
    return Adapter(config, out)
