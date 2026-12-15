### Changed

- The triage read's holds (Depends on lines, trusted hold sentences, blocked-by relations and sub-issues, and the agent's newest hold that HOLD_UNLINKED reads) come from each issue's `model.ItemFacts`, not its body's or comments' text: the facts now carry the forge's blocked-by relations and a body's Depends on lines as references, malformed line numbers and unfilled placeholders' keys, and the item cache's schema is 3 (#2921)
- An issue's hold named in two spellings of one repo (`o/r#4` and `O/R#4`) is one hold, as GitHub's names ignore case: the text rule read the spelling it had no state for as open, and kept the issue BLOCKED once the hold closed (#2921)
