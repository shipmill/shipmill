### Added

- `shipmill status --item` prints a `merge:` line under each `pr:` line, and a pull request item its own, saying who may merge it: its author for a draft, the maintainer with their own `gh pr merge` command where no gate runs, a zone is at `never`, or land waits on `shipmill-ready`, a gate session once its question is answered, or a gate session when land is `act`; the zones are `decide classify --pr`'s at `origin/HEAD`, never the pull request's (D-48), and a checkout that can't read them prints `merge: unread: <why>` with the fix (#1986)
