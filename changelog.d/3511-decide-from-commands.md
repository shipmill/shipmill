### Changed

- `shipmill decide classify` and `shipmill decide record` run from the v2 core (spec 171). Each prints JSON unless stdout is a terminal or `--text` is given, with `ok` and `command` beside the keys it had, and a refusal is a JSON object on stdout with exit 2. `decide classify` lists each config key shipmill doesn't know, a removed key included, under `refused` and judges by the rest, so such a key doesn't stop the merge gate's zone check, though a zone `[decisions]` misspells still does; `decide record` refuses one (#3511)
- `decisions.py add --zone` reads `[decisions]` with the same parser as every command, so its refusal of a malformed table is worded as theirs (#3511)
