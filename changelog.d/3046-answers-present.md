### Added

- Spec 161's answers and presenter, not yet used by a command: `model.ItemAnswer`, `model.ListingAnswer` and `model.SummaryAnswer` (every key `status --item --json` carries under schema 2, plus `needs`, `due` and `cache`), the output model `src/shipmill/views.py` that declares which fields text shows, and the generic renderer `src/shipmill/present.py` (JSON off a terminal, text on one, `-v` for every field); the item cache's read takes a `list_age` apart from its `max_age` (#3046)
