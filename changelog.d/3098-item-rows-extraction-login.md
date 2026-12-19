### Fixed

- The item cache records with each item's row the `--bot-login` its facts were extracted with and the extraction's version, and a reader of another login or version reads the item again rather than serving the row or following its links, so a row read with no App login, where an outsider's body pasted with shipmill's marker counts as shipmill's own, no longer gives the gate a dependency from it. The cache's schema is raised to 25, so it starts empty once (#3098)
