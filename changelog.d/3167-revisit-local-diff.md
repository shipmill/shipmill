### Fixed

- Triage: a postponed issue with revisit paths comes back only when a stable release changed one of them, also when the releases since changed 300 files or more, past what GitHub's compare lists: `state triage` and `items show` list the changed files from the checkout's own tags, and ask GitHub only when the checkout can't answer (#3167)
