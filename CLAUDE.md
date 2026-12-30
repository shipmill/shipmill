# shipmill

Issue to release on GitHub: agent skills in `skills/` and the `shipmill` CLI and reusable
workflows that cut releases on lanes by policy. Public, MIT. shipmill releases itself with
its own workflows.

## Layout

- `src/shipmill/`: the package and CLI (`shipmill.commands.entry:run`)
- `skills/<name>/`: `SKILL.md` plus `scripts/`, `agents/`, `references/`; shipped in the
  wheel because the plugin's skills and the scripts' guards need them
- `.github/workflows/`: CI and the reusable release and operate workflows
- `.claude-plugin/`: the `shipmill@shipmill` plugin and marketplace
- `docs/decisions/` (one file per decision; `docs/decisions.md` says how the log works), `docs/specs/`,
  `docs/postmortems/`, `docs/flow.md`
- `docs/foundation.md`: the domain model in one place (the Foundation) and where a concept
  belongs (D-195); `docs/domain-inventory.md` has the detail
- A command's name follows the naming rule, D-260; `tests/test_command_names.py` checks its form

## Checks

Run what CI runs before calling a change done:

```bash
uv sync --locked
uv run ruff check src tests skills
uv run ruff format --check src tests skills
uv run mypy
uv run pytest -q -n auto
uv run shipmill spec check
uv run shipmill spec coverage
actionlint .github/workflows/*.yml
```

- actionlint is the official rhysd/actionlint release at the version `ci.yml`'s
  `ACTIONLINT_VERSION` pins (`brew install actionlint` or the release's binary), not
  actionlint-py, whose sdist build downloads the binary unpinned

- An agent runs the fast checks and the touched files' tests and leaves the full suite to the PR's CI
- Package code needs Python 3.14 and strict mypy
- A skill script is a guard and a command alone, its logic a package module (D-185): only those
  few lines must stay Python 3.10 compatible, standard library only

## Rules

- Every pull request adds its own changelog entry as a new fragment,
  `changelog.d/<issue>-<slug>.md`, holding a `### <heading>` and its `- ` entry (Keep a
  Changelog), and leaves `CHANGELOG.md` alone (spec 013); never write a version section by
  hand, the release workflow writes the fragments into it
- Check a change against every entry in `docs/decisions/` whose "Applies to" it touches.
  Change a rule by adding a new `D-N` that supersedes it, never by editing an old one
- A feature starts as a spec `docs/specs/NNN-<slug>.md` from `TEMPLATE.md`, merged before
  its build; a test that proves a criterion names its id (`S-NNN-1`)
- Prose calls the release automation shipmill, not "release bot" (D-3)
- Settings live in one file, `.github/shipmill.toml` (D-4)
- A test never monkeypatches (no `monkeypatch`, `mock.patch`, or attribute swap); it passes
  the dependency in, and package code gains a parameter defaulting to the real one (D-208)
- Work on a branch and land through a pull request; never push to `main`
- This repo is public: never reference private repos, customers, or paid features
