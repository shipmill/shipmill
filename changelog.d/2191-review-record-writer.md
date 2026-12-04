### Changed

- `shipmill review record` takes a required `--writer <session id>`, checked before any GitHub read, writes it as `<!-- shipmill:writer <id> -->` after the verdict's marker and the findings line, and exits 2 writing nothing when a commit of the pull request names that session in a `Shipmill-Session:` line, when its commits can't be read, or when they reach GitHub's cap of 250 (spec 118) (#2191)
