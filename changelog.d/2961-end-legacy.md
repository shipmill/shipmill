### Changed

- Spec 160 part 4 ends the legacy text: no parser of the old spellings remains, and a text of shipmill's own written before the marker grammar (the bare agent line, before the cutoff) reads as no marker and holds its item as the new `LEGACY` state until triage reads it afresh; `pr_gate.py` holds a pull request naming one (`LEGACY_TEXT`), and a veto of a legacy decision counts until the cutoff plus 168 hours (D-199) (#2961)
