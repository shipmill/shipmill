### Fixed

- A project's check issue no longer reads as due while a part of the project couldn't be read: the part counts as open, as a parent's unread child does (#3387)
- `items show` and the gate's check count the App's `waits-on` comment on a project's check issue, on an upstream report and in a loop of issues without the `text-wait` label too, as the triage read's text does (S-160-23) (#3388)
