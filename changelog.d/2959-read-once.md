### Added

- `shipmill readings record N --of ID --edited T key=value...` records how a session read a person's comment or body, once, as a `read` marker under its visible line in the item's one readings comment by the App, replacing the text's earlier reading and dropping those of deleted comments; `shipmill readings show N` (`--json`) prints each text owed a reading with its reading or `unread` (#2959)
- The model's prose rule gives an item `UNREAD`, held by the agent, for a trusted person's text with no reading bound to its edited time and version, and `MARKER_MALFORMED` for a malformed marker line of shipmill's own; it is not wired into the triage read until spec 160's third pull request (#2959)
- github-issue-triage, github-pr-triage and product-intake read every unread text once and record it, and an implement verdict carries its `verdict` marker beside its `Triage:` text (#2959)
