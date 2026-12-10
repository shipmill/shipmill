### Added

- A test reads every label name in `src/`, `skills/*/scripts/` and the skills' prose (label constants, `--label`/`--add-label`/`--remove-label` values of a gh command, `label:` qualifiers, GraphQL `labels: [...]` filters, and a code span next to the word label) and fails, naming the file and line, for one the label registry doesn't cover by name, prefix or example (spec 128, S-128-5) (#2444)
