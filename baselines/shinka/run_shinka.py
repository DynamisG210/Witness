"""ShinkaEvolve (Sakana, ICLR 2026) as an external baseline on one study board (run with its venv).

Runs through the shared runner, ../common/sky_job.py, with search=shinkaevolve: ShinkaEvolve's own runner
with the same root, task text and DEV evaluator as Witness (the board's frozen adapter via eval_card.py),
gpt-6.2-sol at reasoning effort low for every LLM role (mutation, meta recommendations, novelty), forced and
logged by the metering gate (../common/llm_gate.py), one measured root plus 12 evaluated programs with a
hard cap, one evaluation and one proposal at a time. Code-embedding novelty filtering is off because it needs
a separate embedding model. Delivery is the earliest best correct DEV program, as for Witness.

usage: run_shinka.py CARD OUT GATE_PORT     (then ../common/blind.py OUT, or shinka_blind.py)
"""
from pathlib import Path
import subprocess
import sys

if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    runner = Path(__file__).resolve().parents[1] / 'common' / 'sky_job.py'
    sys.exit(subprocess.call([sys.executable, '-B', str(runner), 'shinkaevolve', *sys.argv[1:4]]))
