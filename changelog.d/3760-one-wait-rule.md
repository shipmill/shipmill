### Fixed

- `shipmill gate --dry-run --walk` and the tick's items now name the same `waits_on`, holder and chain as `shipmill items show`: an open issue waits on its not-closed blocked-by targets, shipmill's marks and its open sub-issues, which the triage read now prints on its line (`blocked_by`, `depends`, `sub_issues`), plus its IN_PROGRESS note's open pull requests and its grouped opportunity, so a held project's issue blocked by a postponed issue reads `postponed` in both, and `items show` counts a parent's open sub-issues too (#3760)
