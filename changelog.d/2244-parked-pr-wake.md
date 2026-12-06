### Changed

- `shipmill gate`'s change check also reads the items that open non-draft pull requests' `Depends on` lines name, in any repo, in the same GraphQL query as the items idle hands wait on, so a pull request parked on another repo's item, or on an issue of its own repo closed by hand, wakes on the first change check after that item changes, within 60 minutes, not on the next sweep (#2244)
