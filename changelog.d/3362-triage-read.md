### Changed

- `state triage` reads an issue that shipmill's own `waits-on` comment holds as BLOCKED, with or without the `text-wait` label. It read HOLD_UNLINKED without the label, and NEEDS_PR or NEW in a read with no `--bot-login`. A project's check issue held that way reads VERIFY_DUE, CHECK_FAILED or WITH_PERSON once the item it waits on closes; it stayed BLOCKED (#3362)
- `state triage` takes a commit line that starts `Fixes #09` as closing issue 9, as the merge gate does (#3362)
- The triage read's rules live in `domain` and its reads of GitHub in `forge`; `state/triage.py` imports each name back (spec 169) (#3362)

### Fixed

- A comment whose id GitHub gives in a shape the model refuses holds its own issue UNREAD and no longer ends the whole triage read (#3108)
