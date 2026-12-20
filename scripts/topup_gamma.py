#!/usr/bin/env python3
"""Top up a miner hotkey's SN116 Gamma deposit in one command (for miners on an older `btcli`).

Gamma pays Carbon's submission fee as a hotkey-signed spend (2.25 Gamma = $2.25, no TAO, no gas). The
spend comes out of a **Gamma deposit held at your miner hotkey**; this helper puts Gamma there:

- ``--from-tao TAO``: ``SubtensorModule.mint_gamma``: buys SN116 Alpha with TAO, burns it, and credits the
  Gamma to YOUR coldkey's deposit at your hotkey.
- ``--from-stake-alpha ALPHA --origin-hotkey ADDRESS``: ``SubtensorModule.mint_gamma_with_stake``: burns
  Alpha you already stake and credits the Gamma to your deposit at your hotkey.

It is a DRY RUN unless you pass ``--execute``: it prints the exact call and what it would do, reads
nothing from your wallet and sends nothing. Everything that decides how much you pay is explicit and
required (no defaults): the amount, and the least Gamma you accept back (``--min-gamma-out``), so a bad
price can never spend more than you named.

With ``--execute`` your coldkey signs on THIS terminal (the Bittensor SDK asks for its password here; this
script never sees, prints or stores a key or password) after you type the amount again to confirm.

Examples:
  python3 scripts/topup_gamma.py --hotkey-address 5Abc... --from-tao 0.5 --min-gamma-out 20
  python3 scripts/topup_gamma.py --hotkey-address 5Abc... --from-tao 0.5 --min-gamma-out 20 \\
      --wallet mycold --execute
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

NETUID = 116
RAO_PER_TAO = 10**9
UNITS_PER_GAMMA = 10**9
#: Pinned from door-code's live Finney metadata read (spec 600): SubtensorModule = 7.
PALLET_INDEX = 7
CALL_INDEX = {"mint_gamma": 166, "mint_gamma_with_stake": 167}
_MAX_U64 = 2**64 - 1


class TopupError(Exception):
    """A refusal with a plain reason; nothing was sent."""


def _ss58_ok(address: str) -> bool:
    from carbon.chain.gamma_poster import _decode_ss58_42

    return _decode_ss58_42(address) is not None


def _scaled(text: str, per_unit: int, what: str) -> int:
    """An exact non-negative integer number of base units from a decimal string (never a float)."""
    try:
        value = Decimal(str(text).strip())
    except InvalidOperation:
        raise TopupError(f"{what} must be a number") from None
    if not value.is_finite() or value <= 0:
        raise TopupError(f"{what} must be a positive number")
    units = value * per_unit
    if units != units.to_integral_value():
        raise TopupError(f"{what} has more than 9 decimal places")
    units = int(units)
    if not 0 < units <= _MAX_U64:
        raise TopupError(f"{what} is out of range")
    return units


def build_plan(args: argparse.Namespace) -> dict:
    """The exact call this would make, or ``TopupError``. Pure: no network, no wallet."""
    if not _ss58_ok(args.hotkey_address):
        raise TopupError("--hotkey-address is not a valid SS58 address")
    if (args.from_tao is None) == (args.from_stake_alpha is None):
        raise TopupError("give exactly one of --from-tao or --from-stake-alpha")
    min_out = _scaled(args.min_gamma_out, UNITS_PER_GAMMA, "--min-gamma-out")
    cap = None
    if args.daily_spend_cap_gamma is not None:
        cap = _scaled(
            args.daily_spend_cap_gamma, UNITS_PER_GAMMA, "--daily-spend-cap-gamma"
        )
    if args.from_tao is not None:
        if args.origin_hotkey is not None:
            raise TopupError("--origin-hotkey belongs to --from-stake-alpha")
        rao = _scaled(args.from_tao, RAO_PER_TAO, "--from-tao")
        return {
            "function": "mint_gamma",
            "call_index": CALL_INDEX["mint_gamma"],
            "params": {
                "hotkey": args.hotkey_address,
                "netuid": NETUID,
                "amount": rao,
                "min_amount_out": min_out,
                "daily_spend_cap": cap,
            },
            "spends": f"{rao / RAO_PER_TAO:.9f} TAO",
            "spend_amount_text": str(args.from_tao).strip(),
            "min_gamma_out": min_out,
        }
    if args.origin_hotkey is None or not _ss58_ok(args.origin_hotkey):
        raise TopupError("--from-stake-alpha needs a valid --origin-hotkey")
    alpha = _scaled(args.from_stake_alpha, RAO_PER_TAO, "--from-stake-alpha")
    return {
        "function": "mint_gamma_with_stake",
        "call_index": CALL_INDEX["mint_gamma_with_stake"],
        "params": {
            "origin_hotkey": args.origin_hotkey,
            "destination_hotkey": args.hotkey_address,
            "netuid": NETUID,
            "alpha_amount": alpha,
            "min_amount_out": min_out,
            "daily_spend_cap": cap,
        },
        "spends": f"{alpha / RAO_PER_TAO:.9f} SN116 Alpha of your stake",
        "spend_amount_text": str(args.from_stake_alpha).strip(),
        "min_gamma_out": min_out,
    }


def render_plan(plan: dict, hotkey_address: str) -> str:
    cap = plan["params"]["daily_spend_cap"]
    return (
        f"  call          SubtensorModule.{plan['function']} "
        f"(0x{PALLET_INDEX:02x}{plan['call_index']:02x}) on SN{NETUID}, Finney\n"
        f"  you spend     {plan['spends']}\n"
        f"  at least      {plan['min_gamma_out'] / UNITS_PER_GAMMA:.9f} Gamma back "
        f"(refused on chain if the price gives less)\n"
        f"  credited to   your coldkey's Gamma deposit at hotkey {hotkey_address}\n"
        f"  daily cap     "
        + (
            "none"
            if cap is None
            else f"{cap / UNITS_PER_GAMMA:.9f} Gamma/day (must match the deposit's cap if it has one)"
        )
        + "\n"
    )


def _plain(value):
    """The SDK hands back a value object or a plain dict; read both the same way."""
    inner = getattr(value, "value", value)
    return inner if isinstance(inner, dict) else None


def _network():
    import os

    os.environ["CARBON_CHAIN_NETWORK"] = "finney"
    from carbon.chain import networks

    return networks.BOUND


async def _run(plan: dict, wallet, substrate, hotkey_address: str) -> dict:
    """Compose from LIVE metadata, check the call bytes against the pins, then submit once."""
    from carbon.chain.models import hash256

    await substrate.connect()
    if hash256(await substrate.block_hash(0)) != _network().genesis_hash:
        raise TopupError("this endpoint is not Finney (genesis hash differs)")
    # An existing deposit fixes its daily cap: a different one is refused by the chain (error 197), so refuse first.
    wanted_cap = plan["params"]["daily_spend_cap"]
    existing = _plain(
        await substrate.query(
            "SubtensorModule", "GammaDeposits", [NETUID, hotkey_address]
        )
    )
    if wanted_cap is not None and isinstance(existing, dict):
        cap_struct = existing.get("daily_spend_cap")
        current = cap_struct.get("cap") if isinstance(cap_struct, dict) else None
        if int(current or 0) != wanted_cap:
            raise TopupError(
                "this hotkey's deposit already has a different daily spend cap (the chain refuses a "
                "mismatch with error 197); leave --daily-spend-cap-gamma out or use the deposit's own cap"
            )
    call = await substrate.compose(
        ("SubtensorModule", plan["function"], plan["params"])
    )
    keypair = wallet.coldkey
    prepared = await substrate.prepare(
        call, address=keypair.ss58_address, crypto_type=keypair.crypto_type
    )
    call_data = str(prepared.to_dict()["call_data"]).removeprefix("0x")
    if call_data[:4] != f"{PALLET_INDEX:02x}{plan['call_index']:02x}":
        raise TopupError(
            "the live runtime numbers this call differently from this script's pins; nothing was sent"
        )
    result = await substrate.submit(call, keypair)
    deposit = _plain(
        await substrate.query(
            "SubtensorModule", "GammaDeposits", [NETUID, hotkey_address]
        )
    )
    balance = None if deposit is None else deposit.get("balance")
    return {
        "success": bool(result.success),
        "message": str(result.message),
        "extrinsic_id": result.extrinsic_id,
        "deposit_units_after": None if balance is None else int(balance),
    }


def main(argv=None, *, wallet_factory=None, substrate_factory=None, ask=input) -> int:
    ap = argparse.ArgumentParser(
        prog="topup_gamma.py",
        description="Top up the SN116 Gamma deposit at your miner hotkey (dry run unless --execute).",
    )
    ap.add_argument(
        "--hotkey-address",
        required=True,
        help="your miner hotkey (SS58): the deposit is held here",
    )
    ap.add_argument(
        "--from-tao",
        help="TAO to convert with mint_gamma (required amount, no default)",
    )
    ap.add_argument(
        "--from-stake-alpha",
        help="SN116 Alpha of your stake to convert with mint_gamma_with_stake",
    )
    ap.add_argument(
        "--origin-hotkey",
        help="the hotkey your Alpha is staked on (with --from-stake-alpha)",
    )
    ap.add_argument(
        "--min-gamma-out",
        required=True,
        help="the least Gamma you accept back (required, no default)",
    )
    ap.add_argument(
        "--daily-spend-cap-gamma",
        help="optional daily spend cap for the deposit (omit for none)",
    )
    ap.add_argument("--wallet", help="your COLDKEY wallet name (with --execute)")
    ap.add_argument(
        "--wallet-path", help="wallets directory (the SDK default if omitted)"
    )
    ap.add_argument(
        "--execute", action="store_true", help="really send it (default: dry run)"
    )
    args = ap.parse_args(argv)
    try:
        plan = build_plan(args)
    except TopupError as problem:
        print(f"refused: {problem}", file=sys.stderr)
        return 2

    print(
        (
            "EXECUTE"
            if args.execute
            else "DRY RUN (nothing is sent; add --execute to send)"
        )
        + "\n"
        + render_plan(plan, args.hotkey_address)
    )
    if not args.execute:
        print(
            json.dumps(
                {
                    "dry_run": True,
                    **{k: plan[k] for k in ("function", "call_index", "params")},
                },
                sort_keys=True,
            )
        )
        return 0
    if not args.wallet:
        print(
            "refused: --execute needs --wallet (your coldkey wallet name)",
            file=sys.stderr,
        )
        return 2
    typed = ask(
        f"Type the amount ({plan['spend_amount_text']}) to confirm, anything else cancels: "
    ).strip()
    if typed != plan["spend_amount_text"]:
        print("cancelled: nothing was sent", file=sys.stderr)
        return 1
    if wallet_factory is None:

        def wallet_factory():
            import bittensor as bt

            kwargs = {"name": args.wallet, "hotkey": "default"}
            if args.wallet_path:
                kwargs["path"] = args.wallet_path
            return bt.Wallet(**kwargs)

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
        outcome = asyncio.run(
            _run(plan, wallet_factory(), substrate_factory(), args.hotkey_address)
        )
    except TopupError as problem:
        print(f"refused: {problem}", file=sys.stderr)
        return 2
    print(json.dumps(outcome, sort_keys=True))
    return 0 if outcome["success"] else 1


__all__ = ["TopupError", "build_plan", "main", "render_plan"]

if __name__ == "__main__":
    raise SystemExit(main())
