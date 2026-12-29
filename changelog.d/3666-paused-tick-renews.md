### Fixed

- A gate tick paused on its GitHub bucket (a holding `github_limit` pause, the bucket at its tick reserve, or GitHub's outage) still renews its working session's claims when due, their read and write at the write's reserve, then ends `PAUSED` as before, so a claim no longer lapses while its session works and a second holder can't take the item (D-238) (#3666)
