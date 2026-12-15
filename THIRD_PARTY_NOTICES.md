# Third-party software and data

This repository contains only original code. It does not vendor any of the following; each is downloaded or installed separately and keeps its own license and terms.

- [LLM-SRBench](https://github.com/deep-symbolic-mathematics/llm-srbench) (data and problem definitions).
- [ALE-Bench](https://github.com/SakanaAI/ALE-Bench) (toolkit, problems and judge images).
- [FrontierCS](https://github.com/FrontierCS/Frontier-CS) (problems and checkers).
- [ShinkaEvolve](https://github.com/SakanaAI/ShinkaEvolve), EvoX and OpenEvolve through SkyDiscover, CORAL (with the Codex CLI as its agent runtime) and AgentDiscover, used only as external baselines through the adapters in `baselines/`. `baselines/openevolve/openevolve_default.yaml` is SkyDiscover's OpenEvolve defaults file with one setting changed.
