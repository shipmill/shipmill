### Changed

- A headless `shipmill gate` that reads the plugin list and finds no shipmill install that applies to the checkout starts no session: the tick ends `PLUGIN_MISSING` with the install command as its fix and exits 2. It pauses no other gate, and the next tick starts sessions again once the plugin is installed (D-244, #3739)

### Removed

- `shipmill gate` no longer tests the delivery hooks before a session: its `HOOKS_FAILED` action and the host's `hooks_failed` pause are gone, and `gate --json` holds `hooks` as null. `shipmill doctor` still runs the full self-test, and is now the only place that shows an install without its hooks, hooks switched off in the settings, or hooks failing on one host. A pause or a journal line an earlier release left stops no gate and still reads in `shipmill history` (D-244, #3739)
