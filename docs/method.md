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

For program tasks (`lean.case_diagnostics`): per-case score, run time and judge status against the case's leading input parameters, plus the best program's judge messages.

### Ask: analysis sandbox

With any decision the author may attach the source of an analysis function:

- equations: `analyze(X, y, pred, names)`: DEV inputs, target, the current best program's fitted predictions and the variable names (`witness/sr_analysis.py`);
- programs: `analyze(cases)`: per-case inputs, outputs and scores of the measured programs (`witness/ale_analysis.py`).

The system runs it in a one-core sandbox (bubblewrap, a fresh cgroup, no network, no host files) and shows the first 1500 characters of its output in the next state. Analyses cost no evaluation.

### Accumulate: lab notebook

An analysis may carry a one-line `purpose`. The system keeps every purpose with the first 300 characters of its output and shows the last four entries as `analysis_notebook`. A fuller notebook (600 characters × 6 entries, arm `open_labn`) gave the same quality at about 17% more tokens.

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
| `open_alelab` | See + Ask + Accumulate | **Locked Witness, program tasks.** |

## Neighbouring variants that did not help

| Dimension | Variants | Outcome |
| --- | --- | --- |
| Author process | ledger, probe, mechanism space, deep batches, opening portfolio, mechanism notes, process arms | none beat the plain loop |
| Thicker system evidence | leave-one-term-out credit (`open_mca`), extrapolation checks (`open_diagx`), residual shape fits (`open_diags`), data identifiability (`open_diagi`) | none beat See alone |
| Sandbox contents | full search history (`open_labh`) | tie |
| Sandbox tools | evaluator fit (`open_labf`), fitted-model predict (`open_labp`) | worse |
| Wording | neutral instructions (`open_labw`) | tie |
| Cost | compact diagnostics and instructions (`open_labc`) | fewer tokens, lower quality |
| Second domain | gas-sensor drift classification (`open_labml`) | excluded: DEV does not track deployment there |

Earlier arms in `ARMS` (`open`, `open_mech`, memory arms such as `open_mem`) come from the predecessor study of cross-search memory on combinatorial optimization; they are kept because the hook and view share code with them.
