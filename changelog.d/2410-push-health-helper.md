### Fixed

- The Operate section of `docs/release-lanes.md` no longer tells you to change `contents: read` to `contents: write` by hand: `init --operate` writes `contents: write` itself where a push environment sets `health`; doctor and init now read that condition from one place (#2410)
