### Changed

- `items show` runs from v2's `commands/` (spec 169, slice 6). Its JSON starts with `ok` and `command`, then holds the item graph as before, and its text is unchanged. An item that can't be read, or an item cache that can't open, now exits 2 instead of 1, and every refusal prints the refusal object on stdout, as each moved command does (#3361)
- `items show` reads `.github/shipmill.toml` strictly: a retired key such as `[agents] notify` or `remind_hours`, or a config with no `name` or `mode`, is refused by name; `shipmill upgrade` rewrites the retired ones. `claim N --build` and `progress N --holds` still take them (#3361)
