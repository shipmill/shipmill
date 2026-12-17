### Added

- Spec 161's answer and presenter, not yet used by a command: `model.ItemAnswer`, what `items show N` will print (what the item is, who holds it, what is needed and by when, then its chain, `conditions`, `step`, `start`, walk reading, stored verdict and the cache's ages), the output model `src/shipmill/views.py` that declares which fields text shows, and the generic renderer `src/shipmill/present.py` (JSON off a terminal, text on one, `-v` for every field); the item cache's read takes a `list_age` apart from its `max_age` (#3046)
