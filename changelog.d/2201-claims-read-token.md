### Fixed

- A `shipmill gate` tick reads the claim refs with its read token, within the read budget, and mints the App's write token for claims only when it creates, renews, takes over, or releases a claim, so a tick that writes no claim mints none (#2201)
