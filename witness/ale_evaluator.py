"""ALE-Bench Lite: compile and judge one C++20 program on the frozen DEV cases with the official toolkit.

The author writes C++; the native admission checks candidate sources as Python, so the system carries
the program as one string literal (CPP = '...') and unwraps it here. Each DEV case is an input made by
the contest's own generator from a seed outside the hidden system-test seeds, and runs in the
toolkit's judge container with the contest's time and memory limits (ale_worker.py, in the toolkit
venv). Scores follow the contest's own system-test rule: a case that is not accepted scores 0, and on
contests that count a submission only when every case is accepted (all_or_nothing) any such case
makes every case score 0. On maximize problems the per-case cost is the score deficit from a fixed cap
above any attainable score (cap - score), which keeps the native positive-cost root normalization
valid while preserving the mean score exactly; on minimize problems it is the score itself, and a case
that is not accepted (or not counted) costs the cap. A program that does not compile is a failed
measurement.
"""
import ast
import hashlib
import json
import os
from pathlib import Path
import resource
import subprocess
import time
from statistics import mean

HERE = Path(__file__).resolve().parent
ALE_PY = os.environ.get('WITNESS_ALE_PYTHON', 'python3')  # interpreter with ale_bench installed


def h(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def wrap(cpp):
    return 'CPP = ' + repr(cpp) + '\n'


def unwrap(source):
    """The C++ program carried by a candidate source, or ValueError."""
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
        before = resource.getrusage(resource.RUSAGE_CHILDREN)
        rows, error, returncode, timeout = [], None, None, False
        try:
            cpp = unwrap(source)
            (leaf / 'candidate.cpp').write_text(cpp)
            env = {k: v for k, v in os.environ.items() if k not in ('PYTHONPATH', 'PYTHONHOME', 'PYTHONSTARTUP')}
            env.update(PYTHONNOUSERSITE='1', PYTHONDONTWRITEBYTECODE='1')
            args = [ALE_PY, '-B', str(HERE / 'ale_worker.py'), cfg['problem_id'], cfg['problem_type'], cfg['tool_dir'],
                    cfg['data_path'], str(leaf / 'candidate.cpp'), str(cfg['time_limit']), str(cfg['memory_limit']),
                    str(cfg['workers']), str(leaf / 'JUDGE.json')]
            with (leaf / 'worker.log').open('wb') as log:
                try:
                    returncode = subprocess.run(args, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                                env=env, timeout=cfg['wall_seconds']).returncode
                except subprocess.TimeoutExpired:
                    timeout = True
                    raise ValueError('judge did not finish within %d s' % cfg['wall_seconds'])
            if returncode:
                raise ValueError('judge worker exit %d: %s' % (returncode, (leaf / 'worker.log').read_text(errors='replace')[-600:]))
            judged = json.loads((leaf / 'JUDGE.json').read_bytes())
            if len(judged) != len(self.cases):
                raise ValueError('judge returned %d of %d cases' % (len(judged), len(self.cases)))
            if any(j['judge'] in ('COMPILATION_ERROR', 'INTERNAL_ERROR') for j in judged):
                bad = next(j for j in judged if j['judge'] in ('COMPILATION_ERROR', 'INTERNAL_ERROR'))
                raise ValueError(bad['judge'] + ': ' + (bad['message'] or '')[:900])
            counted = not (cfg['all_or_nothing'] and any(j['judge'] != 'ACCEPTED' for j in judged))
            outputs = []
            for case, j in zip(self.cases, judged):
                raw = int(j['score']) if j['judge'] == 'ACCEPTED' else 0
                if cfg['maximize']:
                    score = raw if counted else 0
                    cost = cfg['score_cap'] - score
                else:  # minimize: a case that is not accepted (or not counted) costs the cap, above any score
                    score = raw if counted and j['judge'] == 'ACCEPTED' else 0
                    cost = score if counted and j['judge'] == 'ACCEPTED' else cfg['score_cap']
                rows.append(dict(case_sha256=h(json.dumps(case, sort_keys=True).encode()), valid=True, score=score,
                                 raw_score=raw, cost=cost, judge=j['judge'], time=round(float(j['time']), 3),
                                 header=case['header'], stderr=(j.get('stderr') or '')[-240:],
                                 message='' if j['judge'] == 'ACCEPTED' else (j.get('message') or '')[-240:]))
                outputs.append(dict(output=j.get('output') or '', stderr=j.get('stderr') or '', message=j.get('message') or ''))
            (leaf / 'OUTPUTS.json').write_text(json.dumps(outputs))
            (leaf / 'JUDGE.json').unlink()  # outputs are kept once, in OUTPUTS.json
        except (ValueError, OSError, KeyError, TypeError) as exc:
            error, rows = str(exc)[:1500], []
        after = resource.getrusage(resource.RUSAGE_CHILDREN)
        worker_cpu = after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime
        elapsed = time.monotonic() - start
        self.cumulative += worker_cpu
        judge_seconds = round(sum(r['time'] for r in rows), 3)
        cost = dict(api_calls=0, input_tokens=0, output_tokens=0, gpu_seconds=0, cpu_seconds=worker_cpu + time.process_time() - own)
        result = dict(source_sha256=sid, context_id=cfg['context_id'], data_sha256=cfg['data_sha256'], protocol_sha256=h(canonical(cfg)),
                      minimize=True, evidence_kind='FAILURE' if error else 'FULL_PROGRAM', error=error,
                      error_type='WorkerFailure' if error else None, fatal_error=False, raw_rows=rows if not error else [],
                      fitness=None if error else mean(r['cost'] for r in rows), cost=cost,
                      adapter_cumulative_cpu=self.cumulative, remote_original_cost={'cpu_seconds': worker_cpu},
                      receipt=dict(cpu_seconds=worker_cpu, judge_seconds=judge_seconds, wall_seconds=elapsed, returncode=returncode,
                                   native_exit=dict(exit_code=returncode, worker_cpu_seconds=worker_cpu, wall_timeout=timeout)),
                      transport=dict(local_ssh_child_cpu_seconds=0, remote_helper_cpu_seconds=0,
                                     remote_entry={'additional_cpu_seconds': 0}, wall_seconds=elapsed, unresolved=False))
        (leaf / 'RESULT.json').write_bytes(canonical(result))
        return result


def factory(config, out):
    return Adapter(config, out)
