### Changed

- The gate's walk hands a build row (ISSUES NEEDS_PR or UNBLOCKED) only when the new start predicate, `src/shipmill/start.py`, holds nothing for it: an open blocker on the list read or in its start record, an open spec pull request, a standing revert, an open veto window or unanswered veto, another holder's live claim, or the `[agents] questions` limit. A held candidate is neither handed nor recorded, and the walk names each held candidate with its clauses (D-186, #2656)
