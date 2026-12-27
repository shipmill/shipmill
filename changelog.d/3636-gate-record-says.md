### Fixed

- `shipmill gate` and `status`: a handed pull request's time on another UTC day names its date, `until 2026-12-14 09:12 UTC`, and `tick.json` keeps the item an idle hand waits on, so `status` prints the line the gate printed (#2641)
- `gate --dry-run --walk`, `tick.json` and `items show`: a waiting issue says what clears it, such as `NEEDS_PR: a pull request that closes it` or `IN_PROGRESS: #9 merging`, and no longer lists its linked pull requests there; the state's `note` keeps the list (#3128, #3131)
- `state triage --json` and the walk's listing: a self-found issue that only the maintainer's `+1` holds names the maintainer as its holder, not `nobody` (#3334)
- The rule that a pull request is handed again once its question is asked or answered is on record as D-240 (#3353)
