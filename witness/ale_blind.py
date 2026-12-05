"""Sealed ALE blind (run with the ALE toolkit venv): judge each locked program once on the contest's
Lite system tests with the toolkit's private evaluation, which also places the total score among the
contest's participants (rank, performance). Sessions reuse the prebuilt problem tools of the board
build instead of rebuilding them; everything else is the toolkit's own start().

usage: ale_blind.py blind RUN | summary RUN
"""
import ast
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
from statistics import mean
import shutil
import sys
import time

WORKERS = 8


def read(path):
    return json.loads(Path(path).read_bytes())


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    tmp = Path(str(path) + '.partial')
    tmp.write_text(json.dumps(value, indent=1, sort_keys=True) + '\n')
    tmp.replace(path)


def unwrap(source):
    value = ast.literal_eval(ast.parse(source).body[0].value)
    assert isinstance(value, str) and value.strip()
    return value


def session_for(pid, tool_dir):
    """A toolkit Session on a private copy of the prebuilt tools (Session.close() deletes its tool dir)."""
    import tempfile
    from ale_bench.data import load_problem
    from ale_bench.result import ResourceUsage
    from ale_bench.session import Session
    problem, seeds, standings, rank_performance_map, data_root = load_problem(problem_id=pid, lite_version=True)
    shutil.rmtree(data_root)
    tool_dir = Path(shutil.copytree(tool_dir, Path(tempfile.mkdtemp()) / 'tools'))
    usage = ResourceUsage(num_case_gen=int(1e18), num_case_eval=int(1e18), num_call_public_eval=int(1e18),
                          num_call_private_eval=1, execution_time_case_eval=1e18)
    return Session(problem=problem, lite_version=True, public_seeds=seeds.public, private_seeds=seeds.private,
                   standings=standings, rank_performance_map=rank_performance_map, tool_dir=Path(tool_dir),
                   use_same_time_scale=False, maximum_resource_usage=usage, session_duration=problem.metadata.duration,
                   num_workers=WORKERS, visualization_server_port=None)


def blind(run):
    freeze = read(run / 'FREEZE.json')
    assert (run / 'SEALED.sha256').read_text().split()[0] == sha(run / 'FREEZE.json')
    release = read(run / 'BLIND_RELEASE.json')
    original = Path(freeze['original'])
    for board in freeze['boards']:
        out = run / board / 'delivery'
        assert sha(out / 'LOCK.json') == release[board]
        locked = read(out / 'LOCK.json')
        pid = read(original / 'run' / board / 'PAIR.json')['test']['problem_id']
        path = out / 'BLIND.json'
        records = read(path)['sources'] if path.exists() else {}
        for entry in locked['arms'].values():
            sid = entry['source']
            if sid in records:
                continue
            source = out / (sid + '.py')
            assert sha(source) == sid
            session = session_for(pid, original / 'problems' / pid)
            start = time.time()
            result, rank, performance = session.private_eval(unwrap(source.read_text()), code_language='cpp20')
            scores = [c.absolute_score if c.judge_result.value == 'ACCEPTED' else 0 for c in result.case_results]
            records[sid] = dict(problem=pid, overall_absolute_score=result.overall_absolute_score,
                                overall_judge=str(result.overall_judge_result.value), rank=rank, performance=performance,
                                cases=len(scores), mean_score=result.overall_absolute_score / len(scores),
                                mean_accepted_case_score=mean(scores),
                                judges=dict(Counter(c.judge_result.value for c in result.case_results)),
                                seconds=round(time.time() - start, 1))
            session.close()
            write(path, dict(lock=release[board], problem=pid, sources=records))
            print(board, sid[:12], records[sid]['overall_absolute_score'], 'rank', rank, 'perf', performance, flush=True)


def summary(run):
    freeze = read(run / 'FREEZE.json')
    rows, by_arm = {}, {}
    for board in freeze['boards']:
        locked = read(run / board / 'delivery/LOCK.json')
        blind = read(run / board / 'delivery/BLIND.json')['sources']
        acfg = read(Path(freeze['original']) / 'run' / board / 'mech_branch.json')['adapter_config']

        def dev_mean(error):
            return None if error is None else (acfg['score_cap'] - error if acfg['maximize'] else error)
        rows[board] = {arm: dict(performance=blind[e['source']]['performance'], rank=blind[e['source']]['rank'],
                                 private_mean_score=blind[e['source']]['mean_score'],
                                 private_judges=blind[e['source']]['judges'],
                                 dev_mean_score=dev_mean(e.get('dev_error')),
                                 **({'costs': e['costs']} if 'costs' in e else {}))
                       for arm, e in locked['arms'].items()}
        for arm, r in rows[board].items():
            by_arm.setdefault(arm, []).append(r['performance'])
    result = {arm: dict(mean_performance=mean(v), values=v) for arm, v in by_arm.items()}
    write(run / 'RESULTS.json', dict(boards=rows, summary=result))
    print(json.dumps({a: r['mean_performance'] for a, r in result.items()}, indent=1))


if __name__ == '__main__':
    {'blind': blind, 'summary': summary}[sys.argv[1]](Path(sys.argv[2]))
