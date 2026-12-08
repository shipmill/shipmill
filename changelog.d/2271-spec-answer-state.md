### Fixed

- `shipmill status --item` and `decision answer`'s state line read a spec pull request whose answer doesn't take every recommendation as the spec revised in the pull request and asked again, held by the agent (`to build`), as `pr_gate.py` judges it (D-49), not `to land` (#2271)
