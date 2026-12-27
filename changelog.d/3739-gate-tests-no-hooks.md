### Removed

- `shipmill gate` no longer tests the delivery hooks before a session: its `HOOKS_FAILED` action and the host's `hooks_failed` pause are gone, and `gate --json` holds `hooks` as null. `shipmill doctor` still runs the full self-test, and is now the only place that shows hooks switched off in the settings or failing on one host. A pause or a journal line an earlier release left stops no gate and still reads in `shipmill history` (D-239, #3739)
