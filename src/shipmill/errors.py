"""The old tree's name for the error base (spec 166, A-1): `ReleaseError` is
`domain.ShipmillError`, so every `raise` and `except ReleaseError` keeps working"""

from shipmill.domain import ShipmillError as ReleaseError

__all__ = ["ReleaseError"]
