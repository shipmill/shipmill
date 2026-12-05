### Added

- Spec 119 sets how every change carries its origin (a gate session, a person's steered session, or by hand) as `Shipmill-Session` and `Shipmill-Origin` lines that `shipmill gh pr create` requires and `shipmill gh pr merge` writes as trailers of the merge commit, and how `metrics.py` splits each repository's merges by origin in a Merges by origin measure (#2039)
