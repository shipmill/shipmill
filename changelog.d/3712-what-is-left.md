### Changed

- `shipmill` with no command, an unknown command, an option it doesn't have or the dropped `queue` answers with the refusal object every moved command prints, exit 2, and `shipmill --help` lists every command in one list with its line; none of these, nor `--version`, loads the old CLI, and `python -m shipmill` answers as `shipmill` does (S-175-29, #3712)
- Every command reads `.github/shipmill.toml` by one reader: a config with a removed or an unknown key, or without a key it must have (`name`, `mode`), now stops `shipmill gate`, which names the key and the fix, and with `--refresh` goes on at the first tick after the fix is merged; `shipmill gh` and `shipmill pr open` read past a removed key and say so, a write refuses a key of `[agents]` no release knew, and a fault in another table stops neither (S-175-27, D-247, #3712)
- `shipmill upgrade --apply` checks the edited config before it writes it (S-175-27, #3712)

### Removed

- `[agents] credit` has no effect any more: a merge names who decided it only with `[agents] author` set to `"app"` or `"decider"`, so set that in its place (S-175-27, #3712)

### Fixed

- Triage: a release proposal issue that the release workflow closed itself no longer reads `SUSPECT_CLOSE` among the recent closes (S-175-28, #3057)
