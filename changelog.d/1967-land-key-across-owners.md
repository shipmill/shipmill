### Fixed

- Landing as the App from a repository whose owner isn't `shipmill` is caught at setup instead of at release: `shipmill doctor`'s `landing` row fails when the release workflow sets `land-environment` on a job calling `shipmill/shipmill`'s `land.yml` from another owner, since GitHub passes `secrets: inherit` only within the caller's own organization or enterprise; `shipmill init --land-as-app` exits 2 for such a repository and writes nothing; and `land.yml`'s empty-key error names that owner rule as a likely cause (#1967)
