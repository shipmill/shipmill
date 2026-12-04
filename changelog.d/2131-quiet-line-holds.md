### Fixed

- The gate's QUIET line counts a pull request labelled `needs-decision` as waiting on a decision instead of waiting to land, and one that conflicts with the default branch as conflicting with it, by its name, instead of waiting on CI; the change check's one query reads each open pull request's `mergeable` state for it, and `shipmill gate --json` and tick.json's `in_flight` add `decision`, `conflicting`, and `default_branch` (#2131)
