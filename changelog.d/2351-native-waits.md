### Added

- Spec 126: every issue-on-issue wait becomes GitHub's blocked-by relation where the forge allows it (`shipmill link --migrate`), a refused one keeps its `Depends on` line as its source, the spec gate hold reads from the spec pull request's `Spec for #N` line, and the `blocked` label is deprecated; `docs/state-model.md` 3.1 and 3.4 corrected to match (#2351)
