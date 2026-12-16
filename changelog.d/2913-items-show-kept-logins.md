### Fixed

- A warm `shipmill items show` no longer reads the host's login (`gh api user`) or the App's bot login (GET /app) each run: both are kept in the item cache's answers for D-196's hour, and `--fresh` reads them again (#2913)
