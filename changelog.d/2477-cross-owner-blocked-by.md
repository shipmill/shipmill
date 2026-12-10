### Changed

- Links: `chains.py link --product` (and `shipmill link --product`) takes `--blocked-by`, so the coordinator links a wait across the product's repos through the product token; a blocked-by whose write answers NOT_FOUND after both issues resolved goes text only with `text-wait` (`text only: the writing token can't read <M>`) instead of exiting 2 with nothing written; a component's refusal names the coordinator's link, and the docs drop the cross-owner refusal GitHub never returned (D-163) (#2477)
