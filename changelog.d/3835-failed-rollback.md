### Fixed

- `shipmill operate`: a rollback whose run or deployment failed is said once on its incident, with the run's link, and the incident no longer reads as rolled back but waits for a person, who can start it again with `--approve-rollback`, for tag and push environments and for answers that differ. shipmill still starts a rollback by itself only once. Before, the incident said `rolled-back` for good and the approval was refused (#3835)
