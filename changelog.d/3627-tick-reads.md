### Changed

- `shipmill script precheck` prints one JSON object with `ok`, `command` and `outcome` off a terminal, as the other moved commands do, and refuses a missing or malformed `--kept` file by name; the gate's pre-check and its read token moved into v2's layers, with the same calls to GitHub and the same decisions (#3627)
