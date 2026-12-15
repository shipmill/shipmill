### Fixed

- `shipmill items show N` reads the items an issue's comments hold it on, and places a BLOCKED issue through what its note names, as `status --item` does: an issue held on an open pull request, or on an issue in progress through its pull request, gets that holder and chain, and an umbrella whose holds closed no longer reads them `unknown`. `--compare` reads `clears` past `status --item`'s state prefix (#2947)
