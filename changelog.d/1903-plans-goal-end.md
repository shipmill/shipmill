### Fixed

- product-intake's `plans.py` reads a goal recorded as met or dropped (`. Met: <date>`, `. Dropped: <date>: <reason>`, spec 106) as a goal of kind goal, as `shipmill product check` does, instead of stopping on its horizon (#1903)
