### Fixed

- Merge gate: a config on the default branch whose table is named almost `[agents]` or `[environments]` (at most
  two one-letter edits away, whatever the case, such as `[agnets]`) now stops the gate, naming the key and the
  table it was meant to be. Before, the gate dropped the table without a word and with it the questions for the
  zones, or the hold for an open incident. What to do: rename the table; the maintainer merges that fix by hand,
  since the gate reads the config too. Any other unknown table still stops nothing (#3816)
- Roles: a role of `[agents.roles]` named almost `maintainer`, such as `mantainer` or `maintainers`, is now refused
  by every command that reads the table, and stops the merge gate. Before, it loaded as another role, and the gate
  took every admin of the repository for the maintainer. What to do: rename the role to `maintainer`, or give a
  role that is meant to be another one a name more than two letters away. Other role names load as before (#3838)
