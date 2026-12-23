### Fixed

- GitHub calls: `gh issue close`, `issue reopen`, `pr close` and `pr reopen` with a comment given as `-c` never run again after an ambiguous failure, so the comment is posted once (#3343)
