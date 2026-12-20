### Added

- `shipmill items show N --view` and `items show G-n --view` print the part of the item graph that answers one question: `take` (will the gate take it), `waits` (what it waits on), `waited-by` (what waits on it) or `members` (what belongs to it), each a pure function from the graph to a graph that `--json` and `--text` print as they print the whole graph; `tree`, the whole graph, stays the default, so `items show N` prints what it printed before (spec 163, D-214) (#3122)
