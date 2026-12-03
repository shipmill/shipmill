### Fixed

- `shipmill status` and `doctor` no longer flag a collaborator's own Claude Code pull request or comment as `AGENT_AS_PERSON`: the `Generated with [Claude Code]` line alone counts only on the host's own `gh` login (every such record stays flagged when that login can't be read), the `Triage:`, needs-decision, and agent markers still flag any person, and the warning names each record's author as `<url> (by @login)` (#1870)
