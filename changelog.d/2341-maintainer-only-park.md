### Fixed

- github-pr-triage parks a pull request only the maintainer may merge (`pr_gate.py` exit 7, a `never` zone): `pr_gate.py --park` labels it `role:maintainer` and assigns the maintainer role's users through `shipmill gh`, so the watch lists it as WITH_PERSON and the gate stops handing it to sessions that can only leave it (#2341)
