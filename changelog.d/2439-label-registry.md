### Added

- `shipmill.label_registry` holds one record for every label shipmill reads or writes, from spec 128's survey of main, with each record's meaning, writer, readers, whether `docs/install.md` names it, color, description, former descriptions, when a repository wants it, and whether it is deprecated, plus `rollout:high` and `full-ci` as examples of a repository's own labels; lookups go by name, prefix and config key. Nothing reads it yet, so no label on GitHub changes (#2439)
