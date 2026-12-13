### Added

- `shipmill decision note <n> --by <login> --text "<choice>" [--until "<condition>"]` records a maintainer's choice made in a session on an item with no needs-decision question, under its own `<!-- shipmill:decision-note -->` marker; `triage_state.py` and `intake_state.py` give the item's row `decided`, so triage and intake don't propose its declined or deferred work again before its condition holds (spec 144, D-181) (#2726)

### Changed

- `shipmill gh` reads a relay's needs-decision question before its grammar: a relay on an item with no question is refused once, for the question, and the refusal names `shipmill decision note` (#2726)
