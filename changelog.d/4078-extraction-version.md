### Fixed

- The item cache reads again the rows it kept from before its read filled an issue's close event, so `shipmill items show N` names the pull request that closed an issue without waiting `[agents] cache_days` for old rows to expire (#4078)
