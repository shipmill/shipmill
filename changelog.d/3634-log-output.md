### Changed

- v2's command frame can print a command's own record for `--json`, and its errors as lines on stderr, for a command whose output a log keeps. No command uses either yet; `shipmill gate` does when it moves (#3634)
