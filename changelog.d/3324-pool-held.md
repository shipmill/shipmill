### Added

- `shipmill pool review --json` lists the self-found issues the triage read holds under `held`, proposes `held-stale` for one not updated for 30 days within the review's caps (least recently updated first), and notices a 30-day crossing from the list read alone; `shipmill pool take` closes a `held-stale` issue as not planned, with the decided comment and label at `notify` and `ask` (#3324)
