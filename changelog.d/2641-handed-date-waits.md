### Changed

- A QUIET line's `handed:` part names the date of a time on another UTC day than the tick's, `until 2026-12-14 09:12 UTC`, so an idle hand due in days no longer reads as today; `tick.json`'s `in_flight.handed` entries carry `waits`, the item an idle hand waits on (null otherwise, and for an entry written before it), so `shipmill status` prints the same `until <owner/repo>#<N> changes` as the gate, and dates a time against the tick's own day, not the day it reads it (spec 138) (#2641)
