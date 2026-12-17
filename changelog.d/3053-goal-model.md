### Changed

- The item cache moves to schema 22, with a table of the direction's goals and one of the direction files' blob SHAs they were read from, so an older cache is rebuilt once; a goal of the direction gets an item reference, `owner/name G-n`, and a state derived from the cache alone, ahead of `shipmill items show G-n` (#3053)
