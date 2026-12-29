#!/usr/bin/env python3
"""One-command SN116 Carbon-JAX v3 mainnet submitter via carbon-miner-signer.

Never reads or accepts private keys or mnemonics: delegates all btauth/1 and
fee signing to your running `carbon-miner-signer`.

Dual-Rail fee: a door that offers it is paid 2.25 Gamma (a hotkey-signed spend: no TAO,
no gas) when the signer was started with `--enable-gamma-spends finney`, the SN116 Gamma
rail is live on chain and your hotkey's Gamma deposit covers it; otherwise the unchanged
0.0125 TAO burn (`--enable-fee-burns finney`) pays. `--rail gamma|tao` forces one.

Gamma only: the TAO burn rail ends at block 9,829,320 (about 15:00 UTC, 10:00 AM EST, on 29 Dec 2026). A door
that says it is Gamma only (`gamma_only`) is paid in 2.25 Gamma and nothing else: this script never falls back to a
TAO burn there and refuses `--rail tao` (`tao_burn_rail_retired`) before anything is signed. Fund your hotkey first
(`scripts/topup_gamma.py`) and start the signer with `--enable-gamma-spends finney`.

Usage:
  # Terminal 1 (leave running; after the TAO burn rail ends, `--enable-gamma-spends finney` is the flag that pays):
  carbon-miner-signer --wallet <WALLET> --hotkey <HOTKEY_NAME> --enable-fee-burns finney --enable-gamma-spends finney

  # Terminal 2 (check fee/credit status without burning, or submit with confirmation):
  CARBON_CHAIN_NETWORK=finney python3 -B scripts/submit_v3_mainnet.py \
    --hotkey <YOUR_SS58_HOTKEY> \
    --challenge ai-coldplate-nextstate-twin --version 1.1 \
    --kit kits/coldplate-twin-template-1.1
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


#: The door's preflight refusals that mean only "this door does not hold this exact graph yet" (none staged, a document
#: missing, or an older graph held). The script stages the graph (free) and runs the preflight once more; every other
#: refusal stops before staging, as before.
STAGE_THEN_PREFLIGHT_CODES = (
    "construction_recipe_graph_workspace_missing",
    "construction_recipe_graph_digest_mismatch",
)
#: What `--preflight-only` says when it meets one of those codes: a check-only run changes nothing at the door.
PREFLIGHT_ONLY_NEXT = (
    "This door does not hold this graph yet. A run without --preflight-only stages it (free), "
    "checks again, and only then reaches the fee step."
)
#: The receiver's refusal when it holds another graph of this owner that the stage did not name (compare-and-swap).
CAS_CONFLICT = "construction_source_idempotency_conflict"
CAS_CONFLICT_NEXT = (
    "Next: this door holds another graph of yours that this --state-dir does not name, so it was not replaced "
    "(nothing was paid). Re-run this same command with --expected-manifest-digest sha256:<64 hex>, where the "
    'digest is the "submission_digest" in the "source" section of the recipe.json you staged at this door '
    'before (the same value as "submission" in its source-envelope.json, and as the sha256 of its '
    "submission/manifest.json). A graph staged with the Control Center on this machine is found by itself "
    "(~/.carbon/launchpad)."
)


def _load_endpoints() -> list[dict]:
    ep_path = ROOT / "scripts" / "dev" / "miner_launchpad" / "published_endpoints.json"
    return json.loads(ep_path.read_text(encoding="utf-8")).get("endpoints", [])


def _ver_key(v: str) -> tuple[int, ...]:
    return tuple(int(p) if p.isdigit() else 0 for p in str(v).split("."))


def _newest_endpoint(challenge_id: str, network: str) -> dict | None:
    rows = [
        r
        for r in _load_endpoints()
        if r.get("network") == network and r.get("challenge") == challenge_id
    ]
    return max(rows, key=lambda r: _ver_key(r.get("version", "0"))) if rows else None


def _resolve_door(
    challenge_id: str,
    version: str,
    network: str,
    door_override: str | None,
    receiver_override: str | None,
) -> tuple[str, str]:
    for row in _load_endpoints():
        if (
            row.get("network") == network
            and row.get("challenge") == challenge_id
            and row.get("version") == version
        ):
            return (
                door_override or row["intake_url"],
                receiver_override or row["receiver_hotkey"],
            )
    if door_override and receiver_override:
        return door_override, receiver_override
    newest = _newest_endpoint(challenge_id, network)
    hint = (
        f" Active published version is --version {newest['version']} ({newest['intake_url']})."
        if newest
        else ""
    )
    raise SystemExit(
        f"No published {network} endpoint found for {challenge_id}@{version}; pass --door and --receiver.{hint}"
    )


def _seed_prior_manifest_expectations(
    ledger_dir: Path,
    door_url: str,
    receiver_hk: str,
    recipe,
    owner: str,
    explicit_digest: str | None,
) -> None:
    """Import prior staged manifest digests from Control Center (~/.carbon/launchpad) or --expected-manifest-digest."""
    from carbon.development_session import direct_source_submission as dss
    from carbon.development_session.research_ledger import CampaignLedger

    ledger = CampaignLedger(ledger_dir, generation=0)
    key = dss._door_key(door_url, receiver_hk, recipe, owner)
    doors = dss._read_staged(ledger)
    if explicit_digest:
        doors[key] = explicit_digest.strip()
        dss._write_staged(ledger, doors)
        return
    if doors.get(key):
        return
    # Scan ~/.carbon/launchpad and ~/.carbon/v3-submit for any previously recorded staged-graphs.json for this door+hotkey
    for search_root in (
        Path.home() / ".carbon" / "launchpad",
        Path.home() / ".carbon" / "v3-submit",
    ):
        if not search_root.is_dir():
            continue
        for sg in search_root.rglob("staged-graphs.json"):
            try:
                data = json.loads(sg.read_text(encoding="utf-8"))
                cand = data.get(key) if isinstance(data, dict) else None
                if (
                    isinstance(cand, str)
                    and cand.startswith("sha256:")
                    and len(cand) == 71
                ):
                    doors[key] = cand
                    dss._write_staged(ledger, doors)
                    return
            except OSError:
                continue


def _query_fee_preflight(
    door_url: str,
    intake_facts: dict,
    signer,
    recipe,
    contract_digest: str,
    receiver_hk: str,
    context,
) -> dict:
    """Run a 0-TAO signed construction_preflight to inspect live fee & available retry credit before burning."""
    from carbon.chain.auth import BittensorMessageSigner
    from carbon.development_session import direct_submission as ds

    fee = intake_facts.get("fee")
    if fee is None:
        return {"fee_required": False, "fee_status": "NO_FEE", "amount_rao": 0}
    terms = ds._terms_fields(intake_facts)
    pf_body = ds._body(
        intake_facts,
        recipe=recipe,
        contract_digest=contract_digest,
        receiver=receiver_hk,
        context=context,
        tool=ds.PREFLIGHT_TOOL,
        fields={
            "strategy_json": recipe.canonical_bytes.decode("utf-8"),
            "contract_digest": contract_digest,
            **terms,
        },
        request=f"construction-preflight-cli-{time.time_ns()}",
    )
    pf_headers = BittensorMessageSigner(signer).sign(
        pf_body, receiver=receiver_hk, nonce_ns=time.time_ns()
    )
    status, answer = ds.post(door_url, pf_body, pf_headers, timeout=25.0)
    ds._raise_if_pre_admission_refusal(status, answer)
    if (
        status == 400
        and isinstance(answer, dict)
        and answer.get("code") == "same_recipe_already_submitted"
    ):
        raise ds.DirectIntakeRefusal("same_recipe_already_submitted")
    if status != 200 or not isinstance(answer, dict):
        code = ds._refusal_code(answer, "fee_preflight_unavailable")
        raise ds.DirectIntakeRefusal(code, ds._refusal_retry(answer, code))
    live_fee = answer.get("fee") or fee or {}
    gamma = ds._gamma_terms(fee, live_fee, context)
    # Gamma only: the door's TAO amount is not a price any more (it may be a placeholder), so it is neither used nor shown.
    gamma_only = ds._gamma_only(fee, live_fee, answer)
    return {
        "fee_required": True,
        "admissible": bool(answer.get("admissible")),
        "fee_status": answer.get("fee_status", "BURN_REQUIRED"),
        "credit_id": answer.get("credit_id"),
        "unspent_extrinsics": list(answer.get("unspent_extrinsics") or []),
        "amount_rao": None if gamma_only else int(live_fee.get("amount_rao", 0)),
        "amount_tao": None if gamma_only else int(live_fee.get("amount_rao", 0)) / 1e9,
        # Gamma only: the door says the TAO burn rail is retired (its intake facts or this reply).
        "gamma_only": gamma_only,
        # Dual-Rail: the door's own Gamma offer (both its intake facts and this reply, exactly the pinned terms).
        "gamma_offered": gamma is not None,
        "gamma_rail_status": answer.get("gamma_rail_status"),
        "unspent_gamma_spends": [
            x for x in (answer.get("unspent_gamma_spends") or []) if isinstance(x, str)
        ],
        "gamma_deposit_units_door_read": answer.get("gamma_deposit_units"),
        "amount_gamma_units": None if gamma is None else gamma["amount_units"],
    }


def _plan_rail(rail: str, pf_info: dict, context, hotkey: str, read_facts=None) -> dict:
    """Which rail a payment would use now (read only: nothing is signed or sent)."""
    if not pf_info.get("fee_required"):
        return {"rail": None, "reason": "no_fee"}
    if pf_info.get("gamma_only"):
        # Gamma only: there is no TAO rail. The plan says "gamma" (what would be paid) or None (it cannot be paid now).
        if rail == "tao":
            return {"rail": None, "reason": "tao_burn_rail_retired"}
        if not pf_info.get("gamma_offered"):
            return {"rail": None, "reason": "door_does_not_offer_gamma"}
        if pf_info.get("gamma_rail_status") not in ("AVAILABLE", "UNREAD"):
            return {"rail": None, "reason": "door_not_accepting_gamma"}
        from carbon.chain import gamma_poster as gp

        if read_facts is None:
            read_facts = gp.SdkGammaChain(context).read_facts
        facts = read_facts(
            hotkey=hotkey, service=gp.SERVICE_HOTKEY, netuid=gp.GAMMA_NETUID
        )
        allowed, reason = gp.gamma_rail_allowed(facts, gp.FEE_GAMMA_UNITS)
        return {"rail": "gamma" if allowed else None, "reason": reason}
    if rail == "tao":
        return {"rail": "tao", "reason": "forced"}
    if not pf_info.get("gamma_offered"):
        return {"rail": "tao", "reason": "door_does_not_offer_gamma"}
    if pf_info.get("gamma_rail_status") not in ("AVAILABLE", "UNREAD"):
        return {"rail": "tao", "reason": "door_not_accepting_gamma"}
    from carbon.chain import gamma_poster as gp

    if read_facts is None:
        read_facts = gp.SdkGammaChain(context).read_facts
    facts = read_facts(hotkey=hotkey, service=gp.SERVICE_HOTKEY, netuid=gp.GAMMA_NETUID)
    allowed, reason = gp.gamma_rail_allowed(facts, gp.FEE_GAMMA_UNITS)
    return {"rail": "gamma" if allowed else "tao", "reason": reason}


def _print_law_name(rcode: str, args: argparse.Namespace) -> None:
    """After a bare law refusal, run the exam's public law check on the miner's own kit and print the law.

    Local only: no door call, no fee, no change to the verdict. Any trouble here is silent; the door's answer stands.
    """
    if args.kit is None:
        return
    try:
        from carbon.development_session.law_explain_v3 import (
            LAW_REFUSAL_CODES,
            find_law_failure,
            law_lines,
        )
        from carbon.jax_exam_v3 import spec_for

        if rcode not in LAW_REFUSAL_CODES:
            return
        print(
            "[Law check] Naming the law on your own kit (local, free, no door call) ...",
            file=sys.stderr,
        )
        exc = find_law_failure(
            spec_for(args.challenge, args.version, spec_dirs=[ROOT / "kits"]), args.kit
        )
        if exc is None:
            print(
                "[Law check] The local public check did not reproduce a law failure; the door's answer above stands.",
                file=sys.stderr,
            )
            return
        print("\n".join(law_lines(exc.detail)), file=sys.stderr)
        print(
            "  Local check, no submit: python -m carbon.development_session.law_explain_v3 preflight "
            f"--challenge {args.challenge} --version {args.version} --kit <your kit dir> --spec-dir kits",
            file=sys.stderr,
        )
    except Exception as exc:  # noqa: BLE001 - explanatory only
        print(
            f"[Law check] not available here ({type(exc).__name__}).", file=sys.stderr
        )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Submit a Carbon-JAX v3 recipe to an SN116 validator door via carbon-miner-signer."
    )
    ap.add_argument(
        "--network",
        default=os.environ.get("CARBON_CHAIN_NETWORK", "finney"),
        choices=("finney", "testnet"),
    )
    ap.add_argument(
        "--hotkey",
        required=True,
        help="Registered miner hotkey SS58 address held by carbon-miner-signer",
    )
    ap.add_argument(
        "--signer-socket",
        type=Path,
        default=None,
        help="Optional carbon-miner-signer Unix socket path",
    )
    ap.add_argument(
        "--challenge",
        required=True,
        help="Challenge ID (e.g. ai-coldplate-nextstate-twin)",
    )
    ap.add_argument(
        "--version", required=True, help="Challenge version (e.g. 1.1, 2.2, 1.12)"
    )
    ap.add_argument(
        "--kit",
        type=Path,
        default=None,
        help="Path to v3 kit directory or recipe_v3.py (exports envelope automatically)",
    )
    ap.add_argument(
        "--envelope-dir",
        type=Path,
        default=None,
        help="Directory containing exported recipe.json and source-envelope.json",
    )
    ap.add_argument(
        "--door", default=None, help="Optional validator HTTPS door URL override"
    )
    ap.add_argument(
        "--receiver",
        default=None,
        help="Optional validator receiver SS58 hotkey override",
    )
    ap.add_argument(
        "--state-dir",
        type=Path,
        default=Path.home() / ".carbon" / "v3-submit",
        help="Persistent local state directory for CAS staging & task polling",
    )
    ap.add_argument(
        "--expected-manifest-digest",
        default=None,
        help="Prior staged submission/manifest.json sha256:... for CAS recovery if --state-dir was wiped",
    )
    ap.add_argument(
        "--preflight-only",
        action="store_true",
        help="Run 0-TAO door & fee-credit preflight only (checks CREDIT_AVAILABLE vs BURN_REQUIRED) and exit",
    )
    ap.add_argument(
        "--rail",
        choices=("auto", "gamma", "tao"),
        default="auto",
        help=(
            "Fee rail: auto (default) pays 2.25 Gamma when the door offers it and your hotkey "
            "can, else the 0.0125 TAO burn; gamma or tao forces one (gamma fails rather than "
            "falling back). A Gamma-only door (the TAO burn rail ends at block 9,829,320, about "
            "15:00 UTC on 29 Dec 2026) is paid in Gamma only and refuses --rail tao"
        ),
    )
    ap.add_argument(
        "--confirm",
        action="store_true",
        help="Prompt interactively [y/N] before paying the fee (2.25 Gamma or 0.0125 TAO) when no retry credit is available",
    )
    ap.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="Accepted for CLI compatibility (non-interactive runs proceed automatically via carbon-miner-signer)",
    )
    ap.add_argument(
        "--wait-seconds",
        type=float,
        default=1800.0,
        help="Max seconds to wait for remote build & official grading",
    )
    args = ap.parse_args(argv)

    os.environ["CARBON_CHAIN_NETWORK"] = args.network

    if (args.kit is None) == (args.envelope_dir is None):
        raise SystemExit("Pass exactly one of --kit or --envelope-dir.")

    from carbon.chain import networks
    from carbon.chain.external_signer import connect_signer
    from carbon.chain.models import CARBON_NETUID, CARBON_NETWORK, ChainContext
    from carbon.development_session.construction_recipe import ConstructionRecipe
    from carbon.development_session.direct_source_submission import stage_graph_source
    from carbon.development_session.direct_submission import (
        DirectIntakeRefusal,
        read_exam_feedback,
        read_intake,
        server_timing_lines,
        submit_and_wait,
    )
    from carbon.development_session.refusal_catalog_v3 import format_actionable_box
    from carbon.development_session.research_ledger import CampaignLedger
    from carbon.development_session.research_workspace import ResearchWorkspace
    from carbon.level4 import staging
    from carbon.reconstruction.served_recipe_contract import registered

    door_url, receiver_hk = _resolve_door(
        args.challenge, args.version, args.network, args.door, args.receiver
    )
    intake_facts = read_intake(door_url)
    if intake_facts.get("closed_to_new_submissions"):
        newest = _newest_endpoint(args.challenge, args.network)
        redirect = ""
        if newest and newest.get("version") != args.version:
            redirect = f"\nActive version for {args.challenge} is --version {newest['version']} at {newest['intake_url']}"
        print(format_actionable_box("version_closed"), file=sys.stderr)
        raise SystemExit(
            f"Door {door_url} ({args.challenge}@{args.version}) is closed to new submissions.{redirect}"
        )

    slug = f"{args.challenge}-{args.version}-{hashlib.sha256(args.hotkey.encode('utf-8')).hexdigest()[:10]}"
    work_root = args.state_dir / slug
    work_root.mkdir(parents=True, exist_ok=True, mode=0o700)

    if args.kit is not None:
        from scripts.dev.export_submission_envelope_v3 import (
            export_submission_envelope_v3,
        )

        env_dir = work_root / "exported_envelope"
        export_submission_envelope_v3(
            args.challenge, args.version, args.kit, env_dir, spec_dirs=[ROOT / "kits"]
        )
    else:
        env_dir = args.envelope_dir

    recipe_path = env_dir / "recipe.json"
    envelope_path = env_dir / "source-envelope.json"
    if not recipe_path.is_file() or not envelope_path.is_file():
        raise SystemExit(f"Missing recipe.json or source-envelope.json in {env_dir}")

    recipe = ConstructionRecipe.from_dict(
        json.loads(recipe_path.read_text(encoding="utf-8"))
    )
    sub_dig, manifest_bytes, documents = staging.from_envelope(
        json.loads(envelope_path.read_text(encoding="utf-8"))
    )
    if sub_dig != recipe.to_dict()["source"]["submission_digest"]:
        raise SystemExit("Envelope submission_digest does not match recipe.json")

    contract = registered(args.challenge, args.version)
    served_digests = [c.get("digest") for c in intake_facts.get("served_contracts", [])]
    if contract.digest not in served_digests:
        raise SystemExit(
            f"Local contract digest {contract.digest} not in door served_contracts {served_digests}"
        )

    from carbon.development_session.direct_submission import _gamma_only

    if (
        args.rail == "tao"
        and not args.preflight_only
        and _gamma_only(intake_facts.get("fee"))
    ):
        # Gamma only: the door has retired the TAO burn rail. Refused before the signer is even contacted, so
        # nothing is signed, staged or sent.
        refused = DirectIntakeRefusal("tao_burn_rail_retired")
        print(format_actionable_box(refused.code, retry=None), file=sys.stderr)
        raise refused

    signer = connect_signer(args.hotkey, socket_path=args.signer_socket)
    bound = networks.BOUND
    context = ChainContext(
        network=CARBON_NETWORK,
        endpoint=bound.endpoints[0],
        provider=bound.chain_id,
        genesis_hash=bound.genesis_hash,
        netuid=CARBON_NETUID,
    )

    def _preflight() -> dict:
        return _query_fee_preflight(
            door_url,
            intake_facts,
            signer,
            recipe,
            contract.digest,
            receiver_hk,
            context,
        )

    def _open_ledger():
        ledger_dir = work_root / "ledger"
        _seed_prior_manifest_expectations(
            ledger_dir,
            door_url,
            receiver_hk,
            recipe,
            args.hotkey,
            args.expected_manifest_digest,
        )
        opened = CampaignLedger(ledger_dir, generation=0)
        ws = ResearchWorkspace(opened, args.hotkey)
        inv = {e["name"]: e["digest"] for e in ws.inventory()}
        ws_files = staging.workspace(manifest_bytes, documents)
        for name, body in sorted(ws_files.items()):
            if name != staging.WORKSPACE_MANIFEST:
                ws.put(name, body, expected_digest=inv.get(name))
        ws.put(
            staging.WORKSPACE_MANIFEST,
            ws_files[staging.WORKSPACE_MANIFEST],
            expected_digest=inv.get(staging.WORKSPACE_MANIFEST),
        )
        return opened

    def _stage(opened) -> None:
        print(f"[1/3] Staging Level-4 graph ({sub_dig[:19]}...) on {door_url} ...")
        try:
            stage_graph_source(
                door_url,
                signer,
                ledger=opened,
                owner=args.hotkey,
                recipe=recipe,
                contract_digest=contract.digest,
                receiver=receiver_hk,
                context=context,
            )
        except DirectIntakeRefusal as refused:
            if refused.code == CAS_CONFLICT:
                print(CAS_CONFLICT_NEXT, file=sys.stderr)
            raise

    ledger = None
    staged = False
    try:
        try:
            pf_info = _preflight()
        except DirectIntakeRefusal as first:
            if first.code not in STAGE_THEN_PREFLIGHT_CODES:
                raise
            if args.preflight_only:
                # A check-only run changes nothing at the door, so it does not stage: report what a real run does.
                print(
                    format_actionable_box(
                        first.code, retry=getattr(first, "retry", None)
                    ),
                    file=sys.stderr,
                )
                print(
                    json.dumps(
                        {
                            "door": door_url,
                            "challenge": args.challenge,
                            "version": args.version,
                            "recipe_digest": recipe.digest,
                            "fee_preflight": {
                                "refused": first.code,
                                "graph_staged": False,
                            },
                            "next": PREFLIGHT_ONLY_NEXT,
                        },
                        indent=2,
                        sort_keys=True,
                    )
                )
                return 3
            # The door does not hold this exact graph yet (none, or an older one): stage it (free, no payment), then
            # check once more. Any refusal of that second check stops here, before any fee step.
            print(
                f"[Preflight] {first.code}: this door does not hold your graph yet; staging it, then checking again."
            )
            ledger = _open_ledger()
            _stage(ledger)
            staged = True
            pf_info = _preflight()
    except DirectIntakeRefusal as refused:
        print(
            format_actionable_box(refused.code, retry=getattr(refused, "retry", None)),
            file=sys.stderr,
        )
        raise

    plan = _plan_rail(args.rail, pf_info, context, args.hotkey)
    if args.preflight_only:
        print(
            json.dumps(
                {
                    "door": door_url,
                    "challenge": args.challenge,
                    "version": args.version,
                    "recipe_digest": recipe.digest,
                    "fee_preflight": pf_info,
                    "rail_plan": plan,
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 0

    if pf_info.get("fee_required") and pf_info.get("gamma_only") and args.rail == "tao":
        # Gamma only: the TAO burn rail is retired. Nothing was signed, staged or sent for a payment.
        refused = DirectIntakeRefusal("tao_burn_rail_retired")
        print(format_actionable_box(refused.code, retry=None), file=sys.stderr)
        raise refused

    if pf_info.get("fee_required"):
        fstat = pf_info.get("fee_status")
        if fstat == "CREDIT_AVAILABLE" and pf_info.get("credit_id"):
            print(
                f"[Fee Check] CREDIT_AVAILABLE ({pf_info['credit_id']}) -> 0.000 TAO new burn required (retry credit will be auto-applied)."
            )
        elif pf_info.get("unspent_gamma_spends") and pf_info.get("gamma_offered"):
            print(
                f"[Fee Check] UNSPENT_GAMMA_SPEND ({pf_info['unspent_gamma_spends'][0]}) -> 0 new payment required (existing Gamma spend will be auto-applied)."
            )
        elif pf_info.get("unspent_extrinsics"):
            print(
                f"[Fee Check] UNSPENT_BURN_AVAILABLE ({pf_info['unspent_extrinsics'][0]}) -> 0.000 TAO new burn required (existing burn will be auto-applied)."
            )
        else:
            amt_tao = pf_info.get("amount_tao", 0.0125)
            amt_rao = pf_info.get("amount_rao", 12_500_000)
            if pf_info.get("gamma_only") and plan["rail"] != "gamma":
                # Gamma only and it cannot be paid now: stop here, before staging or signing anything.
                refused = DirectIntakeRefusal(
                    "gamma_deposit_required"
                    if plan["reason"] == "deposit_short"
                    else "gamma_spend_not_available"
                )
                print(format_actionable_box(refused.code, retry=None), file=sys.stderr)
                raise refused
            if pf_info.get("gamma_only"):
                what = "2.250000000 Gamma (hotkey-signed spend: no TAO, no gas)"
                print(
                    f"[Fee Check] BURN_REQUIRED -> {what} on {args.network} netuid {context.netuid} (authorized via carbon-miner-signer --enable-gamma-spends). The TAO burn rail is retired (Gamma only): no TAO burn is used."
                )
            elif plan["rail"] == "gamma":
                what = "2.250000000 Gamma (hotkey-signed spend: no TAO, no gas)"
                print(
                    f"[Fee Check] BURN_REQUIRED -> {what} on {args.network} netuid {context.netuid} (authorized via carbon-miner-signer --enable-gamma-spends). If the Gamma spend cannot be sent, the {amt_tao:.4f} TAO burn is used instead."
                )
            else:
                what = f"{amt_tao:.6f} TAO"
                print(
                    f"[Fee Check] BURN_REQUIRED -> {amt_tao:.9f} TAO ({amt_rao:,} rao) on {args.network} netuid {context.netuid} (authorized via carbon-miner-signer; Gamma not used: {plan['reason']})."
                )
            if args.confirm and not args.yes and sys.stdin.isatty():
                ans = (
                    input(
                        f"Proceed with {what} submission fee via carbon-miner-signer? [y/N]: "
                    )
                    .strip()
                    .lower()
                )
                if ans not in ("y", "yes"):
                    print(
                        "Aborted before burning any fee (the graph was staged: staging is free)."
                        if staged
                        else "Aborted before staging or burning any fee."
                    )
                    return 1

    if ledger is None:
        ledger = _open_ledger()

    epoch_num = int(time.time())
    try:
        if staged:
            print(f"[1/3] Level-4 graph ({sub_dig[:19]}...) already staged above.")
        else:
            _stage(ledger)

        print(
            f"[2/3] Submitting recipe ({recipe.digest[:19]}...) & waiting for validator build/grade ..."
        )
        result = submit_and_wait(
            door_url,
            signer,
            root=ledger.root,
            epoch=epoch_num,
            recipe=recipe,
            contract_digest=contract.digest,
            receiver=receiver_hk,
            context=context,
            wait_s=args.wait_seconds,
            rail=args.rail,
        )
    except DirectIntakeRefusal as refused:
        print(
            format_actionable_box(refused.code, retry=getattr(refused, "retry", None)),
            file=sys.stderr,
        )
        raise

    task_id = result.get("task_id") or result.get("submission_id")
    if result.get("state") != "RECONSTRUCTED":
        feedback = None
        if isinstance(task_id, str) and task_id:
            with contextlib.suppress(Exception):
                feedback = read_exam_feedback(
                    door_url,
                    signer,
                    recipe=recipe,
                    contract_digest=contract.digest,
                    receiver=receiver_hk,
                    context=context,
                    submission_id=task_id,
                )
        sub_fb = (
            (feedback.get("submission") or {}) if isinstance(feedback, dict) else {}
        )
        fail_info = result.get("failure") or {}
        rcode = (
            (sub_fb.get("refusal_detail") if isinstance(sub_fb, dict) else None)
            or (fail_info.get("detail") if isinstance(fail_info, dict) else None)
            or (fail_info.get("code") if isinstance(fail_info, dict) else None)
            or result.get("refusal_code")
            or result.get("code")
            or result.get("state")
            or "v3_refused"
        )
        print(
            json.dumps(
                {
                    "door": door_url,
                    "recipe_digest": recipe.digest,
                    "result": result,
                    "exam_feedback": feedback,
                },
                indent=2,
                sort_keys=True,
            )
        )
        print(format_actionable_box(str(rcode)), file=sys.stderr)
        _print_law_name(str(rcode), args)
        if str(rcode) == "v3_forward_latency_exceeded":
            for line in server_timing_lines(result):
                print(line, file=sys.stderr)
        return 2

    print("[3/3] Fetching official exam feedback ...")
    feedback = read_exam_feedback(
        door_url,
        signer,
        recipe=recipe,
        contract_digest=contract.digest,
        receiver=receiver_hk,
        context=context,
        submission_id=task_id if isinstance(task_id, str) and task_id else None,
    )
    print(
        json.dumps(
            {
                "door": door_url,
                "recipe_digest": recipe.digest,
                "result": result,
                "exam_feedback": feedback,
            },
            indent=2,
            sort_keys=True,
        )
    )
    fb_status = feedback.get("status") if isinstance(feedback, dict) else None
    if fb_status == "GATE_FAILED":
        for gname in feedback.get("gate_names") or ["GATE_FAILED"]:
            print(format_actionable_box(str(gname)), file=sys.stderr)
    elif fb_status == "NOT_SCORED":
        print(
            format_actionable_box(str(feedback.get("reason") or "CANDIDATE_INVALID")),
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
