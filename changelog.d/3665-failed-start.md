### Fixed

- A tick of `shipmill gate` whose session can't be started no longer hides the item: the next tick walks to it again (#3665), its claims are released at once instead of an hour later (#3676), and a session the same tick had already started gets its end in `shipmill history` (#3675)
