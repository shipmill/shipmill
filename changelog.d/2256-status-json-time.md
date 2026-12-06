### Changed

- `shipmill status --json` and the gate's sweep read faster: the full report runs triage_state.py from its start and intake_state.py (with spec 027's goal report) once the landing branch is fetched, beside its other sections, and metrics.py reads the releases in the window, the merged pull requests, the batches of deciders, and the counted issues' comments six at a time, with the deployments and the incident and blocker issues beside them, and the goal report reads the merged pull requests beside the issues; the rows and their order are unchanged (#2256)
