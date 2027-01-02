### Changed

- Status: `next` lists what the gate can take now first, in the gate's order, then what waits for a retry, the earliest first, so items waiting hours for a retry no longer fill the first entries; every `shipmill status` command the answer prints names its repository; a pull request in `next` and `waits on others` is linked as `/pull/N`; `running` says `no gate session (workflow runs not read; ...)` when the runs weren't read; and the text says a step its kind shares once, a wait for a retry that `next` shows once, and a goal's title in short outside `--section goals` (#4036)

### Added

- Status: `next` in `--json` has `now` and `waits_for_retry`, how many of its total can be taken now and how many wait for a retry, which the text's heading says too, and each item of `next` and `waits_on_others` has its `url`, as those of `waits_on_you` have (#4036)
