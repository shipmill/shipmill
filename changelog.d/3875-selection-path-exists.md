### Fixed

- A pull request's test selection keeps the tests that check a repository path exists, `tests/test_s176_applies_to.py` and `tests/test_s176_module_names.py`, whenever its diff adds, deletes or renames a file: such a check raises no audit event, so the test map never linked them to the path, and a moved module turned main red unseen (#3875)
