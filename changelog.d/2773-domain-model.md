### Changed

- One domain model module, `shipmill.model`, holds the one `Holder` (with spec 091's summary line as `Holder.line`), the open item record and the rules that place an item on its holder through its chain; `status --summary` folds that `Holder` instead of keeping a second one, and every output stays the same (spec 146, #2773)
