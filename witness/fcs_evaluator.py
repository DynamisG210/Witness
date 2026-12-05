"""FrontierCS algorithmic track: judge one C++ program on a board's frozen DEV cases with the official judge.

The judge is FrontierCS's own server (go-judge + the problem's testlib checker, its time and memory limits),
running locally; DEV is a copy of the problem holding only its odd-numbered test cases (d<id>), the blind
the even-numbered ones (b<id>). Per-case score = the checker's bounded score ratio x 100 (the FrontierCS
score is their mean); a case whose run fails or whose output the checker rejects scores 0. Cost = cap - score
(maximize), as for ALE boards, so every module that handles ALE rows (task 'ale') handles these too.
The candidate is carried as CPP = '<program>' through the native admission, like the ALE boards.
"""
import ast
import hashlib
import json
from pathlib import Path
import time
import urllib.request
import uuid
from statistics import mean

JUDGE = 'http://127.0.0.1:8081'


def h(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def wrap(cpp):
    return 'CPP = ' + repr(cpp) + '\n'


def unwrap(source):
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise ValueError('candidate is not a carried C++ program') from exc
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id == 'CPP'):
            value = ast.literal_eval(node.value)
            if isinstance(value, str) and value.strip():
                return value
    raise ValueError('candidate carries no C++ program')


def judge(pid, code, timeout):
    """Submit to the local FrontierCS judge and wait for the per-case result."""
    boundary = uuid.uuid4().hex
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="pid"\r\n\r\n{pid}\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="lang"\r\n\r\ncpp\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="code"; filename="solution.cpp"\r\n'
            f'Content-Type: text/plain\r\n\r\n').encode() + code.encode() + f'\r\n--{boundary}--\r\n'.encode()
    req = urllib.request.Request(JUDGE + '/submit', data=body, method='POST',
                                 headers={'Content-Type': 'multipart/form-data; boundary=' + boundary})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    sid = json.loads(opener.open(req, timeout=60).read())['sid']
    start = time.time()
    while time.time() - start < timeout:
        try:
            r = json.loads(opener.open(JUDGE + '/result/' + str(sid), timeout=30).read())
            if r.get('status') in ('done', 'error'):
                return r
        except Exception:  # not ready yet (404) or a transient error
            pass
        time.sleep(1.0)
    raise ValueError('judge did not finish within %d s' % timeout)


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
            cpp = unwrap(source)
            (leaf / 'candidate.cpp').write_text(cpp)
            r = judge(cfg['judge_pid'], cpp, cfg['wall_seconds'])
            if r.get('status') == 'error':
                raise ValueError('judge error: ' + str(r.get('error'))[:900])
            judged = r['cases']
            if len(judged) != len(self.cases):
                raise ValueError('judge returned %d of %d cases' % (len(judged), len(self.cases)))
            if all(j.get('status') == 'Compile Error' or 'compil' in str(j.get('msg', '')).lower()[:200] and not j.get('ok')
                   for j in judged) and not any(j.get('ok') for j in judged):
                raise ValueError('Compilation or run failure on every case: ' + str(judged[0].get('msg', ''))[:900])
            outputs = []
            for case, j in zip(self.cases, judged):
                ratio = max(0.0, min(1.0, float(j.get('scoreRatio') or 0.0)))
                score = round(100.0 * ratio, 6)
                ran = j.get('ok') or ratio > 0
                rows.append(dict(case_sha256=h(json.dumps(case, sort_keys=True).encode()), valid=True, score=score,
                                 raw_score=score, cost=cfg['score_cap'] - score,
                                 judge='ACCEPTED' if ran else str(j.get('status') or 'Wrong Answer'),
                                 time=round(float(j.get('time') or 0) / 1e9 if float(j.get('time') or 0) > 1000 else float(j.get('time') or 0), 3),
                                 header=case['header'], stderr='', message=str(j.get('msg') or '')[-240:]))
                outputs.append(dict(output=str(j.get('output') or '')[:200_000], stderr='', message=str(j.get('msg') or '')[-2000:]))
            (leaf / 'OUTPUTS.json').write_text(json.dumps(outputs))
            (leaf / 'JUDGE.json').write_text(json.dumps(dict(score=r.get('score'), scoreUnbounded=r.get('scoreUnbounded'))))
        except (ValueError, OSError, KeyError, TypeError) as exc:
            error, rows = str(exc)[:1500], []
        elapsed = time.monotonic() - start
        cost = dict(api_calls=0, input_tokens=0, output_tokens=0, gpu_seconds=0, cpu_seconds=time.process_time() - own)
        result = dict(source_sha256=sid, context_id=cfg['context_id'], data_sha256=cfg['data_sha256'], protocol_sha256=h(canonical(cfg)),
                      minimize=True, evidence_kind='FAILURE' if error else 'FULL_PROGRAM', error=error,
                      error_type='WorkerFailure' if error else None, fatal_error=False, raw_rows=rows if not error else [],
                      fitness=None if error else mean(r['cost'] for r in rows), cost=cost,
                      adapter_cumulative_cpu=self.cumulative, remote_original_cost={'cpu_seconds': 0.0},
                      receipt=dict(cpu_seconds=0.0, wall_seconds=elapsed, returncode=0,
                                   native_exit=dict(exit_code=0, worker_cpu_seconds=0.0, wall_timeout=False)),
                      transport=dict(local_ssh_child_cpu_seconds=0, remote_helper_cpu_seconds=0,
                                     remote_entry={'additional_cpu_seconds': 0}, wall_seconds=elapsed, unresolved=False))
        (leaf / 'RESULT.json').write_bytes(canonical(result))
        return result


def factory(config, out):
    return Adapter(config, out)
