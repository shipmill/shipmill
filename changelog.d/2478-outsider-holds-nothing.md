### Fixed

- `triage_state.py` reads an outsider's hold sentence or `Spec for #N` pull request as no hold on a trusted issue: a pull request's spec-gate hold and its SPEC_REFUSED close, a hold sentence, and an agent-marked comment asking for a link count only from an OWNER, MEMBER, or COLLABORATOR or the `--bot-login` (D-16), and the timeline query reads each cross-referenced pull request's author association; an outsider's pull request that closes the issue still reads it IN_PROGRESS (#2478)
