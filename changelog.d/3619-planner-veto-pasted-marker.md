### Fixed

- The release planner's veto windows now count a maintainer's veto that holds a pasted agent marker line where `[agents] app_id` is set, as `state triage` and the merge gate already do (S-171-47), so a release no longer goes out over a veto triage reads as VETOED; without the App the marker still keeps the comment out (#3619)
