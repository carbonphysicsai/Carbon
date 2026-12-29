#!/usr/bin/env python3
"""Read-only: show the SN116 Gamma deposit held at your miner hotkey.

A submission costs 2.25 Gamma, spent from the Gamma deposit held at your miner hotkey. This prints that
deposit in Gamma, your deposit's daily spend cap if it has one, and whether the deposit covers one submission.

It only READS the chain: no wallet, no key, no password, nothing is signed and nothing is sent.

Example:
  python3 scripts/show_gamma_deposit.py --hotkey-address 5Abc...
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

NETUID = 116
UNITS_PER_GAMMA = 10**9
#: One submission: 2.25 Gamma.
FEE_GAMMA_UNITS = 2_250_000_000


class DepositReadError(Exception):
    """A refusal with a plain reason; nothing was sent (nothing ever is)."""


def _plain(value):
    """The SDK hands back a value object or a plain dict; read both the same way."""
    inner = getattr(value, "value", value)
    return inner if isinstance(inner, dict) else None


def _network():
    import os

    os.environ["CARBON_CHAIN_NETWORK"] = "finney"
    from carbon.chain import networks

    return networks.BOUND


def _gamma_text(units: int) -> str:
    return f"{Decimal(units) / UNITS_PER_GAMMA:.9f}"


async def _read(substrate, hotkey_address: str) -> dict:
    """One read of the deposit at ``hotkey_address`` on Finney; the chain is checked by its genesis hash first."""
    from carbon.chain.models import hash256

    await substrate.connect()
    if hash256(await substrate.block_hash(0)) != _network().genesis_hash:
        raise DepositReadError("this endpoint is not Finney (genesis hash differs)")
    deposit = _plain(
        await substrate.query(
            "SubtensorModule", "GammaDeposits", [NETUID, hotkey_address]
        )
    )
    if deposit is None:
        return {"deposit_units": 0, "cap_units": None, "has_deposit": False}
    cap_struct = deposit.get("daily_spend_cap")
    cap = cap_struct.get("cap") if isinstance(cap_struct, dict) else None
    return {
        "deposit_units": int(deposit.get("balance") or 0),
        "cap_units": None if cap is None else int(cap),
        "has_deposit": True,
    }


def render(hotkey_address: str, facts: dict) -> str:
    units = facts["deposit_units"]
    cap = facts["cap_units"]
    lines = [
        f"Gamma deposit at hotkey {hotkey_address} (subnet {NETUID}):",
        f"  deposit        {_gamma_text(units)} Gamma"
        + ("" if facts["has_deposit"] else " (no deposit found)"),
    ]
    if cap is not None:
        lines.append(
            f"  daily cap      {_gamma_text(cap)} Gamma/day"
            + (
                "  (below one submission: raise it, or the Gamma rail is not used)"
                if cap < FEE_GAMMA_UNITS
                else ""
            )
        )
    if units >= FEE_GAMMA_UNITS:
        lines.append(
            f"  covers         {units // FEE_GAMMA_UNITS} submissions of 2.25 Gamma"
        )
    else:
        lines.append(
            "  covers         0 submissions: top up with scripts/topup_gamma.py (it is a dry run until --execute)"
        )
    return "\n".join(lines) + "\n"


def main(argv=None, *, substrate_factory=None) -> int:
    ap = argparse.ArgumentParser(
        prog="show_gamma_deposit.py",
        description="Read-only: show the SN116 Gamma deposit held at your miner hotkey (nothing is signed or sent).",
    )
    ap.add_argument(
        "--hotkey-address",
        required=True,
        help="your miner hotkey (SS58): the deposit is held here",
    )
    args = ap.parse_args(argv)
    from carbon.chain.gamma_poster import _decode_ss58_42

    if _decode_ss58_42(args.hotkey_address) is None:
        print("refused: --hotkey-address is not a valid SS58 address", file=sys.stderr)
        return 2
    if substrate_factory is None:

        def substrate_factory():
            import bittensor as bt

            return bt.RpcSubstrate(
                _network().endpoints[0],
                fallback_endpoints=[],
                archive_endpoints=[],
                retry_forever=False,
            )

    try:
        facts = asyncio.run(_read(substrate_factory(), args.hotkey_address))
    except DepositReadError as problem:
        print(f"refused: {problem}", file=sys.stderr)
        return 2
    print(render(args.hotkey_address, facts))
    print(
        json.dumps(
            {
                "hotkey_address": args.hotkey_address,
                "deposit_units": facts["deposit_units"],
                "cap_units": facts["cap_units"],
                "covers_one_submission": facts["deposit_units"] >= FEE_GAMMA_UNITS,
            },
            sort_keys=True,
        )
    )
    return 0


__all__ = ["DepositReadError", "main", "render"]

if __name__ == "__main__":
    raise SystemExit(main())
