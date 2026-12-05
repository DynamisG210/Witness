"""ALE-Bench judge worker (runs in the ALE toolkit venv): one C++20 program on the frozen DEV inputs.

Uses the toolkit's own run_cases (compile container, then one judge container per case with the
contest's time and memory limits) on prebuilt problem tools, so no session or rebuild is needed.

usage: ale_worker.py PROBLEM_ID PROBLEM_TYPE TOOL_DIR CASES_JSON CODE_CPP TIME_LIMIT MEMORY_LIMIT WORKERS OUT_JSON
"""
import json
from pathlib import Path
import sys

from ale_bench.code_language import CodeLanguage, JudgeVersion
from ale_bench.data import ProblemType
from ale_bench.tool_wrappers.case_runner import run_cases

OUTPUT_CAP = 200_000


def main(problem_id, problem_type, tool_dir, cases_path, code_path, time_limit, memory_limit, workers, out_path):
    cases = json.loads(Path(cases_path).read_bytes())
    results = run_cases(inputs=[c['input'] for c in cases], code=Path(code_path).read_text(),
                        code_language=CodeLanguage('cpp20'), judge_version=JudgeVersion.V202301,
                        time_limit=float(time_limit), memory_limit=int(memory_limit), problem_id=problem_id,
                        problem_type=ProblemType(problem_type), tool_dir=Path(tool_dir), return_details=True,
                        skip_local_visualization=True, num_workers=int(workers))
    rows = [dict(judge=str(r.judge_result.value), score=int(r.absolute_score), time=float(r.execution_time),
                 memory=int(r.memory_usage), message=(r.message or '')[:4000], output=(r.output_str or '')[:OUTPUT_CAP],
                 stderr=(r.error_str or '')[-8000:]) for r in results]
    Path(out_path).write_text(json.dumps(rows))


if __name__ == '__main__':
    main(*sys.argv[1:])
