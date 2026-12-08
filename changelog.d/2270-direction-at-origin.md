### Fixed

- `intake_state.py` reads the direction as the default branch has it, at the checkout's origin/HEAD, and the working tree's only without one. A main checkout whose working tree lagged the default branch read an older `docs/product.md`, so a goal plan of a goal added since (G-9 to G-12) read PLAN_MALFORMED, dropped out of the watch's PLAN_STATE row, and `shipmill status --item` read it as waiting on the maintainer's answer with no date, before and after their accept (#2270)
