### Fixed

- Product intake counts a goal plan's plan pair (`plan goal=G-n`) only in shipmill's own text (D-62, S-160-6), as `items show G-n` reads it from the item cache: a pair a person typed into a `goal-plan` issue is prose, so that issue is a request for a plan, not a plan. `goal-plan answer ... accept` and `link`'s goal-plan read follow the same rule
