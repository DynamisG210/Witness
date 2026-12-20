# Baselines

Seven methods run on the same boards: the same root program, task text, DEV evaluator (the board's frozen adapter), budget (the root plus 12 evaluated programs, failed ones included, with a hard cap) and sealed blind. Every LLM role uses `gpt-6.2-sol` at reasoning effort `low`. Delivery is the earliest best correct DEV program for every method.

| Method | Where | Kind |
| --- | --- | --- |
| naive | `witness/lean.py`, arm `open_naive` | Plain loop in the Witness harness: scores plus root, best and latest sources. |
| LLM-SR | `witness/lean.py`, arm `open_llmsr` | LLM-SR style prompt (equation skeletons with fitted parameters) in the same harness and budget. |
| OpenEvolve | `openevolve/` | External framework, through SkyDiscover. |
| ShinkaEvolve | `shinka/` | External framework. |
| EvoX | `evox/` | External framework, through SkyDiscover. |
| CORAL | `coral/` | External agentic framework (one Codex agent). |
| Witness | `witness/lean.py`, arms `open_labnl` (equations) and `open_alefirst3e` (programs) | This method. |

naive and LLM-SR are arms of the Witness author view, so they share the harness, evaluator, budget and model checks with Witness itself; see [../docs/method.md](../docs/method.md). The external frameworks run their own search loops through the adapters here. Install each in its own environment; no endpoint or key is stored here.

## Shared pieces (`common/`)

- `llm_gate.py PORT LOG [STOP_FILE [CAP_USD]]`: a local OpenAI-compatible metering gate. Every framework is pointed at `http://127.0.0.1:PORT/v1` with a dummy key; the gate forces `gpt-6.2-sol` and effort `low` on every request, sends chat requests upstream as Responses requests (some providers ignore the effort setting on the chat route; `WITNESS_GATE_CHAT=1` turns this off), holds the real key (`WITNESS_UPSTREAM_BASE_URL`, `WITNESS_UPSTREAM_API_KEY`), logs model, effort and tokens per call, refuses calls once the run's STOP file exists, and can stop a run at a spend cap (`WITNESS_PRICE_PER_MTOK` sets the price used for the estimate).
- `eval_card.py CARD PROGRAM OUTDIR`: one DEV evaluation with the board's frozen adapter. ALE: `combined_score` = mean DEV score (negated when minimizing), 0 when incorrect. Equations: `combined_score` = −log10(DEV NMSE), −100 for a failed fit. AlgoTune: the mean case score, 0 when any case is not accepted.
- `task_text.py`: the root program and task text every framework receives.
- `sky_job.py SEARCH CARD OUT GATE_PORT`: one SkyDiscover search (`evox`, `openevolve` or `shinkaevolve`). The evaluator counts candidates under a lock and refuses the one past the budget; the gate stops model calls after the last budgeted evaluation. Writes `OUT/SUMMARY.json` (trajectory, delivered program, calls, tokens) and `OUT/LLM_LEDGER.jsonl`. `WITNESS_EVAL_PYTHON` names the interpreter of the board adapter's environment; `WITNESS_NEW` changes the budget; `WITNESS_CAP_USD` sets an optional spend cap.
- `plugin_feedback.py`: Witness as a plug-in. With `WITNESS_PLUGIN=HS` or `HW`, `sky_job.py` gives OpenEvolve or ShinkaEvolve the Witness diagnostics of each program (and, with `HW`, the output of the program's own `analyze`) through the framework's feedback channel; equation boards only.
- `blind.py RUN_DIR ...`: the sealed blind for any of these runs (equation refit on the sealed TEST panel, or the ALE toolkit's private evaluation), picked from the board card. AlgoTune programs are timed together with `witness/at_blind.py` instead.

## OpenEvolve

- `openevolve/run_openevolve.py CARD OUT GATE_PORT` runs `sky_job.py openevolve`.
- SkyDiscover's OpenEvolve defaults, except that candidates are evaluated one at a time: copy `openevolve/openevolve_default.yaml` over `skydiscover/optimize/extras/external/defaults/openevolve_default.yaml` in the SkyDiscover checkout.
- OpenEvolve's own `max_code_length` (10,000 characters by default) is raised to 200,000, because SkyDiscover does not pass its solution-length setting on.

## ShinkaEvolve

- `shinka/run_shinka.py CARD OUT GATE_PORT` runs `sky_job.py shinkaevolve`, which drives ShinkaEvolve's own runner: one evaluation and one proposal at a time, every LLM role (mutation, meta, novelty) on `gpt-6.2-sol`.
- Code-embedding novelty filtering is off because it needs a separate embedding model.
- `shinka/shinka_blind.py sr|ale RUN_DIR ...` holds the blind pipelines used by `common/blind.py`; `WITNESS_BLIND_CPUS` sets the cores of the blind refit.
- `shinka/evaluate_sr.py`, `shinka/evaluate_ale.py` and `shinka/sr_fit.py` are in-process evaluators used by the EvoX combination runs below.

## EvoX (SkyDiscover)

- `evox/run_evox.py sr|ale CARD OUT GATE_PORT` runs `sky_job.py evox`.
- EvoX's search-strategy evolution calls models named in its `search.yaml`; the gate serves every call with `gpt-6.2-sol` at effort `low`, and the ledger records any rewrite.
- `evox/run_evox.py alem|alem3 CARD OUT [ITERATIONS]` are the combination runs: EvoX with Witness's per-case diagnostics (`evox/evaluate_ale_m.py`), and with all three layers (`evox/evaluate_ale_m3.py`), added to its evaluator feedback. `fcs` runs FrontierCS boards. These modes call the evaluators in-process; point `OPENAI_BASE_URL` at the gate.

## CORAL

- `coral/run_coral.py CARD OUT GATE_PORT` runs one CORAL session with one Codex agent and no web research step (Linux). Every submission, tune or real, uses one evaluation of the budget; the grader refuses the one past it and the run stops. Submissions are graded on the host, outside the agent's sandbox, one at a time; the root is measured first as for every method.
- The agent runs under a Landlock allowlist (system directories, Codex, the CORAL venv, its own run directory) with proxies pointed at a closed local port, so only the gate is reachable. Set `CORAL_VENV`, `CORAL_CODEX_BIN` and, for an editable install, `CORAL_SRC`.
- On ALE boards the agent's `g++` is a free compile entrance (`coral/gxx_service.py`): requests are compiled on the host, in the judge's C++ image when `CORAL_GXX_IMAGE` is set. Compiling is not a submission.

## AgentDiscover (optional)

Equation boards only; not one of the seven methods above. AgentDiscover runs its own agent sessions against an evaluator bundle that wraps the board's frozen DEV evaluation.

- `agentdiscover/make_problem.py REPO BOARD_DIR RUN_DIR PYTHON` writes an AgentDiscover problem from the board's task contract and root equation.
- `agentdiscover/ad_eval.py RUN_DIR SOLUTION_PY` is the evaluator bundle: one submission is one fit of the board's DEV evaluation, with a hard cap of 12 evaluated submissions per run counted under a lock. Score = 10 − log10(DEV NMSE).
- `agentdiscover/make_data.py BOARD_DIR OUT_DIR` writes the DEV data (and nothing else) for the "data" variant, where the agent may fit locally; in the "nodata" variant only the evaluator sees the data.
- The agent's network access, sandboxing and provider wiring depend on the host and are not included.
