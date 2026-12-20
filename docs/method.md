# Method

## Question

In automated algorithm discovery, which capabilities should the base model carry, and which are worth providing from outside? A useful answer should stay useful when the next base model arrives.

## Answer

The system should open up *measurement of reality*, not manage *how the model thinks*.

1. **Thinking-type functions get absorbed by the model.** Planning, hypothesis bookkeeping, mechanism organization and search control were each implemented several ways (ledgers, probes, mechanism maps, portfolios, deep batches, process arms). With a strong model none beat a plain loop, and raising reasoning effort did not change that.
2. **Measurement-type functions do not.** Without looking at data and results, the model cannot know where an equation errs or which case a program fails. Default diagnostics (**See**) give a steady gain over the plain loop.
3. **Measurement works best when it is open, not fixed.** Thicker fixed diagnostics saturate quickly. Letting the model program its own measurements (**Ask**) and having the system keep what was measured (**Accumulate**) adds most of the gain.
4. **Tools that operate the fitted model hurt.** Giving the author the evaluator's fit function or a `predict` on the fitted model made it switch to brute-force screening and lowered quality. Support measuring to understand, not searching to fit.
5. **Value rises with model strength.** Moving from low to medium reasoning effort widens the gap between Witness and the plain loop; the plain loop and information-only systems barely move.

## The three layers

### See: default diagnostics

For equation discovery (`lean.residual_diagnostics`): for the best program, and the latest when different, the system reports on the DEV rows residual = target − prediction in target standard deviations; per input, the residual's correlation with it and the mean residual in equal-count bins; and the input terms and products most correlated with the residual.

For program tasks (`lean.case_diagnostics`): per-case score, run time and judge status against the case's leading input parameters, plus the best program's judge messages. On AlgoTune boards the same diagnostics report each instance's speedup over the reference solver.

### Ask: analysis sandbox

With any decision the author may attach the source of an analysis function:

- equations: `analyze(X, y, pred, names)`: DEV inputs, target, the current best program's fitted predictions and the variable names (`witness/sr_analysis.py`);
- programs: `analyze(cases)`: per-case inputs, outputs and scores of the measured programs (`witness/ale_analysis.py`);
- AlgoTune: `analyze(cases)` with each case's problem object, reference time and measured time, and the current best program importable as `program`, so the author can profile it (`witness/at_analysis.py`).

The system runs it in a one-core sandbox (bubblewrap, a fresh cgroup, no network, no host files) and shows the first 1500 characters of its output in the next state. Analyses cost no evaluation.

### Accumulate: lab notebook

An analysis may carry a one-line `purpose`. The system keeps every purpose with the first 300 characters of its output and shows the last four entries as `analysis_notebook`. Arm `open_labn` keeps a fuller notebook (600 characters × 6 entries).

## Arms

| Arm | Layers | Note |
| --- | --- | --- |
| `open_naive` | none | Plain loop: scores plus root, best and latest sources. |
| `open_llmsr` | none | LLM-SR style prompt at the same budget. |
| `open_diag` | See | Residual diagnostics. |
| `open_tool` | Ask | Sandbox only. |
| `open_labd` | See + Ask | |
| `open_labnl` | See + Ask + Accumulate | **Locked Witness, equations.** |
| `open_alediag` | See | Per-case diagnostics, program tasks. |
| `open_alelab` | See + Ask + Accumulate | Base for program-task variants. |
| `open_alefirst2` | See + Ask + Accumulate | |
| `open_alefirst2e` | See + Ask + Accumulate | One dedicated first program, find/replace edits. |
| `open_alefirst3e` | See + Ask + Accumulate | **Locked Witness, program tasks**: three independent first programs. |

### Three independent first programs (`open_alefirst3e`)

Where a program search starts matters, and a first program fixes most of what follows. Decisions 1 to 3 therefore each propose a complete program from the root alone, without seeing one another. Each is measured on the full DEV panel and counts in the 12 evaluations. From decision 4 on, the author sees the root, the best of the three (the earliest on a tie) and everything measured since, and continues exactly as in `open_alefirst2e`. Only the first of the three gets the precheck and its one refund.

### AlgoTune

AlgoTune uses the same arm on Python programs. `lean.set_domain('algotune')` replaces only the words that name the task (a Python `Solver` class instead of a C++ program, speedup instead of contest score); the steps, budget and evidence layers are unchanged. `open_entry.py` selects it from the board.

## Controlled comparisons

These arms answer narrower questions by changing one thing at a time. They live in `lean.py` next to the arms above.

| Arm | Compared with | What it isolates |
| --- | --- | --- |
| `open_toolnl` | `open_labnl` | Ask and Accumulate without the default diagnostics (See). |
| `open_procb` | `open_naive` | A process scaffold on top of the plain loop: hypothesis, plan and a system-kept ledger of experiments, with no new measurement. |
| `open_procw` | `open_labnl` | The same process scaffold on top of Witness. |
| `open_labfix` | `open_labnl` | A fixed analysis written by us (`lean.FIXED_ANALYZE`) runs instead of the author's own. |
| `open_naive40k`, `open_labnl40k` | each other | The search ends at 40,000 tokens instead of after 12 evaluations, so thinking and measuring are paid from one budget. |

## Witness as a plug-in

The evidence layers do not need our loop. `baselines/common/sky_job.py` can add them to OpenEvolve or ShinkaEvolve on equation boards (`WITNESS_PLUGIN`): `HS` returns the default diagnostics of every correct program through the host's own feedback channel; `HW` also lets the program carry an `analyze(X, y, pred, names)` function that the system runs in the Witness sandbox after the evaluation. The host's search, prompts and budget stay as they are.

## Neighbouring variants

| Dimension | Variants |
| --- | --- |
| Author process | ledger, probe, mechanism space, deep batches, opening portfolio, mechanism notes, process arms |
| Thicker system evidence | leave-one-term-out credit (`open_mca`), extrapolation checks (`open_diagx`), residual shape fits (`open_diags`), data identifiability (`open_diagi`) |
| Sandbox contents | full search history (`open_labh`) |
| Sandbox tools | evaluator fit (`open_labf`), fitted-model predict (`open_labp`) |
| Wording | neutral instructions (`open_labw`) |
| Cost | compact diagnostics and instructions (`open_labc`) |
| Second domain | gas-sensor drift classification (`open_labml`) |

## Later variants on top of the locked arms

A second round of variants builds on the base arms. Each variant keeps its base arm's code paths (`lean.BASE_ARM`) and adds one change.

| Variant | Base | Change |
| --- | --- | --- |
| `open_labq` | `open_labnl` | Analysis-only replies (`{"submit": false, "analysis": ...}`) run at once without using an evaluation; capped per evaluation and per search (a lower cap was also tried). |
| `open_labx` | `open_labnl` | System extrapolation check: refit the best program without each input's tails. |
| `open_labnlh`, `open_labnlhq` | `open_labnl` | `analyze` also receives the fitted predictions of every measured program (and analysis-only replies). |
| `open_labmca`, `open_labmcaq` | `open_labnl` | System mechanism account: leave-one-term-out refits of the best program and author-named candidate tests. |
| `open_labparam` | `open_labnl` | Same view as `open_labnl`; label for an evaluator-setting run. |
| `open_aleq` | `open_alelab` | Analysis-only replies. |
| `open_aleinst`, `open_aleautoinst` | `open_alelab` | Program instrumentation: the program writes `W key=value` summary lines to standard error, shown per case as a trace (invited, or with a trace block in every program). |
| `open_aledelta` | `open_alelab` | Per-case change of the latest program against the best. |
| `open_alestub` | `open_alelab` | A default `analyze()` the author can run as is. |
| `open_alemfirst` | `open_alelab` | A forced analysis-only step before every evaluation. |
| `open_aleedit` | `open_alelab` | Find/replace edits on a measured program instead of a full rewrite. |
| `open_alemca`, `open_alemcs` | `open_alelab` | Mechanism account for programs: system tests of author-named constant settings. |
| `open_alefirst` | `open_alelab` | The instructions ask for a complete, competitive first program, with the same first-program precheck and refund as `open_alefirst2`. |
| `open_alefirst2` | `open_alelab` | A separate first step: an EvoX-style prompt asks for a complete, competitive first program (free text, the program in a C++ code block; the last such block is taken). Before its first evaluation the program is compiled and run on the first 4 DEV cases; if it fails, the compiler or judge messages come back without scores and that decision is refunded, once per search. Later steps use the base arm's view and reply format. |
| `open_alefirst2e` | `open_alelab` | `open_alefirst2` plus find/replace edits on the best measured program instead of a full rewrite. |
| `open_alefirst3e` | `open_alelab` | `open_alefirst2e` with three independent first programs (above). |

Earlier arms in `ARMS` (`open`, `open_mech`, memory arms such as `open_mem`) come from the predecessor study of cross-search memory on combinatorial optimization; they are kept because the hook and view share code with them.
