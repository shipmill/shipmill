### Changed

- Tests never monkeypatch (D-208): ruff's TID251 bans `pytest.MonkeyPatch` and `mock.patch` under `tests/` and a test fails on the fixture's name, and the last 19 uses now pass the environment, the folder or the gh read in, through new defaulted parameters of `status`'s git, `record_facts` and `run_chains` (#3049)
