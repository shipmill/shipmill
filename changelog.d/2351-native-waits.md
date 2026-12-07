### Added

- Spec 126: every issue-on-issue wait becomes GitHub's blocked-by relation where the forge allows it (`shipmill link --migrate`); a wait left only in a `Depends on` line keeps the line as its source and its issue carries the code-written `text-wait` label, so the list read reads only those bodies; the spec gate hold reads from the spec pull request's `Spec for #N` line; the `blocked` label is deprecated; `docs/state-model.md` corrected to match (#2351)
