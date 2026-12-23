### Changed

- v2's reads (spec 169, slice 4a): the nine modules that read shipmill's marks (`agent_marker`, `command_marks`, `item_marks`, `plan_marks`, `plan_rule`, `question_family`, `readings`, `thread_marks` and `verdicts`) are declared in `domain/`; each old module imports its names back, `readings.py` keeps `readings record` and `readings show`, and no command's output changes (#3403)
