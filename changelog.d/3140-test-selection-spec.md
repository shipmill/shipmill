### Changed

- Spec 164 has shipmill's own pull-request CI run only the tests its change can reach, by a test map built on main from per-test coverage, file reads and spawns, plus a set that always runs; every push to main, every release and a run started by hand still run the full suite, and a failure the selection missed shows on main's full run as a `selection miss` (D-212) (#3140)
