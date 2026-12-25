### Fixed

- `autonomy`, `window`, `roles`, `usage`, `decide levels`, `state triage`, `state intake`, `state watch`, `items show`, `product show`, `product ids`, `product plans`, `script trends` and `evals check` read the settings at the checkout's top. Run in a subfolder they found no config there and answered as if the repo had none; they now answer as at the top, and refuse a folder that doesn't exist or is in no git checkout (#3489)
- `script fleet queue` runs each repo's triage read in that repo's clone, not in the folder it was started in (#3489)
