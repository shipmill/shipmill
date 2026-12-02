### Changed

- Retro: `retro.py gather` holds the host's report lock (`$XDG_CACHE_HOME/shipmill/locks/report.lock`, else `~/.cache`'s), so one goal report runs at a time on a host; a second waits for it and, after 10 minutes, exits 2 naming the holder's repo and pid. A `gh` read of `retro.py` or `metrics.py` that GitHub refuses with its secondary rate limit waits 60, 120, then 240 seconds before failing, while a primary-limit refusal still fails at once (spec 112) (#1935)
