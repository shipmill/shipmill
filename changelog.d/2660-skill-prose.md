### Changed

- github-issue-triage leaves the start of build work to the gate's start predicate: a gate session stacks only on a base its prompt's `Stack on:` lines name and counts no `[agents] wip` room itself, and a session the gate didn't start builds only when `shipmill status --item N --json` reads an empty `start.holds`; spec 130 is built (#2660)
