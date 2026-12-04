### Fixed

- A command's first gh read no longer fails with `module 'shipmill_gh_call' has no attribute 'run'` when two threads load shipmill's gh runner at once: the loader runs one load at a time and registers the module only once it ran to the end (#2129)
