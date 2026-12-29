### Fixed

- `shipmill operate`: a rollback always gets its incident, for tag and push environments and for answers that differ. The incident is written before the rollback starts and completed with its result, so a run that dies in between starts no second rollback and opens no second incident. When GitHub refuses the incident, the rollback starts all the same, the run exits 2 naming the refusal, and each later run tries to open the incident until it exists. Before, a rollback that worked could leave no incident and hold no lane (#3814)
