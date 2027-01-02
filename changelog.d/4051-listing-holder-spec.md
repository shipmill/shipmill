### Changed

- Spec 149 is amended (section 7, D-271) so the gate's listing (`shipmill gate <owner/name> --dry-run --walk`) and the tick's items say whose move an item is by the rule `shipmill items show` uses, through one function: the holder of an item's first condition, else the holder its state names; a hand, a backoff, a running session or land observe no longer sets the holder, and `chain`, `root`, `clears`, `blocks` and `next.frees` follow the condition that gave it; `shipmill status` keeps its placement (D-270); spec 149 is `approved` again until built (#4051)
