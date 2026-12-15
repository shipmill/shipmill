### Added

- Item cache, part 3 of spec 158: every operation's `Done` names the items it wrote on in a required `touched`, and the CLI's operation paths and `shipmill gh`'s `--status` route run `operations.settle` on it, which drops those items' rows from the item cache, so the next reader reads them from GitHub; no operation deletes a row itself (#2914)
