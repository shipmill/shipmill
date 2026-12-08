### Fixed

- A parent's check run that neither passes nor fails no longer lists closed holds as still open: github-issue-triage's comments give it a status-comment template, edited with `--status` so it changes no state, that names a hold's state only as `shipmill status --item <n>` prints it in the same pass, never from the issue's prose or an earlier comment, and the rubric's VERIFY_DUE row points at it (#2474)
