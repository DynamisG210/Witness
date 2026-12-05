"""Build ALE-Bench Lite task boards in the frozen ML board layout (run with the ALE toolkit venv).

For each problem: the toolkit's problem package is extracted once and its Rust tools (generator,
tester) are built into ORIGINAL/problems/<id>, so judging needs no per-search rebuild. DEV is a frozen
panel of inputs made by the contest's own generator: the five public seeds plus seeds drawn outside
the hidden system-test seeds. The sealed blind is the toolkit's private evaluation (the contest's
Lite system tests) with its rank and performance estimate. Cards follow the frozen ML RQ1
construction (same runtime, budget and transformer) with this evaluator, binding, root and contract;
the per-request output cap is 16384 tokens because a reply carries a complete C++ program.

usage: ale_build.py ORIGINAL_DIR PROBLEM[,PROBLEM...] REPLICATES [DEV_CASES]
"""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import random
import shutil
import sys

from ale_bench.constants import ALLOW_SCORE_NON_AC_PRIVATE
from ale_bench.data import build_rust_tools, load_problem
from ale_bench.tool_wrappers.input_generation import generate_inputs

HERE = Path(__file__).resolve().parent
TEMPLATE = Path(os.environ.get('WITNESS_BOARD_TEMPLATE', 'harness/board-template'))  # harness board template
SEED0 = 202612030
WORKERS = 4
MAX_OUTPUT = 16384
SCORE_CAP = 10 ** 10  # above any per-case AHC score; cost = cap - score keeps every fitness positive
STUDY_FILES = ('ale_evaluator.py', 'ale_worker.py', 'ale_binding.py', 'ale_build.py')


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


def contract(problem, n_dev, all_or_nothing):
    meta, tl = problem.metadata, problem.constraints.time_limit
    interactive = str(meta.problem_type.value) == 'reactive'
    maximize = str(meta.score_type.value) == 'maximize'
    if maximize:
        rule = ('as in this contest\'s system test, the score counts only if every case is accepted: a wrong answer, runtime '
                'error or time limit exceeded on any case makes the program\'s score 0.' if all_or_nothing else
                'a case that is not accepted (wrong answer, runtime error, time limit exceeded) scores 0, as in this '
                'contest\'s system test.')
    else:
        rule = (('the score counts only if every case is accepted; otherwise every case ' if all_or_nothing else
                 'a case that is not accepted (wrong answer, runtime error, time limit exceeded) ') +
                f'counts as {SCORE_CAP:.0e}, worse than any valid score.')
    return dict(
        task=f'{meta.problem_id} ({meta.title})',
        problem=problem.statement,
        interface=('Write one complete C++20 program (a single file for AtCoder\'s 2023 GCC C++20 environment, with the AC '
                   'Library and Boost available) that reads the input from standard input and writes the output to standard '
                   'output exactly as the problem specifies. ' + (
                       'The problem is interactive: flush standard output after every output and read the judge\'s replies '
                       'from standard input. ' if interactive else '') +
                   f'Time limit {tl:g} s and memory limit 1024 MiB per test case.'),
        objective=(('Maximize' if maximize else 'Minimize') + f' the mean absolute score over the {n_dev} DEV cases (each made '
                   'by the contest\'s official input generator); ' + rule + ' After lock the delivered program is judged once on '
                   'the contest\'s hidden system-test cases drawn by the same generator, and its total score is placed among the '
                   'contest\'s participants.'),
        runtime=(f'Each case runs in a fresh judge container with the contest limits ({tl:g} s); a program that searches should '
                 'stop at about 85% of the time limit because DEV cases run while other jobs share the machine.'),
        visibility=('Only the program is submitted. It sees only the standard input of each case' +
                    (' and the judge\'s replies' if interactive else '') + '; no files, network or hardcoded answers.'),
        common_research=('At most twelve effective author decisions, twelve new full DEV attempts and one measured root (an empty '
                         'program); the earliest best eligible DEV program is delivered after lock.'))


def main(original, problems, replicates, n_dev=32):
    original = Path(original)
    original.mkdir()
    study = original / 'study'
    study.mkdir()
    for f in STUDY_FILES:
        shutil.copyfile(HERE / f, study / f)
    (original / 'problems').mkdir()
    out = original / 'run'
    out.mkdir()
    base = read(TEMPLATE / 'mech_branch.json')
    template_pins = {k for k in base['source_pins'] if '/mechrsi-ml-rq1-20261127-01/' in k}
    freeze = dict(task='ale', protocol=h((HERE / 'ale_build.py').read_bytes()), pairs={}, code={})
    root = study / 'root.py'
    root.write_text(wrap('int main() { return 0; }\n'))
    for index, pid in enumerate(problems):
        problem, seeds, _, _, data_root = load_problem(problem_id=pid, lite_version=True)
        maximize = str(problem.metadata.score_type.value) == 'maximize'
        all_or_nothing = pid not in ALLOW_SCORE_NON_AC_PRIVATE
        tool_dir = original / 'problems' / pid
        prebuilt = Path(os.environ['ALE_TOOLS_FROM']) / pid if os.environ.get('ALE_TOOLS_FROM') else None
        if prebuilt is not None and (prebuilt / 'tools/target/release').is_dir():
            shutil.copytree(prebuilt, tool_dir)  # tools built by an earlier board build of the same toolkit
        else:
            build_rust_tools(data_root / 'tools')
            shutil.copytree(data_root, tool_dir)
        shutil.rmtree(data_root)
        hidden = set(seeds.private) | set(seeds.public)
        rng = random.Random(SEED0 + index)
        extra = []
        while len(extra) < n_dev - len(seeds.public):
            s = rng.randrange(10_000, 2 ** 31)
            if s not in hidden and s not in extra:
                extra.append(s)
        dev_seeds = list(seeds.public) + extra
        inputs = generate_inputs(dev_seeds, {}, tool_dir)
        assert len(inputs) == len(dev_seeds) and all(x.strip() for x in inputs)
        cases = [dict(case=f'dev-{k:02d}', seed=s, header=text.split('\n', 1)[0][:80], input=text, maximize=maximize,
                      all_or_nothing=all_or_nothing, cap=SCORE_CAP) for k, (s, text) in enumerate(zip(dev_seeds, inputs))]
        dev_dir = out / f'{pid}-dev'
        dev_dir.mkdir()
        write(dev_dir / 'cases.json', cases)
        data_path = dev_dir / 'cases.json'
        data_sha = h(data_path.read_bytes())
        task = contract(problem, len(cases), all_or_nothing)
        tl = float(problem.constraints.time_limit)
        for r in range(1, replicates + 1):
            seed = SEED0 + 10 * index + r
            board = f'{pid}-{r}'
            p = out / board
            p.mkdir()
            cfg = deepcopy(base)
            adapter = study / 'ale_evaluator.py'
            opts = dict(data_path=str(data_path), data_sha256=data_sha, input=str(data_path), task='ale', problem_id=pid,
                        problem_type=str(problem.metadata.problem_type.value), tool_dir=str(tool_dir), time_limit=tl,
                        memory_limit=int(problem.constraints.memory_limit), workers=WORKERS, maximize=maximize,
                        all_or_nothing=all_or_nothing, score_cap=SCORE_CAP,
                        wall_seconds=int(len(cases) * (tl + 4) / WORKERS + 240),
                        context_id=h(canonical([pid, r, data_sha])), cpus=base['adapter_config']['cpus'],
                        resource_slots=base['adapter_config']['resource_slots'],
                        remote_transport=dict(timeout_seconds=65, workspace=str(p / 'mech_branch' / 'worker')))
            update = dict(data_sha256=data_sha, context_id=opts['context_id'], binding='ale_binding:BINDING',
                          root_source_sha256=h(root.read_bytes()), case_count=len(cases), protocol_sha256=h(canonical(opts)))
            cfg.update(initial_source_path=str(root), initial_source_sha256=h(root.read_bytes()), data_path=str(data_path),
                       context=dict(task=pid, split='dev', size=len(cases), data_sha256=data_sha), demo_task=pid,
                       task_identity=update, task_contract=task, adapter_config=opts, adapter_module=str(adapter),
                       protocol_sha256=update['protocol_sha256'], adapter_protocol_sha256=update['protocol_sha256'],
                       run_identity=dict(study='mechrsi-ale', task=pid, replicate=r, arm='mech_branch'),
                       max_output_tokens=MAX_OUTPUT)
            pc = cfg['provider_contract']
            pc.update(max_output_tokens=MAX_OUTPUT, max_total_output_tokens=MAX_OUTPUT * pc['max_requests'])
            cfg['budget']['output_tokens'] = pc['max_total_output_tokens']
            cfg['wall_limits'] = dict(cfg['wall_limits'], dispatch_seconds=14220, total_seconds=14400)
            cfg['openevolve_search']['seed'] = seed
            for k in template_pins:
                cfg['source_pins'].pop(k, None)
            cfg['source_pins'].update({str(q): h(Path(q).read_bytes()) for q in
                                       [root, adapter, study / 'ale_binding.py', study / 'ale_worker.py', data_path]})
            write(p / 'mech_branch.json', cfg)
            r0 = read(TEMPLATE / 'r0.json')
            r0['initial_researcher']['rng_seed'] = seed
            write(p / 'r0.json', r0)
            record = dict(task=pid, cohort=r, seed=seed, dev=dict(data_path=str(data_path), data_sha256=data_sha),
                          test=dict(problem_id=pid, lite=True, private_cases=len(seeds.private)), dev_cases=len(cases),
                          dev_seeds=dev_seeds, time_limit=tl, problem_type=opts['problem_type'], classes=None,
                          cards=dict(mech_branch=h((p / 'mech_branch.json').read_bytes())), r0=h((p / 'r0.json').read_bytes()),
                          problem=pid)
            write(p / 'PAIR.json', record)
            freeze['pairs'][board] = h((p / 'PAIR.json').read_bytes())
        print(pid, 'dev cases', len(cases), 'input bytes', sum(len(c['input']) for c in cases), flush=True)
    freeze['code'] = {q.name: h(q.read_bytes()) for q in sorted(study.glob('*.py'))}
    write(out / 'FREEZE.json', freeze)
    print('BUILT', h((out / 'FREEZE.json').read_bytes()), sorted(freeze['pairs']))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2].split(','), int(sys.argv[3]), *(int(x) for x in sys.argv[4:5]))
