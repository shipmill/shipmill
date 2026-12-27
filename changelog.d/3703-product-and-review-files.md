### Changed

- `product check` and its edits (`add`, `edit`, `retire`, `measure`, `goal`, `held`, `serves`, `met`, `drop`), and `review check`, `add-rule`, `protect`, `set-cap` and `retire`, print one JSON object off a terminal, and a refusal as a JSON object on stdout with exit 2; on a terminal or with `--text` they print the lines they printed. `review show` prints Markdown unless `--json` is given, as before. They run in a git checkout only. The delivery hook and `state watch` read the checks' JSON, and a check that crashed is no finding (#3703)

### Fixed

- `review check`, `review show` and the edits of REVIEW.md read its sections as the merge gate does: a heading with closing hashes counts, and one inside a fence doesn't (#3541)
