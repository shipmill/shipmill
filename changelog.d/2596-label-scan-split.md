### Fixed

- The S-128-5 label scan splits a comma-separated flag value given as the next argument-list item (`"--label", "blocked,needs-decision"`), reads a quoted flag value in a gh command string and every code span of a list before the word "labels", and no longer reports a line past a one-line string with an escaped newline (#2596)
