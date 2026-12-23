### Fixed

- A veto relayed with `shipmill decision veto` on a pull request now reads as the maintainer's own in the watch and in `items show`, open or merged, as `pr_gate.py` already read it (D-103) (#3382)
- A maintainer's comment on a pull request that answers its question in their own words now goes to a session to read, instead of the pull request still waiting on the maintainer; one on a merged pull request after its decision, which may be a veto, reads `VETOED` as on a closed issue (#3384)
