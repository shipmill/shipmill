### Added

- `shipmill link #P --blocked-by #Q` (and `chains.py link`) takes a pull request Q when P is a pull request too: it appends the strict `Depends on Q` line to P's body, writes no relation and no label, and refuses a link that closes a cycle through open pull requests' lines; `unlink` takes Q off P's lines. An issue waiting on a pull request is still refused (spec 137) (#2577)
