### Fixed

- GitHub budget: `gh event listen` is a read, so it no longer holds the bucket's write turn while it listens and a merge beside it no longer waits five minutes; `gh event subscription list` and `view` are reads too, `create` and `delete` stay writes (#3808)
