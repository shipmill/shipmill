### Fixed

- `shipmill queue` and `status --summary` read an opportunity accepted for a new goal as `status --item` does: one whose goal proposal is open waits on your answer to that proposal, with `accept` unset, and one whose proposal is still to open, or that names no open goal, is a session's; an opportunity still waiting for its answer keeps `accept: opportunity`. They read it from the facts they already hold, its parent goal proposal and the PLANS row, with no read per item (#2068)
