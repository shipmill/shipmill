### Changed

- Product intake reads a maintainer's typed answer only once a session has read it and recorded the reading with `shipmill readings record`: a plan's `accept`, `decline`, `hold until`, `answer by` and `propose`, a project's `stop: <reason>` and `continue`, an opportunity's `accept G-n`, `accept new goal` and its decline reason now count through the reading's `answer=`, `works=`, `except=`, `until=`, `answer_by=`, `goal=`, `new_goal=` and `why=` keys, and the typed line alone answers nothing; a relayed answer reads as before (#2960)
