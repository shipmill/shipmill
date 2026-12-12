### Fixed

- A headless session's bare `gh` follows the retry policy as `shipmill gh` does: the session's gh helper (and a tick's gh shim) runs a read that meets a 5xx or a cut connection once more after 5 s and prints its output once, and a write that fails on a transient error runs once and says it may have gone through, naming the read to check first; a `--paginate` or `--watch` read, a read of stdin, and a command from a terminal run as before (#2670)
