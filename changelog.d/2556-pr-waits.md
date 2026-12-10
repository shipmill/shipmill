### Added

- Spec 137: a pull request that waits on another pull request is linked with `shipmill link` (its strict `Depends on` line, no label), and the gate hands it on the first walk after the last item it names merges or closes; a pull request pushed to by a session with no wait is handed for another session's review on the first walk after its new head's checks finish, not after `retry_hours`; spec 134's `waits-on` outcome is refused on a pull request, whose link is its wait (#2556)
