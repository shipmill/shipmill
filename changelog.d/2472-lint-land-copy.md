### Fixed

- CI's lint step now runs actionlint on the local land job `init --caller --land-as-app` writes, `.github/workflows/shipmill-land.yml`, and a release workflow calling it, so the copy is linted on every pull request rather than only by a test that skips where actionlint isn't installed (#2472)
