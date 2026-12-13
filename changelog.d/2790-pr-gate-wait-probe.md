### Changed

- `pr_gate.py --wait` polls cheaply between its judgments: conditional reads (`If-None-Match`) of each pull request, its head's check runs and commit statuses, and each base branch head's, which GitHub answers `304 Not Modified` while nothing changed, spending no rate limit; the full judgment (`gh pr view`, the thread and review GraphQL reads, the base's checks, the reviews, the compare: 4 GraphQL and 12 REST calls) runs again only once one of them moved, or at the timeout, so the verdict it prints is still a full judgment's (#2790)
