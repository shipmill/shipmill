### Added

- Spec 125: an environment whose deploy runs on a push to the default branch (`deploy = "push"`) is health-checked, rolled back to the last commit that deployed `success` through shipmill's own rollback branch, and gets one incident per bad commit; D-143 records the rollback branch (#2274)
