### Added

- The production rules give a pull request its waiting row from its facts, as `status --item` reads the watch row that names it (UNTRUSTED, NEEDS_DECISION, AGENT_DRAFT_HELD, PRS_PARKED WAITS_ON, WITH_PERSON and TO_MERGE), so `items show` places S-149-3's fixture on `triage.rules_of`; a pull request's facts now hold its assignees and whether its head is a fork, and `item_cache.StoredReads` keeps the answers to the rules' repo reads (tags, compares, decided pull requests, the direction) in the cache, so a warm reader reads no GitHub for them (item cache schema 11) (#2939)
