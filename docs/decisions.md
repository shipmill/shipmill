# Decisions

Rules the maintainers settled, each in a file of its own in [decisions/](decisions/), named by its number:
`decisions/D-<n>.md`. Triage designs and code reviews check every change against the entries whose
"Applies to" it touches. Change a rule by adding an entry that supersedes it, never by editing an old one.

`shipmill adr find <path or word>` prints the entries a path or a word falls under, `adr add` writes the next
one, and `adr check` holds the log to its format.
