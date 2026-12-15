# Harness interface

The experiments ran inside an existing search harness that is not part of this release. It owns candidate admission, sandboxed evaluation on the DEV panel, CPU leases, the evaluation budget, the provider client and the delivery rule. Witness replaces only the author's view and the translation of the author's reply.

`witness/open_entry.py` is the whole seam:

1. Before each author call, it builds the Witness state with `lean.build_view(...)` from the harness's measured observations and programs, and replaces the outgoing request's instructions and input.
2. If the previous reply carried an `analysis`, it runs it in the sandbox (`sr_analysis.py` or `ale_analysis.py`) and adds the output, and for the notebook arms the notebook entry, to the state.
3. It translates the reply (`source` or `edits` on a measured parent) into one ordinary harness generation, so admission, evaluation and budget accounting stay unchanged.
4. It checks the provider's reported model and reasoning effort on every response.

`lean.py` is pure: given the harness state it returns the view, the instructions and the parsed reply, so it can be reused with another loop.

## Environment variables

| Variable | Used by | Meaning |
| --- | --- | --- |
| `WITNESS_HARNESS` | `open_entry.py` | Path of the harness's entry study. |
| `MECH_OPEN_EFFORT` | `open_entry.py` | Reasoning effort to require (default `low`). |
| `WITNESS_BOARD_TEMPLATE` | `*_build.py` | Harness board template to copy runtime pins from. |
| `WITNESS_SRBENCH` | `sr_build.py`, `analysis/sr_problem_selection.py` | Local LLM-SRBench download. |
| `WITNESS_FRONTIERCS` | `fcs_build.py` | Local FrontierCS problems directory. |
| `WITNESS_ALE_PYTHON` | `ale_evaluator.py` | Interpreter with `ale_bench` installed. |
| `WITNESS_SANDBOX_VENV`, `WITNESS_SANDBOX_PYTHON` | evaluators, baselines | Environment visible inside the evaluation sandbox. |
| `WITNESS_UPSTREAM_BASE_URL`, `WITNESS_UPSTREAM_API_KEY` | `baselines/common/llm_gate.py` | Upstream provider behind the baselines' metering gate. |
| `WITNESS_PRICE_PER_MTOK`, `WITNESS_CAP_USD` | baselines | Price for the gate's spend estimate; optional per-run cap. |
| `WITNESS_EVAL_PYTHON`, `WITNESS_NEW` | baselines | Interpreter of the board adapter's environment; evaluated candidates per run. |
| `WITNESS_BLIND_CPUS` | `baselines/shinka/shinka_blind.py` | Cores for the blind refit. |
| `CORAL_VENV`, `CORAL_CODEX_BIN`, `CORAL_SRC`, `WITNESS_CORAL_READ`, `CORAL_GXX_IMAGE` | `baselines/coral/` | CORAL install, Codex runtime, agent read allowlist, compile image. |

## Sandbox requirements

Evaluations and analyses run under bubblewrap in a fresh cgroup v2 group with one CPU, no network and no host files. The host needs cgroup v2 with write access to `/sys/fs/cgroup` and `bwrap` on the path. ALE-Bench and FrontierCS judges need Docker.
