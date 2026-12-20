# Harness interface

The experiments ran inside an existing search harness that is not part of this release. It owns candidate admission, sandboxed evaluation on the DEV panel, CPU leases, the evaluation budget, the provider client and the delivery rule. Witness replaces only the author's view and the translation of the author's reply.

`witness/open_entry.py` is the whole seam:

1. Before each author call, it builds the Witness state with `lean.build_view(...)` from the harness's measured observations and programs, and replaces the outgoing request's instructions and input.
2. If the previous reply carried an `analysis`, it runs it in the sandbox (`sr_analysis.py`, `ale_analysis.py` or, on AlgoTune boards, `at_analysis.py`) and adds the output, and for the notebook arms the notebook entry, to the state.
3. It translates the reply (`source` or `edits` on a measured parent) into one ordinary harness generation, so admission, evaluation and budget accounting stay unchanged.
4. It checks the provider's reported model and reasoning effort on every response.

`lean.py` is pure: given the harness state it returns the view, the instructions and the parsed reply, so it can be reused with another loop.

## Environment variables

| Variable | Used by | Meaning |
| --- | --- | --- |
| `WITNESS_HARNESS` | `open_entry.py` | Path of the harness's entry study. |
| `MECH_OPEN_EFFORT` | `open_entry.py` | Reasoning effort to require (default `low`). |
| `MECH_OPEN_MODEL`, `MECH_OPEN_SERVED` | `open_entry.py` | Request another model, and the served model names to accept (comma-separated; default: the default model only). |
| `WITNESS_BOARD_TEMPLATE` | `*_build.py` | Harness board template to copy runtime pins from. |
| `WITNESS_SRBENCH` | `sr_build.py`, `analysis/sr_problem_selection.py` | Local LLM-SRBench download. |
| `WITNESS_FRONTIERCS` | `fcs_build.py` | Local FrontierCS problems directory. |
| `WITNESS_ALE_PYTHON` | `ale_evaluator.py` | Interpreter with `ale_bench` installed. |
| `WITNESS_ALGOTUNE` | `at_*.py` | AlgoTune data directory made by `at_bench.py`; readable by every user and not under `/tmp`. |
| `WITNESS_ALGOTUNE_PYTHON` | `at_lib.py`, `at_analysis.py` | Interpreter with the AlgoTune task packages (default `WITNESS_ALGOTUNE/venv/bin/python`). |
| `WITNESS_SANDBOX_VENV`, `WITNESS_SANDBOX_PYTHON` | evaluators, baselines | Environment visible inside the evaluation sandbox. |
| `WITNESS_UPSTREAM_BASE_URL`, `WITNESS_UPSTREAM_API_KEY` | `baselines/common/llm_gate.py` | Upstream provider behind the baselines' metering gate. |
| `WITNESS_GATE_CHAT` | `baselines/common/llm_gate.py` | `1` keeps the chat route; by default chat requests are sent as Responses requests, so that the effort setting takes effect. |
| `WITNESS_PLUGIN`, `WITNESS_PLUGIN_SLOTS` | `baselines/common/sky_job.py` | Witness as a plug-in (`off`, `HS`, `HW`); lease folder of its sandbox. |
| `WITNESS_PRICE_PER_MTOK`, `WITNESS_CAP_USD` | baselines | Price for the gate's spend estimate; optional per-run cap. |
| `WITNESS_EVAL_PYTHON`, `WITNESS_NEW` | baselines | Interpreter of the board adapter's environment; evaluated candidates per run. |
| `WITNESS_BLIND_CPUS` | `baselines/shinka/shinka_blind.py` | Cores for the blind refit. |
| `CORAL_VENV`, `CORAL_CODEX_BIN`, `CORAL_SRC`, `WITNESS_CORAL_READ`, `CORAL_GXX_IMAGE` | `baselines/coral/` | CORAL install, Codex runtime, agent read allowlist, compile image. |

## Sandbox requirements

Evaluations and analyses run under bubblewrap in a fresh cgroup v2 group with one CPU, no network and no host files. The host needs cgroup v2 with write access to `/sys/fs/cgroup` and `bwrap` on the path. ALE-Bench and FrontierCS judges need Docker.

AlgoTune timing (`at_lib.py`) needs root. Each run gets its own user id, mount and network namespace and one exclusive core; keep that core's SMT sibling, and if possible the rest of its L3 cache, idle.
