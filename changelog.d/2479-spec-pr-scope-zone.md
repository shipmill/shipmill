### Fixed

- `shipmill decide classify --pr` reads a pull request that adds or changes a draft spec under `docs/specs/` as `scope`, or `accepted-spec` for accepted work, so `pr_gate.py` holds it until the maintainer's answer (or, at `notify`, the App's decided comment) instead of reading it READY; a spec built or stopped with no approval at the merge base reads `scope` too, while one already approved, built, or stopped there, and `TEMPLATE.md`, stay out of it (#2479)
