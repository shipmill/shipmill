### Changed

- The tests build the thread kinds' comments (status, hand-off, verified, still-waits, close-confirmed, check-failed, check-waiting, check-after, veto-handled, waits-on and reverted) from one set of helpers, through shipmill's own composers where a command writes the text, instead of hand-written copies in about thirty test files (#2960)
