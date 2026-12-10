### Changed

- `watch_state.py --sweep`, and `--tier 5` and `--tier 7`, run only the reads their timed rows come from (`SWEPT_READS`, listed beside `SWEPT`): the release workflow's runs and plan, the open `shipmill-upgrade` issues, the upstream reports, the direction's state, and product intake's run, never the whole report's triage, pull request, tag and PyPI, milestone, incident, or hold reads. The rows are the same the full report gives in those states, and `sweep.json` keeps its format (#2494)
