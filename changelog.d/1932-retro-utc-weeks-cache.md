### Changed

- Retro: `retro.py gather`'s weeks start at a UTC midnight (this week runs from the midnight `--days` before today's to now), `metrics.py` gains `--since`, and a closed week's metrics are kept in the checkout's `<git-common-dir>/shipmill/metrics/` and read from there instead of from GitHub again, pruned after 60 days (spec 112) (#1932)
