### Added

- A test validates every GraphQL query and mutation shipmill sends against a saved copy of GitHub's public schema, offline and with no token: each query is checked as sent, the ones built at run time from representative arguments, and a scan of the source fails the test by name on a query it doesn't reach, so a query GitHub would refuse no longer passes every test (#4014)
