### Changed

- shipmill's own commands follow a naming rule, D-260: `<entity> <verb>`, the entity in the singular, with one group for each entity. A test refuses a new group with a plural name and a new command under `script`; the names that were there before it stay (#3834)
