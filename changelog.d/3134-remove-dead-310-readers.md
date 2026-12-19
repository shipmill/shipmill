### Removed

- Internal functions nothing called any more: the Python 3.10 config readers the package no longer uses (`config_values_310`, `deploy_autonomy_310`, `milestone_lanes_310`, `release_mode_310`, `landing_branch_310`, `plain_changelog`) and a few orphaned helpers (`_item_labels`, `_question_zone`, `by_bots`, `job_plist`, `runs_no_pr_ci`, `specs_at`, `window_hold`), with the tests that covered only them; no command's behaviour changes (#3134)
