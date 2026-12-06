### Added

- `shipmill status --item N`'s `blocks:` lists the open issues of the product's other repos (`[product] repos`, or the home's config read once in a component) that wait on the item, or on a waiter of it, through a strict `Depends on` line by a trusted author, found by at most 10 issue searches a command; a capped or failed search keeps what it found and adds `blocks:  other repos unread: <why>` (#1983)
