### Fixed

- The leak check no longer refuses a documentation URL whose password is a placeholder: one that is, in any case, exactly `password`, `passwd`, `changeme`, `secret`, or `example`, or only `x` characters, passes like `${TOKEN}` and `<password>`; any other literal URL password of 8 characters or more is still refused (#1940)
