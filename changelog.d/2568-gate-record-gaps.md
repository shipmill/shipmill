### Added

- Spec 138: `shipmill history` ends each session with the one line it said it did and the items it wrote on, names every session a LAUNCH started, follows the journals live with `--follow`, and prints every time in UTC; a QUIET line names the in-flight pull requests the gate handed and until when; and a pre-check move runs the change check on the same tick, with no `--every` window (a new decision superseding D-146 and D-118's window) (#2568)
