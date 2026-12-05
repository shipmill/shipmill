### Changed

- The test that gh_call skips its own wait on a read the gh budget shim already ran again (S-011-23) now takes the shim's line from the shim's own retry instead of a hand-typed copy, so a change to that line's wording fails the test (#2234)
