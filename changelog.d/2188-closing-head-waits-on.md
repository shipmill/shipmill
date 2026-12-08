### Fixed

- `status --item --json` and `queue --json` on a closing project head whose check issue waits on an open item, such as another repo's open issue, list that item's reference in the head's `waits_on`, each one when there are several, as its `why` names them, instead of `[]`; the list is empty again once they close, and every other item's `waits_on` reads as before (#2188)
