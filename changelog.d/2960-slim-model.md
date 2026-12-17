### Changed

- An item's facts hold its comments' and body's markers, never a kind's payload: `model.Remark` keeps its native fields, whether it is shipmill's own, and its markers, `model.ItemFacts` its body's facts in place of its goal, depends, check, builds and evidence, and each reader reads a kind's keys from the opening marker; the item cache keeps texts and markers as rows (schema 21), a read that holds only an item's newest comments pages back or fails, and `items show` judges the App's own texts by its login (#2960)
