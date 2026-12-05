"""ShinkaEvolve (Sakana, ICLR 2026) as the strong external baseline on one study board (run with its venv).

Same author model and budget as the study: gpt-6.2-sol at reasoning effort low for every LLM role
(mutation, meta recommendations), one measured root plus 12 evaluated programs, the board's frozen DEV
objective (evaluate_sr.py / evaluate_ale.py). Code-embedding novelty filtering is off because it needs a
separate embedding model. Delivery is the earliest best correct DEV program, as for the study's arms.

usage: run_shinka.py sr|ale CARD OUT [GENERATIONS]
"""
import json
import os
from pathlib import Path
import shutil
import sys

from shinka.core import EvolutionConfig, ShinkaEvolveRunner
from shinka.database import DatabaseConfig
from shinka.launch import LocalJobConfig

HERE = Path(__file__).resolve().parent
MODEL = 'gpt-6.2-sol'
EFFORT = 'low'


def task_message(kind, contract):
    if kind == 'sr':
        head = 'You are discovering a scientific equation from data.\n'
        body = ''.join(f'{k.capitalize()}: {contract[k]}\n' for k in ('problem', 'variables', 'interface', 'objective', 'parameters')
                       if k in contract)
        rules = ('Rules: only modify code inside the EVOLVE-BLOCK; keep the function name equation and its signature; '
                 'use NumPy only.\n')
    else:
        head = 'You are writing a C++20 program for a heuristic programming contest.\n'
        body = ''.join(f'{k.capitalize()}: {contract[k]}\n' for k in ('problem', 'interface', 'objective', 'runtime', 'visibility'))
        rules = 'Rules: the whole program lives inside the EVOLVE-BLOCK; write complete, compilable C++20.\n'
    return head + body + rules


def initial_program(kind, card):
    if kind == 'sr':
        src = Path(card['initial_source_path']).read_text()
        i = src.index('def equation')
        return src[:i] + '# EVOLVE-BLOCK-START\n' + src[i:].rstrip('\n') + '\n# EVOLVE-BLOCK-END\n'
    return '// EVOLVE-BLOCK-START\nint main() { return 0; }\n// EVOLVE-BLOCK-END\n'


def best_program(results):
    """Earliest best correct program among the evaluated generations."""
    rows = []
    for gen_dir in results.glob('gen_*'):
        d = gen_dir / 'results'
        if not (d / 'metrics.json').exists() or not (d / 'correct.json').exists():
            continue
        ok = json.loads((d / 'correct.json').read_text()).get('correct')
        score = json.loads((d / 'metrics.json').read_text()).get('combined_score')
        rows.append(dict(dir=str(d), gen=int(gen_dir.name.split('_')[1]), correct=bool(ok), score=score))
    rows.sort(key=lambda r: r['gen'])
    good = [r for r in rows if r['correct'] and r['score'] is not None]
    best = max(good, key=lambda r: r['score']) if good else None  # max keeps the first maximum
    return best, rows


def main(kind, card_path, out, generations=13):
    card = json.loads(Path(card_path).read_text())
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=False)
    task = out / 'task'
    task.mkdir()
    shutil.copy(HERE / ('evaluate_sr.py' if kind == 'sr' else 'evaluate_ale.py'), task / 'evaluate.py')
    cfg = card['adapter_config']
    if kind == 'sr':
        shutil.copy(HERE / 'sr_fit.py', task / 'sr_fit.py')
        spec = dict(python=os.environ.get('WITNESS_SANDBOX_PYTHON', '/opt/witness/venv/bin/python'), input=cfg['input'], data_path=cfg['data_path'])
        init = task / 'initial.py'
    else:
        spec = dict(study=str(Path(card['adapter_module']).parent), adapter_config=cfg)
        init = task / 'initial.cpp'
    (task / 'TASK.json').write_text(json.dumps(spec))
    init.write_text(initial_program(kind, card))
    os.environ['SHINKA_USAGE_LOG'] = str(out / 'USAGE.jsonl')
    llm_kwargs = dict(reasoning_efforts=[EFFORT], max_tokens=[8192 if kind == 'sr' else 16384])
    evo = EvolutionConfig(task_sys_msg=task_message(kind, card['task_contract']), num_generations=generations,
                          language='python' if kind == 'sr' else 'cpp', llm_models=[MODEL], llm_kwargs=llm_kwargs,
                          meta_llm_models=[MODEL], meta_llm_kwargs=llm_kwargs, novelty_llm_models=[MODEL],
                          novelty_llm_kwargs=llm_kwargs, embedding_model=None, init_program_path=str(init),
                          results_dir=str(out / 'results'), job_type='local')
    job = LocalJobConfig(eval_program_path=str(task / 'evaluate.py'), time='00:20:00' if kind == 'ale' else '00:03:00')
    runner = ShinkaEvolveRunner(evo_config=evo, job_config=job, db_config=DatabaseConfig(db_path=str(out / 'evolution.sqlite')),
                                max_evaluation_jobs=1, max_proposal_jobs=1, verbose=False)
    runner.run()
    best, rows = best_program(out / 'results')
    usage = [json.loads(l) for l in (out / 'USAGE.jsonl').read_text().splitlines()] if (out / 'USAGE.jsonl').exists() else []
    summary = dict(kind=kind, card=str(card_path), generations=generations, evaluated=len(rows),
                   correct=sum(r['correct'] for r in rows), best=best, trajectory=[r['score'] for r in rows],
                   calls=len(usage), input_tokens=sum(u['input_tokens'] or 0 for u in usage),
                   output_tokens=sum(u['output_tokens'] or 0 for u in usage),
                   served_models=sorted({str(u['served']) for u in usage}))
    if best:
        prog = next(Path(best['dir']).parent.glob('main.*'), None)
        summary['best_program'] = str(prog) if prog else None
    (out / 'SUMMARY.json').write_text(json.dumps(summary, indent=1))
    print(json.dumps({k: summary[k] for k in ('evaluated', 'correct', 'calls', 'input_tokens', 'output_tokens', 'served_models')}))
    print('best', best, summary.get('best_program'))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], sys.argv[3], *(int(x) for x in sys.argv[4:5]))
