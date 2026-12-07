### Fixed

- `specs.py split` splits the spec as merged at `--base` (default `origin/main`), read through `git show`, and runs its `contradictions` check on that text: a spec not merged there, or a working copy that differs from it, exits 2 naming the file and prints no build issue, so an edit in the checkout no longer reaches build issues nobody approved (#2343)
