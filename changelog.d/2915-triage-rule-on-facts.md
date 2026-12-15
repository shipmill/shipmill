### Changed

- The triage read's gate (UNTRUSTED, UPSTREAM, NEEDS_DECISION, DECIDED, VETOED) reads each issue's `model.ItemFacts`, not its comments' text: the facts now carry a veto, a handled veto, a relay's login and whether it vetoes, whether an author is a Bot, and a config upgrade's id, and the item cache's schema is 2 (#2915)
