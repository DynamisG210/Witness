# Witness

**Witness: Thinking Is Cheap. Show Me the Evidence.**

Witness is a method for LLM-driven algorithm and equation discovery. It starts from one observation: with a strong model, a search system gains little by organizing *how the model thinks* (plans, hypothesis ledgers, mechanism maps, search control). It gains a lot by giving the model *evidence it cannot get by thinking*: measurements of real data and real programs, and a record of what was measured.

The author (the LLM) keeps a plain interface: each decision submits one complete program, which is measured once on the DEV panel. Around that loop Witness adds three evidence layers:

| Layer | What the system provides | Who decides what to measure |
| --- | --- | --- |
| **See** | Default diagnostics for the best (and latest) program: residuals by input for equations, per-case scores, run times and judge messages for programs. | The system |
| **Ask** | An analysis sandbox. With any decision the author may attach `analyze(...)`; the system runs it on the DEV data and the current best program's results in an isolated one-core sandbox and returns its output in the next state. It costs no evaluation. | The author |
| **Accumulate** | A lab notebook. Each analysis may carry a one-line purpose; the system keeps every purpose with the start of its output and shows the most recent entries. | The author, recorded by the system |

The search runs cold: no memory from earlier searches, one root program, the root plus 12 evaluations per search, and delivery of the earliest program with the best DEV score.

## Repository layout

```
witness/      method and task adapters (one import namespace; modules import each other by name)
  lean.py           author view: state, instructions and reply translation for every arm
  open_entry.py     hook that runs the search harness with the Witness view
  sr_analysis.py    analysis sandbox for equation discovery: analyze(X, y, pred, names)
  ale_analysis.py   analysis sandbox for program tasks: analyze(cases)
  sr_*.py           LLM-SRBench boards: builder, sandboxed evaluator, worker, verifier binding
  ale_*.py          ALE-Bench boards: builder, evaluator, worker, binding, sealed private evaluation
  at_*.py           AlgoTune boards: data preparation, reference timing, builder, judge service, analysis sandbox, test scorer
  fcs_*.py          FrontierCS boards: builder, evaluator, binding, sealed blind
baselines/    adapters for the external baselines (OpenEvolve, ShinkaEvolve, EvoX, CORAL; AgentDiscover optional) on the same boards,
              and Witness as a plug-in inside OpenEvolve and ShinkaEvolve
analysis/     pre-registered problem selection
configs/      pre-registered problem sets
docs/         method, protocol and harness notes
tests/        offline checks
```

See [docs/method.md](docs/method.md) for the layers and the arms that implement them, [docs/protocol.md](docs/protocol.md) for budgets, splits and delivery, and [docs/harness.md](docs/harness.md) for how the code plugs into a search harness.

## Arms

Every arm, including the ablations, is defined in `witness/lean.py` (`ARMS`). The arms that matter for the paper:

| Arm | Meaning |
| --- | --- |
| `open_naive` | Naive author: scores and the root, best and latest sources only. The plain baseline loop. |
| `open_llmsr` | LLM-SR style prompt at the same budget. |
| `open_diag` | Naive author + **See** (residual diagnostics), equation discovery. |
| `open_labd` | **See** + **Ask** (analysis sandbox), equation discovery. |
| `open_labnl` | **Witness, equation discovery**: See + Ask + Accumulate (300 characters × last 4 notebook entries). |
| `open_alediag` | Naive author + **See** (per-case diagnostics), program tasks. |
| `open_alelab` | See + Ask + Accumulate, program tasks (ALE-Bench, FrontierCS); base of the program-task variants. |
| `open_alefirst2e` | `open_alelab` with a dedicated first-program step (compile precheck on the first DEV cases) and find/replace edits. |
| `open_alefirst3e` | **Witness, program tasks** (ALE-Bench, AlgoTune): `open_alefirst2e` with three independent first programs instead of one. All three count in the 12 evaluations; the search continues from the best. |
| `open_toolnl`, `open_procb`, `open_procw`, `open_labfix`, `open_naive40k`, `open_labnl40k` | Controlled comparisons that change one thing at a time; see [docs/method.md](docs/method.md). |

The other arms are the ablations and variants listed in [docs/method.md](docs/method.md): process scaffolds, thicker system diagnostics, tools that operate the fitted model, and second-round variants of the base arms.

## Status

This is the research code that produced the paper's experiments. It runs inside a search harness (candidate admission, sandboxed evaluation, CPU leases, budget and provider accounting) that is **not part of this release**; `witness/open_entry.py` shows exactly where Witness attaches to it. A standalone runner is planned. Result tables will be added with the paper.

## Tasks

- **Equation discovery**: [LLM-SRBench](https://github.com/deep-symbolic-mathematics/llm-srbench) LSR-Synth problems (biology, chemistry, materials science, physics); out-of-domain NMSE on the benchmark's OOD split.
- **Heuristic programming**: [ALE-Bench](https://github.com/SakanaAI/ALE-Bench) Lite problems; private-set performance from the toolkit.
- **Program speed**: [AlgoTune](https://github.com/oripress/AlgoTune) tasks; speedup over the reference solver on the official test instances.
- **Algorithmic problems**: [FrontierCS](https://github.com/FrontierCS/Frontier-CS) algorithmic track with a local judge.

Datasets and toolkits are downloaded separately under their own licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Model

All runs use `gpt-6.2-sol` at `reasoning.effort=low` for the author and for every baseline role, and check the provider's reported model and effort on every response. The effort-scaling diagnostic sets `MECH_OPEN_EFFORT`; the model-generation diagnostic sets `MECH_OPEN_MODEL`.

## License

MIT. See [LICENSE](LICENSE).
