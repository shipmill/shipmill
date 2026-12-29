### Fixed

- A spec approval whose `until` is before its comment, or more than 168 hours after it, no longer stops the triage read for the whole repository: that spec's build issues read BLOCKED, their note naming the pull request and what is wrong, and every other issue reads as before (#3839)
- A build issue held by an unread comment on its spec's pull request stays held in a patched triage read, where an hour after the last read it could start with nothing settled (#3839)
