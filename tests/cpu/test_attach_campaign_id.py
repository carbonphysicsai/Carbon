"""Attach takes the campaign id launch returns (miner-x walk 13205: attach refused ``cmp-<run id>``).

Claims:
1. ``cmp-<run id>`` and the bare run id resolve to the same run id; anything else passes through unchanged (the profile
   loader's own check still refuses it).
2. Attachment.attach resolves the id before it looks the campaign up.
"""

from __future__ import annotations

import inspect

from carbon.miner_mcp import mcp_operations as ops

RUN_ID = "0123456789abcdef0123456789abcdef"


def test_the_launch_id_and_the_bare_run_id_are_the_same_run():
    assert ops.campaign_run_id("cmp-" + RUN_ID) == RUN_ID
    assert ops.campaign_run_id(RUN_ID) == RUN_ID


def test_anything_else_passes_through_for_the_loader_to_refuse():
    for value in ("cmp-", "CMP-" + RUN_ID, "x-" + RUN_ID, "", None, 7):
        expected = "" if value == "cmp-" else value
        assert ops.campaign_run_id(value) == expected


def test_attach_resolves_the_id_before_the_lookup():
    source = inspect.getsource(ops.Attachment.attach)
    resolve = source.index("campaign = campaign_run_id(campaign)")
    lookup = source.index("attached(self.configuration, campaign)")
    assert resolve < lookup
