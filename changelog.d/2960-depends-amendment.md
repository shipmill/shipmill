### Changed

- Spec 160 now says where an issue's dependency goes when GitHub can't hold the blocked-by relation (the forge refused it, or the issue waits on a pull request): `chains.py link` writes shipmill's own `item depends=` pair in place of a `Depends on` line, `text-wait` flags it, and `shipmill link --migrate` retires with nothing migrated (#2960)
