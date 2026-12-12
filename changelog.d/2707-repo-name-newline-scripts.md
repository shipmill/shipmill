### Fixed

- The skills' `fleet.py` and `specs.py split --repo` refuse a repo name with a trailing newline, such as `repo = "owner/name\n"` in a fleet file, as they refuse any malformed owner/name, instead of accepting it (#2707)
