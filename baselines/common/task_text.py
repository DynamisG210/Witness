"""Root program and task text shared by every external baseline (the same text for each framework)."""
from pathlib import Path

ALE_PREAMBLE = ('You are a world-class algorithm engineer, and you are very good at programming. Now, you are participating '
                'in a programming contest. You are asked to solve a heuristic problem, known as an NP-hard problem.\n\n')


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
