### Changed

- The item cache and the list read take an item's GitHub read and its facts from a new `shipmill.item_facts` module instead of importing the triage read, which keeps each moved name; a time GitHub gives without a timezone now fails that item's read with an error, so a batched cache read shows that item as unread with why instead of exiting (#3113)
