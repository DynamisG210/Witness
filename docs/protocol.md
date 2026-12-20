# Protocol

## Common setting

- **Cold start.** No memory from earlier searches; one root program per board; one search per board and arm.
- **Budget.** The root plus 12 evaluations per search. Each author decision submits one complete program, measured once on the full DEV panel. Analyses in the sandbox cost no evaluation.
- **Model.** `gpt-6.2-sol`, `reasoning.effort=low`, for the author and for every role of every baseline. The hook rejects any response whose reported model or effort differs.
- **Delivery.** The earliest program with the best valid DEV score after the last decision.
- **Blind.** Each board has a sealed blind panel, opened only after every arm on that board has finished and been locked. Code hashes are frozen at preparation and checked at settlement.
- **Same boards for all arms and baselines.** External baselines receive the same root, task text, DEV evaluator, budget and blind.

## Equation discovery (LLM-SRBench, LSR-Synth)

- Board builder: `witness/sr_build.py`; evaluator: `witness/sr_evaluator.py` (sandboxed, deterministic BFGS fit of the equation's free parameters).
- In-sample protocol as in LLM-SR: DEV fits and scores on the full training data; the blind refits the delivered equation identically and reports NMSE on the in-domain and out-of-domain test splits.
- Problems (`configs/SR_PROBLEMS.json`): four pilot problems picked by a fixed rule (`analysis/sr_problem_selection.py`), further development problems, and 16 problems pre-selected by index before the method was locked (some results on them were seen during development, so they are not a strictly independent held-out set). A 20-problem generalization set was drawn after the method was locked, with seed 20261203, from problems never opened (`configs/SEALED_GENERALIZATION_SET.json`).
- Primary metric: out-of-domain log10 NMSE.

## Heuristic programming (ALE-Bench Lite)

- Board builder: `witness/ale_build.py` prebuilds the problem's Rust tools once; the worker calls the toolkit's case runner directly.
- DEV: 32 generator cases (the public cases plus generated seeds outside the private set). Problems that count a submission only when every case is accepted are scored the same way on DEV.
- Blind: the toolkit's private evaluation, once per delivered program (`witness/ale_blind.py`), reported as performance.
- Output cap 16384 tokens per call.

## Program speed (AlgoTune)

- Data: `witness/at_bench.py` prepares the selected tasks from a local AlgoTune checkout. The starting program of every method is the official reference solver, made self-contained. `witness/at_dev_ref.py` times the reference once (10 runs, minimum) and freezes it.
- Board builder: `witness/at_build.py`; evaluator: `witness/at_evaluator.py` with the judge service `witness/at_judge.py`.
- Timing follows AlgoTune's own measurement: one thread on one exclusive core, every run in a fresh process image after one untimed call on a different instance, the minimum over runs, validity by the task's own `is_solution`. Differences, the same for all methods: the process image is a fork of a parent that has imported the program and called it once, Python 3.10, and no C compiler, JAX, PyTorch or Cython.
- DEV: the first 20 official training instances, 3 runs each. Case score = 1000 × reference time / program time. If any case fails, is invalid or takes more than 10 times the reference time, every case scores 0.
- Test: the 100 official test instances, 10 runs each, timed after all searches on the task have ended, with all methods' programs and the reference in one session on one core (`witness/at_blind.py`). Score = mean speedup; 1 if any instance is not accepted or the mean is below 1.
- Tasks: 20 drawn with seed 20261218 before any of them was measured (`analysis/algotune_selection.py`, `configs/ALGOTUNE_SELECTION.json`).

## Algorithmic problems (FrontierCS)

- Board builder: `witness/fcs_build.py`; evaluator: `witness/fcs_evaluator.py` with a local judge container.
- Problems pre-registered with seed 20261204 (`configs/FRONTIERCS_SELECTION.json`). Odd-numbered cases form DEV, even-numbered cases the blind.
- Score: the checker's 0–100 score; the verifier minimizes cap − score.

## Baselines

- Plain loop (`open_naive`) and LLM-SR prompt (`open_llmsr`) run through the same harness.
- OpenEvolve, ShinkaEvolve, EvoX and CORAL run with their own search loops on the same boards; see [baselines/README.md](../baselines/README.md).
