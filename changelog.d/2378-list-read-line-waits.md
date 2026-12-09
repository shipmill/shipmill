### Added

- The list read (spec 123) now reads the waits of issues labelled `text-wait`: their bodies and the items their strict `Depends on` lines name that no blocked-by relation records, in one query per 100 of each and only when such an issue is listed, giving each a `Blocker` with source `line`, so the walk's due test wakes an issue when its text-only blocker closes as it does for a relation; an unfilled `{Bk}` or malformed line waits on an unknown item that never reads closed (S-126-10, S-126-11, S-126-12) (#2378)
