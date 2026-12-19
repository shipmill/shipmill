### Fixed

- An open issue whose facts the model refuses (a login or value it doesn't take) now reads `UNREAD`, its note naming the refusal, instead of the state its text gives: its texts can't be read, so no lifecycle move acts on it while a legacy or unread text may wait (#3045). A person's hold and a build issue's veto window still rank above it
