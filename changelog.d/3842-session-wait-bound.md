### Fixed

- One `shipmill gh` call waits at most 90 seconds in all, its gh helper's waits and a write's wait for its turn included, so it ends before Claude Code's two minutes and says why. It could wait five minutes for a reset, then again in the helper, and be killed with no word. A reset further away exits 75 with its time, a write whose turn doesn't come in time isn't sent and exits 75 saying so, and the call ledger holds these waits, the turn's as `turn`; `shipmill budget spend` of an older version can't read a ledger with such a line (#3842)
