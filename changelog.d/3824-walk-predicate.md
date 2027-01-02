### Changed

- The gate's walk asks one `Predicate` whether a build row may start (the questions limit, the stack bases, the claim clause and the room under `wip`) and reads each tier's rows through one `read_tier`, so `walk` reads as the order of its steps; what the walk hands and what it reads from GitHub are unchanged (#3824)
