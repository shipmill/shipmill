### Fixed

- `triage_state.py` reads a closed issue labelled `needs-decision` as it reads an open one, NEEDS_DECISION while its question waits on a reply and DECIDED once a trusted person answers, its line marked `"closed": true`, instead of VERIFY_CLOSED, so the gate no longer hands a closed issue whose check question waits on the maintainer to a session on every tick; with `--trusted-only` a closed issue an outsider opened reads as before, and a closed issue without the label reads as before (#2455)
