### Changed

- v2: the gate's tick up to its launch is written anew in `reconcile`, and nothing runs it yet: `shipmill gate` decides as before. Each recorded tick that starts no session is decided by the new tick too, with the same answer, files and effects, and no more reads of GitHub (#3631)
