"""Spec 155, Kinds: the one kind of each gh call, from its words alone (D-188).

Spec 166 (F-1, F-4, build 9) lifted it into `forge.gh_kind`, which owns `is_read`, `api_endpoint`
and the retry rules too; this module imports each name back, so its importers keep working until
each moves."""

from shipmill.forge.gh_kind import Kind as Kind
from shipmill.forge.gh_kind import has_flag as has_flag
from shipmill.forge.gh_kind import kind as kind
from shipmill.forge.gh_kind import one_request as one_request
