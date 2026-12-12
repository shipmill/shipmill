### Added

- Spec 139 and D-175: a headless gate session loads the repo's settings alone (`--setting-sources project,local`), and the gate carries the user's hooks, deny rules, model, env and `shipmill@shipmill` plugin entry into its own `--settings`, so no thread loads the person's own skills, `CLAUDE.md` or memory (#2690)
