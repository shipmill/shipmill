### Fixed

- `shipmill unlink --blocked-by` reads a home issue's private listed blocker through its product token, as `link` does, so `text-wait` comes off once every line left is recorded; spec 126 says either issue of a link can be the one the writing token can't read (#2603)
