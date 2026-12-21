### Changed

- Landing: an accepted `scope` answer is no longer asked again after a review fix or a conflict-resolving merge of main that touches only files the answered head already changed. Until the new head's independent review is recorded the pull request reads UNREVIEWED instead of NEEDS_DECISION, so nothing is asked; once the review passes it reads `answer carried over from <sha7>: no file beyond the answered ones, and the review of <sha7> passed`, and a refusing review asks again (#3292)
