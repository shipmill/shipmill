### Security

- `watch_state.py` reads an outsider's hold sentence on the App's draft pull request as no hold: a comment naming an open item keeps the draft AGENT_DRAFT_HELD only when an OWNER, MEMBER, or COLLABORATOR or the `--bot-login` wrote it (D-16), so an outsider can no longer stop the gate from resuming the draft (#2534)
