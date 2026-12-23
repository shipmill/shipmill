### Changed

- v2's core, build 11, the last (spec 166, now built): `views.View` declares one view per result type, and `present` is a package and a generic renderer that imports only its own `Result` and `views.View`, escaping text with a table, not a regex; the item graph's text trees are its view's, `views.GRAPH`, and the still-open list `progress N --holds` writes is `progress`'s; no command's output changes (#3277)
