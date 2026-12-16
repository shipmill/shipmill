### Changed

- Spec 160 drops its one-time `shipmill markers migrate` and the unmigrated repo's error (D-199): a legacy text of shipmill's own, its `agent` marker without a visible line, is read as holding nothing, its open items are triaged again in the grammar, and part 4 deletes every legacy parser instead of keeping them in `legacy_marks.py`; S-160-26 to S-160-28 are dropped and S-160-29 and S-160-30 rewritten (#2961)
