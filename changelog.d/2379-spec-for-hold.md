### Changed

- `triage_state.py` holds a triaged feature issue on its spec pull request by that pull request's first body line, `Spec for #N`, with or without a hold sentence naming it: BLOCKED while it is open (no longer IN_PROGRESS when it also says "Part of #N"), and SPEC_REFUSED once it closes unmerged until a triage comment posted after its close decides again; the triage skill and `docs/flow.md` mark a hold with `shipmill link`, no longer the `blocked` label (S-126-13, S-126-14, S-126-17) (#2379)
