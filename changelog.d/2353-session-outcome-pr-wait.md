### Changed

- Spec 134, amended to the maintainer's answer: a `waits-on` outcome that names a pull request wakes its hand only when that pull request merges or closes, not on a push, review or check, while one naming an issue still wakes on any update; and the spec no longer excepts the label reconcile's write from a change, since shipmill writes and reads no state labels (D-154) (#2353)
