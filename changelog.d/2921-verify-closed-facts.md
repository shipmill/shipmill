### Changed

- A closed issue's check rules (VERIFY_CLOSED) come from its `model.ItemFacts`, not its body's, comments' or closing commit's text: the facts of a closed issue now hold its last close (when, who, and the pull request or commit that closed it, by number or id) and its sub-issue count; the item cache's schema is 6 (#2921)
