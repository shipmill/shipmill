### Changed

- `items show` names no cache age: its answer drops the `cache` field in JSON and text (`model.CacheAge` and `model.RowAge` go), a cache that opened read-only is said on stderr instead, a closed node's text reads `closed` in place of `none none`, a pull request's null state prints no `none`, and `--view members` of a root with no member prints `members: none` (D-216) (#3177)
