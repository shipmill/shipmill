### Fixed

- `shipmill script fleet` `report`, `queue` and `overview` turn a repo's check that exits 0 or 1 but prints what fleet can't read into that repo's `REPO_ERROR` row, naming the step and the first line of the error, and still report the other repos, exiting 2; before, the whole run stopped with one `error:` line and no rows. A malformed fleet file, a bad argument or a login that can't be read still stops the run (#3446)
