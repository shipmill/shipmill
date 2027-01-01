### Changed

- Who wrote an issue is one rule, read from its author and its marks alone, and one table names each kind of issue shipmill's own workflows open, with who holds it, its step and who may take it up (D-267, superseding D-30). `status`, `items show` and the gate's walk take the holder and the step from that row. Two states are new: `PROPOSED`, a release or a deploy shipmill proposes, which the maintainer starts or declines and no agent session takes up, and `INCIDENT`, an incident shipmill opened, which an unattended triage leaves to the gate's own incident row (#4027)
- `items show` reads an outsider's issue `UNTRUSTED` where the repository's gate runs unattended, as the gate's walk does, and `status` gives it to the maintainer to read, whichever host asks (#4027)
- A proposal counts as shipmill's own only where shipmill opened it with its label and pair: the watch no longer finds one by its title, and `script fleet queue` lists the deploy proposal the workflow's own token opened (#4027)
- `status --json` leaves `outsider` null for an issue of `github-actions[bot]` while no read says who wrote it (#4027)
- On a host without the key of the GitHub App in `[agents] app_id`, an issue that App may have opened reads `AUTHOR_UNKNOWN` in `items show`, held by nobody, and `status` counts it in `unplaced` and names `issue_authors` in `unread`, since neither can tell it from an outsider's there (#4027)

### Fixed

- A release proposal the release workflow opened no longer reads as an outsider's issue that triage owes a verdict: `status` lists it under what waits on you, with the command that starts the release (#4027)
- `status` gives no approve command for a deploy proposal that an outsider's issue only imitates (#4027)
- With a GitHub App configured, the item cache keeps the opening pair of an issue the workflow's own token opened, so a config upgrade's issue reads alike in the cache and in the live read (#4027)
