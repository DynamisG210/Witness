"""Build the equation-discovery (LLM-SR problems) task boards in the frozen ML board layout.

Data: LLM-SRBench LSR-Synth problems (HDF5 train / test / ood_test with symbol metadata) or the four
public LLM-SR problems (CSV). Protocol as in LLM-SR and LLM-SRBench: the ten parameters are fitted by
BFGS from ones on all training rows; DEV scores that in-sample fit as NMSE in eight equal segments of
the training rows; the sealed blind refits identically (same data, same deterministic optimizer, so
the same parameters) and scores the in-domain and out-of-domain test rows as two segments, each
normalized by its own variance.
Cards follow the frozen ML RQ1 construction (same runtime, budget and transformer), with the
evaluator, binding, root and contract of this task.

usage: sr_build.py DATA_DIR ORIGINAL_DIR PROBLEM[,PROBLEM...] REPLICATES
"""
from copy import deepcopy
import hashlib
import os
import json
from pathlib import Path
import shutil
import sys

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
TEMPLATE = Path(os.environ.get('WITNESS_BOARD_TEMPLATE', 'harness/board-template'))  # harness board template
SEGMENTS = 8
PROBLEMS = {
    'oscillator1': dict(columns=['x', 'v'], target='a', meaning={
        'x': 'current position', 'v': 'velocity'},
        description='Acceleration in a damped nonlinear oscillator system with driving force, given position and velocity.',
        output='acceleration'),
    'oscillator2': dict(columns=['t', 'x', 'v'], target='a', meaning={
        't': 'time', 'x': 'current position', 'v': 'velocity'},
        description='Acceleration in a damped nonlinear oscillator system with driving force, given time, position and velocity.',
        output='acceleration'),
    'bactgrow': dict(columns=['b', 's', 'temp', 'pH'], target='db', meaning={
        'b': 'population density of the bacterial species', 's': 'substrate concentration',
        'temp': 'temperature', 'pH': 'pH level'},
        description='Growth rate of a bacterial population (E. coli) given population density, substrate concentration, temperature and pH.',
        output='bacterial growth rate'),
    'stressstrain': dict(columns=['strain', 'temp'], target='stress', meaning={
        'strain': 'strain', 'temp': 'temperature'},
        description='Stress in an aluminium rod given strain and temperature (real experimental measurements).',
        output='stress'),
}
SEED0 = 202612020
SRBENCH = Path(os.environ.get('WITNESS_SRBENCH', 'data/llm-srbench'))


MAX_TRAIN, MAX_TEST = 4000, 5000  # LSR-Transform ships 80k / 20k rows; a fixed subsample keeps receipts small


def srbench_problem(key):
    """'bio_pop_growth/BPG0' or 'transform/I.10.7_1_0' -> (spec, splits) from the LLM-SRBench release.

    LSR-Transform problems have no out-of-domain split (ood is None)."""
    import glob
    import h5py
    domain, name = key.split('/')
    table = 'lsr_transform' if domain == 'transform' else f'lsr_synth_{domain}'
    meta = pd.read_parquet(glob.glob(str(SRBENCH / 'data' / f'{table}-*.parquet'))[0]).set_index('name').loc[name]
    props, syms, descs = list(meta['symbol_properties']), list(meta['symbols']), list(meta['symbol_descs'])
    out, ins = props.index('O'), [i for i, p in enumerate(props) if p == 'V']
    with h5py.File(SRBENCH / 'lsr_bench_data.hdf5', 'r') as f:
        g = f['lsr_transform'][name] if domain == 'transform' else f['lsr_synth'][domain][name]
        arrays = [np.asarray(g[k], float) if k in g else None for k in ('train', 'test', 'ood_test')]
    rng = np.random.default_rng(20261202)
    for k, cap in ((0, MAX_TRAIN), (1, MAX_TEST), (2, MAX_TEST)):
        if arrays[k] is not None and len(arrays[k]) > cap:
            arrays[k] = arrays[k][np.sort(rng.choice(len(arrays[k]), cap, replace=False))]
    spec = dict(columns=[syms[i] for i in ins], target=syms[out], meaning={syms[i]: descs[i] for i in ins},
                description=f'{descs[out]} ({domain.replace("_", " ")}), given ' + ', '.join(descs[i].lower() for i in ins) + '.',
                output=descs[out].lower())
    split = [(a[:, ins], a[:, out]) if a is not None else (None, None) for a in arrays]
    return spec, split


def h(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def read(path):
    return json.loads(Path(path).read_bytes())


def write(path, data):
    Path(path).write_bytes(canonical(data) + b'\n')


def panel(path, X_fit, y_fit, X_eval, y_eval, segments, seed):
    path.mkdir()
    np.savez(path / 'input.npz', X_train=X_fit, y_train=y_fit, X_eval=X_eval, seed=np.int64(seed))
    (path / 'input.npz').chmod(0o444)
    labels = [float(v) for v in y_eval]
    write(path / 'labels.json', labels)
    cases = []
    for name, start, n in segments:
        seg = labels[start:start + n]
        cases.append(dict(case=name, start=start, n=n, scale=float(np.var(seg if name in ('id', 'ood') else labels)), labels=seg))
    write(path / 'cases.json', cases)
    return dict(input=str(path / 'input.npz'), input_sha256=h((path / 'input.npz').read_bytes()),
                labels=str(path / 'labels.json'), labels_sha256=h((path / 'labels.json').read_bytes()),
                data_path=str(path / 'cases.json'), data_sha256=h((path / 'cases.json').read_bytes()))


def root_source(spec):
    args = ', '.join(spec['columns'])
    terms = ' + '.join(f'params[{i}] * {c}' for i, c in enumerate(spec['columns']))
    return (f'import numpy as np\n\n\ndef equation({args}, params):\n'
            f'    return {terms} + params[{len(spec["columns"])}]\n')


def contract(name, spec, fit_rows, dev_rows, has_ood=True):
    args = ', '.join(spec['columns'])
    variables = '; '.join(f'{c}: {m}' for c, m in spec['meaning'].items())
    return dict(
        task=name,
        problem=spec['description'] + ' Find the equation (a compact mathematical law, not a lookup table) that generalizes beyond the observed range.',
        variables=variables + f'. Output: {spec["output"]}.',
        interface=(f'Define equation({args}, params) in Python using NumPy only. Each input is a NumPy array of observations; '
                   'params is a NumPy array of ten numeric constants. Return a NumPy array with one prediction per observation. '
                   'The system fits params by BFGS from all ones to minimize mean squared error on the fitting rows, then predicts.'),
        objective=('Minimize normalized mean squared error (MSE divided by the variance of the targets) of the fitted equation on the '
                   'training rows, in eight equal segments. After lock the delivered equation, fitted the same way, is scored on unseen '
                   + ('in-domain and out-of-domain rows: a law that only interpolates the observed range will not transfer.'
                      if has_ood else 'test rows drawn like the training rows.')),
        fit_rows=fit_rows, dev_rows=dev_rows, parameters='At most ten fitted constants params[0..9]; unused ones are ignored.',
        runtime='Single CPU thread, 40 CPU seconds and 60 wall seconds per complete fit and prediction including imports. Fresh isolated process every time.',
        visibility='Only the equation is submitted: no data loading, file access, external data or hardcoded predictions; constants other than fitted params should be physically meaningful.',
        common_research='At most twelve effective author decisions, twelve new full DEV attempts and one measured root; the earliest best eligible DEV equation is delivered after lock.')


def main(data, original, problems, replicates):
    data, original = Path(data), Path(original)
    original.mkdir()
    study = original / 'study'
    study.mkdir()
    for f in ('sr_evaluator.py', 'sr_worker.py', 'sr_binding.py', 'sr_build.py'):
        shutil.copyfile(HERE / f, study / f)
    out = original / 'run'
    out.mkdir()
    base = read(TEMPLATE / 'mech_branch.json')
    template_pins = {k for k in base['source_pins'] if '/mechrsi-ml-rq1-20261127-01/' in k}
    freeze = dict(task='sr', protocol=h((HERE / 'sr_build.py').read_bytes()), pairs={}, code={})
    for index, key in enumerate(problems):
        if '/' in key:
            spec, ((X, y), (Xi, yi), (Xo, yo)) = srbench_problem(key)
            name = key.split('/')[1]
            sources = {'lsr_bench_data.hdf5': h((SRBENCH / 'lsr_bench_data.hdf5').read_bytes())}
        else:
            name, spec = key, PROBLEMS[key]
            tr, ti, to = [pd.read_csv(data / name / f'{s}.csv') for s in ('train', 'test_id', 'test_ood')]
            X, y = tr[spec['columns']].to_numpy(float), tr[spec['target']].to_numpy(float)
            Xi, yi = ti[spec['columns']].to_numpy(float), ti[spec['target']].to_numpy(float)
            Xo, yo = to[spec['columns']].to_numpy(float), to[spec['target']].to_numpy(float)
            sources = {s: h((data / name / f'{s}.csv').read_bytes()) for s in ('train', 'test_id', 'test_ood')}
        root = study / f'root_{name}.py'
        root.write_text(root_source(spec))
        for r in range(1, replicates + 1):
            seed = SEED0 + 10 * index + r
            board = f'{name}-{r}'
            p = out / board
            p.mkdir()
            # In-sample DEV as in LLM-SR: fit and score the training rows (shuffled into equal segments).
            order = np.random.default_rng(seed).permutation(len(X))[: len(X) // SEGMENTS * SEGMENTS]
            fit_idx, n_dev = order, len(order)
            seg = n_dev // SEGMENTS
            dev = panel(p / 'dev', X[order], y[order], X[order], y[order],
                        [(f'dev-{k}', k * seg, seg) for k in range(SEGMENTS)], seed)
            if Xo is None:
                test = panel(p / 'test', X[order], y[order], Xi, yi, [('id', 0, len(yi))], seed)
            else:
                test = panel(p / 'test', X[order], y[order], np.vstack([Xi, Xo]), np.concatenate([yi, yo]),
                             [('id', 0, len(yi)), ('ood', len(yi), len(yo))], seed)
            task = contract(name, spec, len(fit_idx), n_dev, has_ood=Xo is not None)
            cfg = deepcopy(base)
            adapter = study / 'sr_evaluator.py'
            opts = dict(**dev, task='equation_discovery', context_id=h(canonical([name, r, dev['input_sha256']])),
                        cpus=base['adapter_config']['cpus'], resource_slots=base['adapter_config']['resource_slots'],
                        remote_transport=dict(timeout_seconds=65, workspace=str(p / 'mech_branch' / 'worker')))
            update = dict(data_sha256=opts['data_sha256'], context_id=opts['context_id'], binding='sr_binding:BINDING',
                          root_source_sha256=h(root.read_bytes()), case_count=SEGMENTS, protocol_sha256=h(canonical(opts)))
            cfg.update(initial_source_path=str(root), initial_source_sha256=h(root.read_bytes()), data_path=dev['data_path'],
                       context=dict(task=name, split='dev', size=SEGMENTS, data_sha256=dev['data_sha256']), demo_task=name,
                       task_identity=update, task_contract=task, adapter_config=opts, adapter_module=str(adapter),
                       protocol_sha256=update['protocol_sha256'], adapter_protocol_sha256=update['protocol_sha256'],
                       run_identity=dict(study='mechrsi-sr', task=name, replicate=r, arm='mech_branch'))
            cfg['openevolve_search']['seed'] = seed
            for k in template_pins:
                cfg['source_pins'].pop(k, None)
            cfg['source_pins'].update({str(q): h(Path(q).read_bytes()) for q in
                                       [root, adapter, study / 'sr_binding.py', study / 'sr_worker.py', Path(dev['data_path'])]})
            write(p / 'mech_branch.json', cfg)
            r0 = read(TEMPLATE / 'r0.json')
            r0['initial_researcher']['rng_seed'] = seed
            write(p / 'r0.json', r0)
            record = dict(task=name, cohort=r, seed=seed, dev=dev, test=test, train_rows=len(fit_idx), dev_rows=n_dev,
                          blind_rows=len(yi) + (len(yo) if yo is not None else 0), id_rows=len(yi),
                          ood_rows=len(yo) if yo is not None else 0, classes=None,
                          cards=dict(mech_branch=h((p / 'mech_branch.json').read_bytes())), r0=h((p / 'r0.json').read_bytes()),
                          source_files=sources, problem=key)
            write(p / 'PAIR.json', record)
            freeze['pairs'][board] = h((p / 'PAIR.json').read_bytes())
    freeze['code'] = {q.name: h(q.read_bytes()) for q in sorted(study.glob('*.py'))}
    write(out / 'FREEZE.json', freeze)
    print('BUILT', h((out / 'FREEZE.json').read_bytes()), sorted(freeze['pairs']))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], sys.argv[3].split(','), int(sys.argv[4]))
