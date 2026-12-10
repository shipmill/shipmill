### Changed

- github-pr-triage's `pr_gate.py` takes its arguments, a runner for its gh and `uvx shipmill` calls, its checkout, and its output streams as `main(argv, execute=..., cwd=..., out=..., err=...)`, so its tests run the gate in-process with a stand-in gh instead of starting the script and a Python gh per call; run from the command line it reads and prints as before (#2513)
