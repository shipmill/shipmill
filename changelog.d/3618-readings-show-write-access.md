### Fixed

- `shipmill readings show` lists the text of an author trusted by write access on the item's repo (an association that reads NONE or CONTRIBUTOR, such as a member whose membership is private), as triage reads it unread, so a session can record its reading; it asks the repo's permission read once per author, as `items show` does (#3618)
