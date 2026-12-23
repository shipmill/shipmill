### Changed

- v2's core, build 4 (spec 166): the goal, the direction's reads, the goal's state and the item graph are `domain/` modules, with the graph's filters and their walk (`items show --view`), the release lane and the version; a goal's end is typed fields, its date and reason, which the item cache keeps as such (its schema moves to 26, so the cache is read again once); `views.GraphView` is `ItemGraphFilter`; the old modules import each name back, and no command's output changes (#3270)
