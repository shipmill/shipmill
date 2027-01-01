### Fixed

- `shipmill status` without `--fresh` reports a goal whose date passed after the last kept read of the goals as `overdue`, and its `next` asks for the goal's review instead of a plan, as `status --fresh` does; an overdue goal has the review alone in `next`, never a plan entry beside it (#3993)
