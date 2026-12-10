### Changed

- A gate's sweep now deletes the lapsed claims of closed items: each `refs/shipmill/claims/<N>` whose lease has passed on a number its walk's list read doesn't name among the open issues and pull requests, from the claims and the list the tick already read, with GraphQL `updateRefs` at the tip read, so a ref moved since is kept; a live claim and a lapsed claim of an open item are kept, a failed delete is a line in `sweep.json` and fails nothing, and the claim reads no longer grow with every claim ever written (#2495)
