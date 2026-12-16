### Changed

- A relayed answer and a decision note are now one marker each under its visible line, `relay` and `decision-note` (spec 160 section 2): `shipmill decision answer`, `decision veto`, `goal-plan answer`, `project` and `opportunity` write the relay's keys from their flags in place of the `Decision by` header, the answer line, `Basis:` and the `answers` line, `decision note` writes `choice` and `until` as given, and the triage, intake, merge gate, retro, credit and metrics readers count a relay or a note from its marker alone, so a relay's option 1 is the recommended option (#2960)
