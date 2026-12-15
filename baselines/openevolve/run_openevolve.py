"""OpenEvolve (through SkyDiscover) as an external baseline on one study board (run with the SkyDiscover venv).

Runs through the shared runner, ../common/sky_job.py, with search=openevolve: the same root, task text and DEV
evaluator as Witness, gpt-6.2-sol at reasoning effort low (forced and logged by ../common/llm_gate.py), the root
plus 12 evaluated candidates with a hard cap, delivery of the earliest best correct DEV candidate. Framework
settings are SkyDiscover's OpenEvolve defaults except that candidates are evaluated one at a time
(openevolve_default.yaml here: SkyDiscover's default file with parallel_evaluations set to 1; copy it over
skydiscover/optimize/extras/external/defaults/openevolve_default.yaml in the SkyDiscover checkout).

usage: run_openevolve.py CARD OUT GATE_PORT     (then ../common/blind.py OUT)
"""
from pathlib import Path
import subprocess
import sys

if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    runner = Path(__file__).resolve().parents[1] / 'common' / 'sky_job.py'
    sys.exit(subprocess.call([sys.executable, '-B', str(runner), 'openevolve', *sys.argv[1:4]]))
