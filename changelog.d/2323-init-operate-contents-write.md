### Fixed

- `shipmill init --operate` writes `contents: write` on the operate job where a push environment (`deploy = "push"`) sets `health`, whose rollback moves `shipmill/rollback/<env>`, so `shipmill doctor`'s `operate` row no longer warns about the file init just wrote; every other config keeps `contents: read` (#2323)
