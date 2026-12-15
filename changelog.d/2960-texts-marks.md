### Changed

- The item cache keeps each body and comment's native facts in a `texts` table and its markers in a `marks` table, read back through the marker registry, so a kind or key a newer shipmill adds raises no schema; `shipmill items show` names a marker of a kind or key it doesn't know (#2960)
