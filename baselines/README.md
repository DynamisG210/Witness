# External baselines

Both baselines run their own search loops on the same boards as Witness: the same root program, task text, DEV evaluator, budget (the root plus 12 evaluated programs) and sealed blind. Every LLM role uses `gpt-6.2-sol` at reasoning effort `low`. Install each tool in its own environment and point it at an OpenAI-compatible endpoint through its usual environment variables; no endpoint or key is stored here.

## ShinkaEvolve

- `shinka/run_shinka.py sr|ale CARD OUT [GENERATIONS]` runs one search on a board card.
- `shinka/evaluate_sr.py`, `shinka/evaluate_ale.py` wrap the board's DEV objective; `shinka/sr_fit.py` performs the same deterministic parameter fit as the Witness evaluator.
- `shinka/shinka_blind.py sr|ale RUN_DIR ...` scores the delivered program with the board's blind.
- Code-embedding novelty filtering is off because it needs a separate embedding model. Delivery is the earliest best correct DEV program.

## EvoX (SkyDiscover)

- `evox/run_evox.py sr|ale CARD OUT [ITERATIONS]` runs one search, calling the ShinkaEvolve evaluators in-process.
- EvoX's search-strategy evolution defaults to other models in its `search.yaml`; set every model there to `gpt-6.2-sol` before running.
- `evox/evaluate_ale_m.py` and `evox/evaluate_ale_m3.py` are the combination runs: EvoX with Witness's per-case diagnostics, and with all three layers, added to its evaluator feedback.

## AgentDiscover

Equation boards only. AgentDiscover runs its own agent sessions against an evaluator bundle that wraps the board's frozen DEV evaluation.

- `agentdiscover/make_problem.py REPO BOARD_DIR RUN_DIR PYTHON` writes an AgentDiscover problem from the board's task contract and root equation.
- `agentdiscover/ad_eval.py RUN_DIR SOLUTION_PY` is the evaluator bundle: one submission is one fit of the board's DEV evaluation, with a hard cap of 12 evaluated submissions per run counted under a lock. Score = 10 − log10(DEV NMSE).
- `agentdiscover/make_data.py BOARD_DIR OUT_DIR` writes the DEV data (and nothing else) for the "data" variant, where the agent may fit locally; in the "nodata" variant only the evaluator sees the data.
- The agent's network access, sandboxing and provider wiring depend on the host and are not included.
