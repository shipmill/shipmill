### Fixed

- An `after_stamp` command with an unclosed quote and a `schedule` window whose zone is a path, such as `/UTC` or `../UTC`, are refused as config errors that say what was given and exit 2, where each ended in a bare `ValueError` (#3346)
