### Changed

- A `shipmill gh` route a session runs by hand now names its changes to the item cache, as an operation does: `issue edit` with label flags alone moves the item's row and the kept listing, `issue|pr close` and `pr merge` drop the row and take the item out of the listing, `issue|pr reopen` and `issue create` drop the listing, and a comment or any other `issue|pr` write drops the rows it touched; a `gh api` write names no change, and none makes a request beyond the write (spec 158 S-158-37, D-217) (#3194)
