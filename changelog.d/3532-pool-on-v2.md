### Changed

- `pool review`, `pool propose cluster` and `pool take` run on the v2 core. Their JSON is one flat object: `command` for `operation`, and the fields that were under `result` beside it. `pool review` gives the repo as `repo`; `pool take` gives the item it wrote on as `item`, its zone as `zone` and `zone_level`, and `resumed`. The settings are the default branch's, a repo with no `.github/shipmill.toml` there is refused, and a command that would write asks for its identity before any read of GitHub (#3532)
- `pool take` writes a cluster's links by the operation `shipmill link` runs, as relations alone: one the forge refuses is `LINK_REFUSED`, where it left a text record that the next review read as a link someone had removed. A decided comment mentions the maintainer in lower case (#3532)

### Fixed

- A `pool take` that fails between two writes is finished by the same command run again: `written` names what landed, and the proposal stays open in the record until the last write, where the retry answered `PROPOSAL_UNKNOWN` and the comments were never posted. A close or a link that someone else made is still `PROPOSAL_STALE` (#3532)
- A `pool review` whose run comment failed after it rewrote the record writes its proposals' lines on the next run (#3532)
- `pool take` refuses a duplicate whose two issues were linked since it was proposed (#2776)
- The declines and the events of a closed `Pool review` record still count, so a new record doesn't propose again what the maintainer declined (#2776)
- The line a duplicate cites is cut at 300 characters, so 30 proposals fit the record's body, and a code span that most issues hold no longer makes the review compare every pair (#2776)
