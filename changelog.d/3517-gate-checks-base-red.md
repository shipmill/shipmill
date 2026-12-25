### Changed

- `script base-red` prints one flat JSON object unless stdout is a terminal or the run is told `--text`: `ok` and `command` beside the keys `--json` gave (`state`, `branch`, `sha`, `failed`, `pending`, `rerun`, `candidates`, `repair`, `asked`). With `--text` it prints the lines it printed. It still exits 0 with a reading; a read that fails exits 2 with the refusal every moved command prints on stdout, where it wrote a `base_red:` line on stderr (S-171-17, #3517)
- `state watch` takes the default branch's reading as `script base-red` made it, no longer through its JSON. A reading that fails stops the watch with `script base-red failed: <reason>` (#3517)
