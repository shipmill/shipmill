### Changed

- A command's own pure logic now lives in a helper package beside the commands, `commands/_<owner>/`, which is never a command and which only its owners import (spec 170 section 3, D-226): the gate's load chart moves to `commands/_history/chart.py`, the eval case and a run's result to `commands/_evals/`, and the types of `states`' counts to `commands/_states/counts.py`, while the sums and labels only its text reads move to its view; `history --chart`, `states` and the `evals` commands print what they printed (#3452)
