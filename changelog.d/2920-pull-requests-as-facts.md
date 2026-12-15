### Changed

- The triage read decides the states an issue's pull requests give (IN_PROGRESS, AGENT_DRAFT, AGENT_DRAFT_HELD, NEEDS_PR, DONE_NOT_CLOSED, SPEC_REFUSED, and BLOCKED on a standing revert) from the issue's facts: each linked pull request's link, spec line, author, draft, labels, merge and close, and the revert marks of its comments, none of their text; the item cache's schema rises to 3 (#2920)
