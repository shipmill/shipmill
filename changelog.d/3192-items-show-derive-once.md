### Changed

- `items show N` asks the triage rule about each item once: its detail, reading and verdict come from the graph pass's derivation instead of a second derivation of N's drill, and an issue's start record reads its derivation's reading and context instead of asking the rule again. The answer is unchanged; a warm call takes about 0.1 s less (#3192)
