### Changed

- v2's core, two concepts phase 4.0 left in the old modules (spec 166): the label registry is `domain.label_registry`, its patterns `domain.grammar`'s, and the land window's one rule is `domain.window`; `label_registry.py` and `model.py` import every name back and declare nothing of their own, and no command's output changes (#3336)
