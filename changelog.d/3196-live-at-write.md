### Added

- `shipmill claim N --build` reads N's start live from GitHub (its repo's list, N and its drill, the release hold) and takes the claim only when the start's take is yes with the action build; otherwise it writes no claim and exits 1, printing each entry of what holds it, or with `--json` the take. The claiming holder's own claim holds nothing, so a renewal with `--build` is not held by itself, and a pull request exits 2 after the read (#3196)
- `shipmill progress N --holds` appends what still holds N to its status comment, each open blocker and member with its state, holder and needs, read live from GitHub at the write rather than from the item cache (#3196)
