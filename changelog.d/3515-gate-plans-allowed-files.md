### Changed

- The merge gate, `shipmill triage verdict` and `shipmill pr open` read plans, allowed files and closing keywords by the same modules (#3515)
- `shipmill triage verdict` refuses, with `FILES_UNREADABLE`, a `--files` path that names a folder of the default branch without its slash (#3335, #3203)
- A file outside the issue's allowed files stays held, and the merge gate now gives the `shipmill decision ask` command that asks the maintainer about the files (#3317)

### Fixed

- The merge gate's line for a held file says when an allowed path is a folder named without its slash, and how to write it (#2829, #3335)
- The design gate lists `docs/decisions.md` in the verdict's `Files:` when the answer will be recorded there, so the pull request that records it isn't held (#2902)
