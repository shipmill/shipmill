### Changed

- Spec 160 gives the `relay` marker the keys of a plan's, project's and opportunity's answer (`answer`, `works`, `except`, `until`, `item`, `release`, `reason`, `goal`, `new_goal`), gives `decision-note` the `choice` and `until` that `shipmill decision note` takes as given, through a new `text` key type that no reader decides on, and replaces a session's hand edit of a question's zone line to `answer=recommended|other` with the answer's `relay option=` or reading, keeping `needs-decision answer=` for migrated questions alone (#2960)
