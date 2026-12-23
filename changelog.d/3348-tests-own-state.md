### Fixed

- shipmill's own tests no longer read or write the host's real state: each `shipmill history` run takes a state folder of its own, so a host with a real gate pause passes them; the tests that ran gh on the host's budget and call ledger (the decider's `pr create`, the stdin feed, the chain views' permission read and three `doctor` runs) take their own state folder or a stand-in for GitHub; and the factory test no longer pins `CalledProcessError`'s wording, which Python 3.15 changed (#3348)
