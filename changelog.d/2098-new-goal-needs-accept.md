### Fixed

- `shipmill queue` and `status --summary` read an opportunity under the App's goal proposal as accepted for a new goal only when product intake reads it answered `accept new goal`, as `status --item` does: the watch's `--open-items` read now carries the accepted opportunities' `OPPORTUNITY_STATE` row from the intake read it already makes, so an unaccepted opportunity, or one accepted into a goal, linked under the proposal keeps its own reading (#2098)
