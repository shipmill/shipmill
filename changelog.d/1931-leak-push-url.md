### Fixed

- `shipmill leaks push` reads only what a push that names a URL sends: the commits the destination already has, by a configured remote with that URL or by the destination's own refs, are no longer read again, so an old finding on the default branch no longer blocks every later push by URL (#1931)
