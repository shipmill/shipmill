### Removed

- The readers' legacy text parsers are gone (spec 160 part 3e-3): the `Depends on`, revisit, `## Check`, verdict-word, decision-note, relay-grammar, plan-answer and `Spec for`/`Repairs:` regexes and their readers, with triage's UNFILLED and MALFORMED_DEPENDS states; a plan's accept or hold reads its relay's or reading's keys alone, and an AST check (S-160-21) keeps every reader's body read on the marker codec (#2960)
