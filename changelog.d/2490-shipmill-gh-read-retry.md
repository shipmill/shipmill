### Fixed

- `shipmill gh` follows the retry policy: a read that meets a 5xx or a cut connection runs once more after 5 s and prints its output once, a rate-limited single-page `gh api` read waits up to 60 s, and a write that fails on a transient error runs once and says it may have gone through, naming the read to check first; from a terminal, and for a `--paginate` or `--watch` read, gh runs as before (#2490)
