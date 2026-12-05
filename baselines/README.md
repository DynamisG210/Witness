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
