"""Build FrontierCS algorithmic-track boards in the frozen ML board layout (stdlib only).

For each pre-registered problem (FRONTIERCS_SELECTION.json): DEV = the local judge's copy d<id> of the
problem with its odd-numbered test cases, blind = b<id> with the even-numbered ones (both built by the
judge setup). Cards follow the frozen ML RQ1 construction (as ale_build.py) with fcs_evaluator, the ALE
binding (same row fields) and a contract from the problem statement; adapter task 'ale' so the ALE
view, diagnostics and sandbox analysis apply unchanged.

usage: fcs_build.py ORIGINAL_DIR
"""
from copy import deepcopy
import hashlib
import os
import json
from pathlib import Path
import re
import shutil
import sys

HERE = Path(__file__).resolve().parent
TEMPLATE = Path(os.environ.get('WITNESS_BOARD_TEMPLATE', 'harness/board-template'))  # harness board template
PROBLEMS = Path(os.environ.get('WITNESS_FRONTIERCS', 'data/frontiercs/problems'))
SEED0 = 202612040
MAX_OUTPUT = 16384
SCORE_CAP = 1000.0
STUDY_FILES = ('fcs_evaluator.py', 'fcs_binding.py', 'fcs_build.py')


def h(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def read(path):
    return json.loads(Path(path).read_bytes())


def write(path, data):
    Path(path).write_bytes(canonical(data) + b'\n')


def wrap(cpp):
    return 'CPP = ' + repr(cpp) + '\n'


def limits(pdir):
    cfg = (pdir / 'config.yaml').read_text()
    t = re.search(r'^time:\s*([\d.]+)', cfg, re.M)
    m = re.search(r'^memory:\s*(\d+)', cfg, re.M)
    return float(t.group(1)) if t else 2.0, int(m.group(1)) if m else 256


def contract(pid, statement, n_dev, tl, mem):
    return dict(
        task=f'FrontierCS algorithmic problem {pid}',
        problem=statement,
        interface=('Write one complete C++17 program (a single file, GNU C++ with -O2) that reads the input from standard input '
                   'and writes the output to standard output exactly as the problem specifies. '
                   f'Time limit {tl:g} s and memory limit {mem} MiB per test case.'),
        objective=(f'Maximize the mean score over the {n_dev} DEV test cases. The checker scores each case from 0 to 100 against '
                   'a reference solution (100 means at least as good as the reference); an invalid output, runtime error or '
                   'time limit exceeded scores 0 for that case. After lock the delivered program is judged once on the '
                   'problem\'s other, hidden test cases.'),
        runtime=f'Each case runs in a fresh sandbox with the problem limits ({tl:g} s); a program that searches should stop at about 85% of the time limit.',
        visibility='Only the program is submitted. It sees only the standard input of each case; no files, network or hardcoded answers.',
        common_research=('At most twelve effective author decisions, twelve new full DEV attempts and one measured root (an empty '
                         'program); the earliest best eligible DEV program is delivered after lock.'))


def cases_of(pdir):
    out = []
    files = sorted((int(f.stem) for f in (pdir / 'testdata').glob('*.in')))
    for k in files:
        text = (pdir / 'testdata' / f'{k}.in').read_text(errors='replace')
        out.append(dict(case=f'case-{k:03d}', header=text.split('\n', 1)[0][:80], input=text[:400_000], maximize=True,
                        all_or_nothing=False, cap=SCORE_CAP))
    return out


def main(original):
    original = Path(original)
    original.mkdir()
    study = original / 'study'
    study.mkdir()
    for f in STUDY_FILES:
        shutil.copyfile(HERE / f, study / f)
    out = original / 'run'
    out.mkdir()
    base = read(TEMPLATE / 'mech_branch.json')
    template_pins = {k for k in base['source_pins'] if '/mechrsi-ml-rq1-20261127-01/' in k}
    freeze = dict(task='fcs', protocol=h((HERE / 'fcs_build.py').read_bytes()), pairs={}, code={})
    root = study / 'root.py'
    root.write_text(wrap('int main() { return 0; }\n'))
    sel = read(HERE / 'FRONTIERCS_SELECTION.json')
    for index, p in enumerate(sel['problems']):
        pid = p['problem_id']
        dev_dir, blind_dir = PROBLEMS / f'd{pid}', PROBLEMS / f'b{pid}'
        tl, mem = limits(dev_dir)
        statement = (dev_dir / 'statement.txt').read_text()
        dev_cases = cases_of(dev_dir)
        d = out / f'fcs{pid}-dev'
        d.mkdir()
        write(d / 'cases.json', dev_cases)
        blind = out / f'fcs{pid}-blind'
        blind.mkdir()
        write(blind / 'cases.json', cases_of(blind_dir))
        data_path, data_sha = d / 'cases.json', h((d / 'cases.json').read_bytes())
        task = contract(pid, statement, len(dev_cases), tl, mem)
        r = 1
        seed = SEED0 + 10 * index + r
        board = f'fcs{pid}-{r}'
        b = out / board
        b.mkdir()
        cfg = deepcopy(base)
        adapter = study / 'fcs_evaluator.py'
        opts = dict(data_path=str(data_path), data_sha256=data_sha, input=str(data_path), task='ale', problem_id=pid,
                    judge_pid=f'd{pid}', time_limit=tl, memory_limit=mem << 20, workers=8, maximize=True,
                    all_or_nothing=False, score_cap=SCORE_CAP, wall_seconds=int(len(dev_cases) * (tl + 2) / 4 + 300),
                    context_id=h(canonical([pid, r, data_sha])), cpus=base['adapter_config']['cpus'],
                    resource_slots=base['adapter_config']['resource_slots'],
                    remote_transport=dict(timeout_seconds=65, workspace=str(b / 'mech_branch' / 'worker')))
        update = dict(data_sha256=data_sha, context_id=opts['context_id'], binding='fcs_binding:BINDING',
                      root_source_sha256=h(root.read_bytes()), case_count=len(dev_cases), protocol_sha256=h(canonical(opts)))
        cfg.update(initial_source_path=str(root), initial_source_sha256=h(root.read_bytes()), data_path=str(data_path),
                   context=dict(task=pid, split='dev', size=len(dev_cases), data_sha256=data_sha), demo_task=pid,
                   task_identity=update, task_contract=task, adapter_config=opts, adapter_module=str(adapter),
                   protocol_sha256=update['protocol_sha256'], adapter_protocol_sha256=update['protocol_sha256'],
                   run_identity=dict(study='mechrsi-fcs', task=pid, replicate=r, arm='mech_branch'), max_output_tokens=MAX_OUTPUT)
        pc = cfg['provider_contract']
        pc.update(max_output_tokens=MAX_OUTPUT, max_total_output_tokens=MAX_OUTPUT * pc['max_requests'])
        cfg['budget']['output_tokens'] = pc['max_total_output_tokens']
        cfg['wall_limits'] = dict(cfg['wall_limits'], dispatch_seconds=14220, total_seconds=14400)
        cfg['openevolve_search']['seed'] = seed
        for k in template_pins:
            cfg['source_pins'].pop(k, None)
        cfg['source_pins'].update({str(q): h(Path(q).read_bytes()) for q in [root, adapter, study / 'fcs_binding.py', data_path]})
        write(b / 'mech_branch.json', cfg)
        r0 = read(TEMPLATE / 'r0.json')
        r0['initial_researcher']['rng_seed'] = seed
        write(b / 'r0.json', r0)
        record = dict(task=pid, cohort=r, seed=seed, dev=dict(data_path=str(data_path), data_sha256=data_sha),
                      test=dict(problem_id=pid, judge_pid=f'b{pid}', data_path=str(blind / 'cases.json'),
                                data_sha256=h((blind / 'cases.json').read_bytes())),
                      dev_cases=len(dev_cases), time_limit=tl, classes=None,
                      cards=dict(mech_branch=h((b / 'mech_branch.json').read_bytes())), r0=h((b / 'r0.json').read_bytes()), problem=pid)
        write(b / 'PAIR.json', record)
        freeze['pairs'][board] = h((b / 'PAIR.json').read_bytes())
        print(board, 'dev cases', len(dev_cases), 'tl', tl, flush=True)
    freeze['code'] = {q.name: h(q.read_bytes()) for q in sorted(study.glob('*.py'))}
    write(out / 'FREEZE.json', freeze)
    print('BUILT', h((out / 'FREEZE.json').read_bytes()), sorted(freeze['pairs']))


if __name__ == '__main__':
    main(sys.argv[1])
