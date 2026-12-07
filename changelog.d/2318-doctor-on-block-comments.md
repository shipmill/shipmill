### Fixed

- `shipmill doctor` reads a push environment's `on:` block past a comment at column 0 and a list written at the key's own indent (`on:` then `- push`), so it no longer warns that a valid workflow has no `push` trigger (#2318)
