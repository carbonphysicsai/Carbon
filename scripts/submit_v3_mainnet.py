#!/usr/bin/env python3
"""One-command SN116 Carbon-JAX v3 mainnet submitter via carbon-miner-signer.

Never reads or accepts private keys or mnemonics: delegates all btauth/1 and
fee-burn signing to your running `carbon-miner-signer --enable-fee-burns finney`.

Usage:
  # Terminal 1 (leave running):
  carbon-miner-signer --wallet <WALLET> --hotkey <HOTKEY_NAME> --enable-fee-burns finney

  # Terminal 2 (export + submit in one step, or pass --envelope-dir):
  CARBON_CHAIN_NETWORK=finney python3 -B scripts/submit_v3_mainnet.py \
    --hotkey <YOUR_SS58_HOTKEY> \
    --challenge ai-coldplate-nextstate-twin --version 1.0 \
    --kit kits/coldplate-twin-template-1.0
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _resolve_door(challenge_id: str, version: str, network: str, door_override: str | None, receiver_override: str | None) -> tuple[str, str]:
    ep_path = ROOT / "scripts" / "dev" / "miner_launchpad" / "published_endpoints.json"
    eps = json.loads(ep_path.read_text(encoding="utf-8")).get("endpoints", [])
    for row in eps:
        if row.get("network") == network and row.get("challenge") == challenge_id and row.get("version") == version:
            return door_override or row["intake_url"], receiver_override or row["receiver_hotkey"]
    if door_override and receiver_override:
        return door_override, receiver_override
    raise SystemExit(f"No published {network} endpoint found for {challenge_id}@{version}; pass --door and --receiver.")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Submit a Carbon-JAX v3 recipe to an SN116 validator door via carbon-miner-signer.")
    ap.add_argument("--network", default=os.environ.get("CARBON_CHAIN_NETWORK", "finney"), choices=("finney", "testnet"))
    ap.add_argument("--hotkey", required=True, help="Registered miner hotkey SS58 address held by carbon-miner-signer")
    ap.add_argument("--signer-socket", type=Path, default=None, help="Optional carbon-miner-signer Unix socket path")
    ap.add_argument("--challenge", required=True, help="Challenge ID (e.g. ai-coldplate-nextstate-twin)")
    ap.add_argument("--version", required=True, help="Challenge version (e.g. 1.0, 2.2, 1.11)")
    ap.add_argument("--kit", type=Path, default=None, help="Path to v3 kit directory or recipe_v3.py (exports envelope automatically)")
    ap.add_argument("--envelope-dir", type=Path, default=None, help="Directory containing exported recipe.json and source-envelope.json")
    ap.add_argument("--door", default=None, help="Optional validator HTTPS door URL override")
    ap.add_argument("--receiver", default=None, help="Optional validator receiver SS58 hotkey override")
    ap.add_argument("--state-dir", type=Path, default=Path.home() / ".carbon" / "v3-submit", help="Persistent local state directory for CAS staging & task polling")
    ap.add_argument("--wait-seconds", type=float, default=1800.0, help="Max seconds to wait for remote build & official grading")
    args = ap.parse_args(argv)

    os.environ["CARBON_CHAIN_NETWORK"] = args.network

    if (args.kit is None) == (args.envelope_dir is None):
        raise SystemExit("Pass exactly one of --kit or --envelope-dir.")

    from carbon.chain import networks
    from carbon.chain.auth import BittensorMessageSigner
    from carbon.chain.external_signer import connect_signer
    from carbon.chain.models import CARBON_NETUID, CARBON_NETWORK, ChainContext
    from carbon.development_session.construction_recipe import ConstructionRecipe
    from carbon.development_session.direct_source_submission import stage_graph_source
    from carbon.development_session.direct_submission import read_exam_feedback, read_intake, submit_and_wait
    from carbon.development_session.research_control import CampaignControl
    from carbon.development_session.research_ledger import PRACTICE_ADMISSION, PRODUCT, CampaignLedger
    from carbon.development_session.research_workspace import ResearchWorkspace
    from carbon.level4 import staging
    from carbon.reconstruction.served_recipe_contract import registered

    door_url, receiver_hk = _resolve_door(args.challenge, args.version, args.network, args.door, args.receiver)
    slug = f"{args.challenge}-{args.version}-{hashlib.sha256(args.hotkey.encode('utf-8')).hexdigest()[:10]}"
    work_root = args.state_dir / slug
    work_root.mkdir(parents=True, exist_ok=True, mode=0o700)

    if args.kit is not None:
        from scripts.dev.export_submission_envelope_v3 import export_submission_envelope_v3
        env_dir = work_root / "exported_envelope"
        export_submission_envelope_v3(args.challenge, args.version, args.kit, env_dir, spec_dirs=[ROOT / "kits"])
    else:
        env_dir = args.envelope_dir

    recipe_path = env_dir / "recipe.json"
    envelope_path = env_dir / "source-envelope.json"
    if not recipe_path.is_file() or not envelope_path.is_file():
        raise SystemExit(f"Missing recipe.json or source-envelope.json in {env_dir}")

    recipe = ConstructionRecipe.from_dict(json.loads(recipe_path.read_text(encoding="utf-8")))
    sub_dig, manifest_bytes, documents = staging.from_envelope(json.loads(envelope_path.read_text(encoding="utf-8")))
    if sub_dig != recipe.to_dict()["source"]["submission_digest"]:
        raise SystemExit("Envelope submission_digest does not match recipe.json")

    contract = registered(args.challenge, args.version)
    intake_facts = read_intake(door_url)
    served_digests = [c.get("digest") for c in intake_facts.get("served_contracts", [])]
    if contract.digest not in served_digests:
        raise SystemExit(f"Local contract digest {contract.digest} not in door served_contracts {served_digests}")
    if intake_facts.get("closed_to_new_submissions"):
        raise SystemExit(f"Door {door_url} currently has closed_to_new_submissions=true")

    ext_signer = connect_signer(args.hotkey, socket_path=args.signer_socket)
    signer = BittensorMessageSigner(ext_signer)
    bound = networks.BOUND
    context = ChainContext(
        network=CARBON_NETWORK,
        endpoint=bound.endpoints[0],
        provider=bound.chain_id,
        genesis_hash=bound.genesis_hash,
        netuid=CARBON_NETUID,
    )

    ledger_dir = work_root / "ledger"
    ident = hashlib.sha256(args.hotkey.encode("utf-8")).hexdigest()
    ledger = CampaignLedger(ledger_dir, generation=0)
    CampaignControl(ledger)
    if ledger.frozen() is None:
        ledger.freeze({
            "schema": PRODUCT,
            "campaign_id": f"v3-{slug[:24]}",
            "principal": f"practice:{ident}",
            "owner": args.hotkey,
            "runtime": {"kind": "v3_cpu"},
            "admission": {"admission": PRACTICE_ADMISSION, "network": args.network, "identity": ident},
            "receiver_binding": {"intake_url": door_url},
            "implementation": {"kind": "v3"},
            "objective": "v3 mainnet submission",
            "sampling": "fixed",
            "control": "direct",
            "selection": "recipe",
            "replica_policy": "one",
            "provider": "direct_v3",
        })

    ws = ResearchWorkspace(ledger, args.hotkey)
    inv = {e["name"]: e["digest"] for e in ws.inventory()}
    ws_files = staging.workspace(manifest_bytes, documents)
    for name, body in sorted(ws_files.items()):
        if name != staging.WORKSPACE_MANIFEST:
            ws.put(name, body, expected_digest=inv.get(name))
    ws.put(staging.WORKSPACE_MANIFEST, ws_files[staging.WORKSPACE_MANIFEST], expected_digest=inv.get(staging.WORKSPACE_MANIFEST))

    epoch_num = int(time.time())
    print(f"[1/3] Staging Level-4 graph ({sub_dig[:19]}...) on {door_url} ...")
    stage_graph_source(
        door_url,
        signer,
        ledger=ledger,
        owner=args.hotkey,
        recipe=recipe,
        contract_digest=contract.digest,
        receiver=receiver_hk,
        context=context,
    )

    print(f"[2/3] Submitting recipe ({recipe.digest[:19]}...) & waiting for validator build/grade ...")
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
    )

    print(f"[3/3] Fetching official exam feedback ...")
    feedback = read_exam_feedback(
        door_url,
        signer,
        recipe=recipe,
        contract_digest=contract.digest,
        receiver=receiver_hk,
        context=context,
    )
    print(json.dumps({"door": door_url, "recipe_digest": recipe.digest, "result": result, "exam_feedback": feedback}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
