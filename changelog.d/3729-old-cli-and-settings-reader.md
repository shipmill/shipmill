### Removed

- `shipmill deprecations` and `shipmill script gh-call` are gone, and with them the reader that kept a config loading with a removed key: a command that reads `.github/shipmill.toml` stops with exit 2 on a key shipmill doesn't know, naming it, and `shipmill upgrade` lists the edit that takes a removed key out. The merge gate and `shipmill gh pr merge` read past such a key and name it, and the writes read past a removed one (S-176-4, S-176-5, S-176-7, #3729)
