### Fixed

- Gate: a tick that fails after its walk, by a failed read, a full disk or a launch that raised, no longer leaves the change marked as read, so the next tick walks again instead of waiting for another change or the sweep (#3810)
