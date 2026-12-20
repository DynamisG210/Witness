"""AlgoTune boards: one board per task in SELECTION.json, in the same frozen card layout as ale_build.py;
root = the official reference solver as class Solver; DEV = the first 20 official training instances; the 100 official test
instances are scored after all searches of a task are locked (at_blind.py) and appear nowhere in a board.
usage: at_build.py ORIGINAL_DIR JUDGE_URL   (reads SELECTION.json, roots/, texts/ and DEV_REF.json from WITNESS_ALGOTUNE)"""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get('WITNESS_ALGOTUNE', 'data/algotune')).resolve()
TEMPLATE = Path(os.environ.get('WITNESS_BOARD_TEMPLATE', 'harness/board-template'))  # harness board template
SEED0 = 202612170
MAX_OUTPUT = 16384
SCORE_CAP = 10 ** 9  # 1000 x speedup; cost = cap - score
STUDY_FILES = ('at_evaluator.py', 'at_binding.py', 'at_build.py')
PACKAGES = 'numpy 1.26, scipy 1.15, numba 0.61, networkx 3.4, scikit-learn 1.6, cvxpy 1.6, ortools 9.12, highspy 1.10, sympy 1.14, pandas 2.2'


def h(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def read(path):
    return json.loads(Path(path).read_bytes())


def write(path, data):
    Path(path).write_bytes(canonical(data) + b'\n')


def wrap(code):
    return 'CPP = ' + repr(code) + '\n'


def contract(name, text, cases, runs):
    return dict(
        task=f'AlgoTune: {name}',
        problem=('Your primary objective is to optimize the `solve` function to run as fast as possible, while returning a valid '
                 'solution. You will receive better scores the quicker your solution runs, and you will be penalized for exceeding '
                 'the time limit or returning invalid solutions. The starting program is the reference implementation; your '
                 'program should run much quicker.\n\nTASK DESCRIPTION:\n' + text['description'] +
                 '\n\nThis function will be used to check if your solution is valid for a given problem. If it returns False, it '
                 'means the solution is invalid:\n\n' + text['is_solution'].rstrip()),
        interface=('Write one complete Python program (a single file, Python 3.10) that defines a class named Solver with a method '
                   'solve(self, problem, **kwargs) that returns the solution. Available packages: ' + PACKAGES + '; there is no C '
                   'compiler. Direct BLAS/LAPACK calls through SciPy, vectorized NumPy and Numba compilation are all allowed. '
                   'Importing the program, Solver() and one first call are not timed, so compilation and other preparation that does '
                   'not depend on the problem cost nothing there.'),
        objective=(f'Maximize the mean case score over {cases} DEV cases, where a case score is 1000 x (reference solver time / program '
                   'time): the reference scores 1000 and a program twice as fast scores 2000. If any case fails, is invalid or takes '
                   'more than 10 times the reference time, the program has no speedup and every case scores 0.'),
        runtime=(f'One CPU core, one thread, no network. Each case is timed {runs} times, each time in a fresh copy of the process after '
                 'one untimed call on a different case; the fastest run counts. Threads started before a call do not exist in the copy.'),
        visibility='solve receives one problem object as described above; the hidden test cases come from the same generator at the same size.',
        common_research=('At most twelve effective author decisions, twelve new full DEV attempts and one measured root (the '
                         'reference solver); the earliest best eligible DEV program is delivered after lock.'))


def main(original, url):
    original = Path(original)
    original.mkdir(exist_ok=True)
    study = original / 'study'
    study.mkdir()
    for f in STUDY_FILES:
        shutil.copyfile(HERE / f, study / f)
    out = original / 'run'
    out.mkdir()
    base = read(TEMPLATE / 'mech_branch.json')
    template_pins = {k for k in base['source_pins'] if '/mechrsi-ml-rq1-20261127-01/' in k}
    ref = read(DATA / 'DEV_REF.json')
    freeze = dict(task='algotune', protocol=h((HERE / 'at_build.py').read_bytes()), pairs={}, code={}, dev_ref=h((DATA / 'DEV_REF.json').read_bytes()),
                  selection=h((DATA / 'SELECTION.json').read_bytes()))
    for index, p in enumerate(read(DATA / 'SELECTION.json')['probe']):
        name, r = p['task'], ref['tasks'][p['task']]
        root = study / f'root_{name}.py'
        root.write_text(wrap((DATA / 'roots' / f'{name}.py').read_text()))
        cases = [dict(case='case-%03d' % (i + 1), index=i, task=name, n=r['n'], seed=s, ref_ms=round(ms, 4), header='%.1f' % ms, input='',
                      maximize=True, all_or_nothing=True, cap=SCORE_CAP) for i, (s, ms) in enumerate(zip(r['seeds'], r['ref_ms']))]
        d = out / f'{name}-dev'
        d.mkdir()
        write(d / 'cases.json', cases)
        data_path, data_sha = d / 'cases.json', h((d / 'cases.json').read_bytes())
        task = contract(name, read(DATA / 'texts' / f'{name}.json'), len(cases), ref['runs'])
        limit = round(10 * sum(r['ref_ms']) / len(r['ref_ms']) / 1000, 3)
        seed = SEED0 + 10 * index + 1
        board = f'{name}-1'
        b = out / board
        b.mkdir()
        cfg = deepcopy(base)
        adapter = study / 'at_evaluator.py'
        opts = dict(data_path=str(data_path), data_sha256=data_sha, input=str(data_path), task='ale', problem_id=name, judge_url=url,
                    time_limit=limit, memory_limit=14 << 30, workers=1, maximize=True, all_or_nothing=True, score_cap=SCORE_CAP,
                    wall_seconds=2400, context_id=h(canonical([name, 1, data_sha])), cpus=base['adapter_config']['cpus'],
                    resource_slots=base['adapter_config']['resource_slots'],
                    remote_transport=dict(timeout_seconds=65, workspace=str(b / 'mech_branch' / 'worker')))
        update = dict(data_sha256=data_sha, context_id=opts['context_id'], binding='at_binding:BINDING',
                      root_source_sha256=h(root.read_bytes()), case_count=len(cases), protocol_sha256=h(canonical(opts)))
        cfg.update(initial_source_path=str(root), initial_source_sha256=h(root.read_bytes()), data_path=str(data_path),
                   context=dict(task=name, split='dev', size=len(cases), data_sha256=data_sha), demo_task=name,
                   task_identity=update, task_contract=task, adapter_config=opts, adapter_module=str(adapter),
                   protocol_sha256=update['protocol_sha256'], adapter_protocol_sha256=update['protocol_sha256'],
                   run_identity=dict(study='witness-algotune', task=name, replicate=1, arm='mech_branch'), max_output_tokens=MAX_OUTPUT)
        pc = cfg['provider_contract']
        pc.update(max_output_tokens=MAX_OUTPUT, max_total_output_tokens=MAX_OUTPUT * pc['max_requests'])
        cfg['budget']['output_tokens'] = pc['max_total_output_tokens']
        cfg['wall_limits'] = dict(cfg['wall_limits'], dispatch_seconds=14220, total_seconds=14400)
        cfg['openevolve_search']['seed'] = seed
        for k in template_pins:
            cfg['source_pins'].pop(k, None)
        cfg['source_pins'].update({str(q): h(Path(q).read_bytes()) for q in [root, adapter, study / 'at_binding.py', data_path]})
        write(b / 'mech_branch.json', cfg)
        r0 = read(TEMPLATE / 'r0.json')
        r0['initial_researcher']['rng_seed'] = seed
        write(b / 'r0.json', r0)
        write(b / 'PAIR.json', dict(task=name, cohort=1, seed=seed, dev=dict(data_path=str(data_path), data_sha256=data_sha), test=None,
                                    dev_cases=len(cases), time_limit=limit, classes=None, problem=name,
                                    cards=dict(mech_branch=h((b / 'mech_branch.json').read_bytes())), r0=h((b / 'r0.json').read_bytes())))
        freeze['pairs'][board] = h((b / 'PAIR.json').read_bytes())
        print(board, 'text chars', len(task['problem']), flush=True)
    freeze['code'] = {q.name: h(q.read_bytes()) for q in sorted(study.glob('*.py'))}
    write(out / 'FREEZE.json', freeze)
    print('BUILT', h((out / 'FREEZE.json').read_bytes()), sorted(freeze['pairs']))


if __name__ == '__main__':
    main(*sys.argv[1:3])
