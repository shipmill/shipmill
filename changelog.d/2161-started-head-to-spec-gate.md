### Fixed

- An accepted opportunity that became a started project head (labelled `project`, not `held`, with its open check issue) no longer reads ACCEPTED_INTO for good: `intake_state.py` reads it ACCEPTED, noted `project started: hand it to triage's spec gate`, so the watch's SPEC_DUE row hands it to triage until triage's newer verdict reads it HANDED_OFF, and its goal's plan is not asked again for it (S-106-32) (#2161)
