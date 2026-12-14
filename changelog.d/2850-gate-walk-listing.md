### Added

- Gate: `shipmill gate --dry-run --walk` lists every open issue and pull request with the walk's reading of it (status, reason, until, holder) and, for each pull request, pr_gate.py's verdict from one run; `--json` adds `"schema": 2`, `repo`, `checkout`, `totals`, `split`, and `items`, and `--view tier` orders the text by the walk's tiers (spec 141, #2850)
