### Fixed

- `shipmill status --item` on an opportunity accepted into a goal (spec 106) reads the state its accept names: ACCEPTED_INTO `G-<n>` waits on the goal's next plan, GOAL_PROPOSAL_DUE on a session to open the goal proposal, GOAL_PROPOSED on your answer to the proposal, NEEDS_GOAL on a session's question, where it read as waiting on the maintainer to accept or decline it; so `opportunity accept`'s closing `state:` line names it too. The watch's `--item` read gives it as a new OPPORTUNITY_STATE row (#2009)
