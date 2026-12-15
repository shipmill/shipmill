### Changed

- The triage read's `## Check`, check markers (check-failed, check-waiting, check-after), triage verdicts' `Revisit on:` lines and the postponed-label rule come from each issue's `model.ItemFacts`, not its body's or comments' text, and so do VERIFY_DUE, WITH_PERSON, CHECK_FAILED, a check-after's BLOCKED, POSTPONED, REVISIT, TRIAGED and NEEDS_PR; a hold's state and close time come from the hold's own facts, read through `model.ItemSource`, which now say how an item closed (completed, not planned, duplicate, merged or not); the item cache's schema is 5 (#2921)
