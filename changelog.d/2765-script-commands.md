### Added

- Every skill script runs as a command of the CLI: `shipmill state triage|upstream|watch|intake|setup` for the state readers and `shipmill script <name>` for the rest (`script pr-gate`, `script specs check`), each with the script's arguments, output, and exit code; a script run on an interpreter older than 3.14 or without the package beside it hands itself to `uvx shipmill==<plugin version>` and that command, and the skills, the gate's session prompt, and the docs name the commands (spec 148) (#2765)
