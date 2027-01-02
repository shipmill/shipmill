### Changed

- Spec 009 (`shipmill status`) amends S-009-28 and adds S-009-66 to S-009-69: an open item's state and holder come from the item cache by the same derivation as `shipmill items show`, so what a session did shows before the gate's next walk; a hand given for an item's earlier state gives no retry for its present one; and `unplaced` becomes an object with `total` and `refs`, named in the text, which changes the JSON (#4040)
