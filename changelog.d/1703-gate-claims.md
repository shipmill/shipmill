### Added

- `shipmill gate` honours the issue claims of spec 102: its walk takes a subject another holder's live claim holds, naming the claim on an UNCHANGED tick; a launch claims each subject as `gate <session id>` before the session starts, and with every subject claimed meanwhile decides QUIET; the session's env carries `SHIPMILL_CLAIM_HOLDER`, a still-working tick renews the claims, the tick after its end releases them, and `cursor.json`'s `claims_until` makes a lapsed claim a change (#1703)
