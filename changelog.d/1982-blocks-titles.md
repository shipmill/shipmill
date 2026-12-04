### Added

- Status: each `blocks:` entry of `shipmill status --item` prints its waiter's title in double quotes, cut at 80 characters with control characters dropped, from the reads already made, and `status --item --json` and `queue --json` carry it as `title` on each `blocks` entry, null when none was read (#1982)
