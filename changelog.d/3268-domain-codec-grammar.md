### Changed

- v2's core, build 2 (spec 166): the marker registry and its codec are one module, `domain.codec`, with `config_marks`' kinds beside it; the ref, id, login, SHA, stamp, date and owner/name patterns and `RepoName` are `domain.grammar`'s, and the claim message's grammar is `domain.claim`'s; the old modules import each name back, and no command's output changes (#3268)
