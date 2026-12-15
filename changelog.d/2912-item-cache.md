### Added

- Item cache, part 1 of spec 158: `model.ItemFacts` (held by `model.Item` as `facts`), `model.LinkKind`, `model.Known`, `model.ItemSource` and `model.derive`, which derives an item's readings from its facts, the gate's own state and the clock; `model.GoalRef` moves from `item_status` (#2912)
