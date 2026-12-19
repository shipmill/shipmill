### Changed

- Spec 163 adds `shipmill items show N --view tree|take|waits|waited-by|members`, each a pure function from spec 162's graph to a subgraph that answers one question, printed by the graph's own `--json` or text format; `tree`, the whole graph, is the default (D-214, #3122)
