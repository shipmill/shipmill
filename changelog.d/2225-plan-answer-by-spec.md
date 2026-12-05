### Changed

- Spec 094 (each open item's holder, why, and what clears it in one JSON) gives a goal plan's record in `shipmill queue --json` and `status --item --json` its answer date as a key of its own, `answer_by` (`YYYY-MM-DD`, or `null` on any other record), so a reader no longer takes it out of `why`'s prose; S-094-17 is added on #2225 and the schema stays 1 (#2225)
