### Changed

- v2: `shipmill gh`, `decide classify` and `decide record` read GitHub through v2's modules, and spec 174, the release commands' move, is built. `decide classify` given paths alone, or a change whose zones ask for no production record, now runs without `gh` installed. Where `gh` is missing and one of the two `decide` commands needs it, the refusal is `gh is not on PATH` with how to install it, as every other moved command says it (#3700)
