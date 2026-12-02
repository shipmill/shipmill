### Changed

- Gate: tier 4 and tier 6 reads no longer build the goal report (`retro.py gather --goals`), which they ran only to learn which plan issues are untrusted; the sweep alone builds it, and a sweep whose gather fails reads the last good report kept in the state folder, saying `goal report stale:` in the gate's log, instead of failing the tick (D-125, #2021)
