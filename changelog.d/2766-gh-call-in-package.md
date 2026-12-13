### Changed

- `gh_call.py`'s logic, the one way shipmill runs gh, moves as it is into the package module `shipmill.scripts.gh_call`, typed under strict mypy (spec 148, S-148-4): `skills/github-ship-watch/scripts/gh_call.py` keeps only the guard and a shim, so a skill script that loads it by its path gets the package module's names as the same objects and its rebindings, `shipmill.gh_call` imports the module instead of loading the script, and `shipmill script gh-call` calls its `main` in process; no retry, wait, or output changes (#2766)
