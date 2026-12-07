### Added

- Spec 130: the gate's walk alone decides whether build work starts, from one start predicate in code with a clause per hold (blocker, spec gate hold, revert hold, veto window, stack, claim, `wip`, questions); `queue` and `status --item` name the clause that holds an issue, a stack starts only on a base that waits on no answer, and the list read runs whatever `[agents] state_labels` says; `docs/state-model.md` 3.2 corrected to match (#2352)
