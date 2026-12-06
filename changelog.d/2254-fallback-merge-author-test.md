### Changed

- A test now proves that an assisted merge falling back to the App (S-051-9) drops the pull request's opener from its `Co-authored-by` trailers, as autonomous mode does, though assisted mode's read kept the opener among the deciders, so removing that filter fails the suite (#2254)
