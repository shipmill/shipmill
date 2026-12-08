### Changed

- An agent's pull request whose plan says `Kind: fix` lands only when its merge record carries a `PROVEN fix` test proof: `shipmill review record --test-proof <file>` writes `test_proof.py --json`'s verdict as a `<!-- shipmill:test-proof <VERDICT> <kind> -->` header line, and `pr_gate.py` reads the pull request UNREVIEWED without it, while a trusted person's approval of the head still lands it; a `test_proof.py` call the `uv-run` hook refuses becomes a question for the maintainer instead of a "not run" line (D-155) (#2346)
