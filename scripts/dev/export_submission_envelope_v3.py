"""Turnkey Carbon-JAX v3 miner submission envelope emitter (`source-envelope.json` + `recipe.json`).

Closes Cutover Hole #4: compiles a `v3` kit (`recipe_v3.py` or kit directory) into a deterministic
Level-4 `source-envelope.json`, binds all `exam_registry.json` / `physical_material` digests
(`train_digest`, `interface_digest`, `construction_limits_digest`, `output.interface_digest`),
validates via `ConstructionRecipe.from_dict` and `staging.from_envelope`, and writes ready-to-submit
`source-envelope.json` + `recipe.json` (plus optional `submission/` directory).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _sha_prefixed(raw: bytes) -> str:
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def export_submission_envelope_v3(
    challenge_id: str,
    version: str,
    kit_path: Path | str,
    out_dir: Path | str,
    *,
    config_override: Mapping[str, Any] | None = None,
    spec_dirs: list[Path | str] | None = None,
    write_submission_dir: bool = False,
) -> dict[str, str]:
    """Write ready-to-submit `source-envelope.json` and `recipe.json` into `out_dir`."""
    import jax
    import jax.numpy as jnp

    from carbon.challenge_kit import physical_material
    from carbon.development_session.construction_recipe import (
        ConstructionRecipe,
        trust_declaration_digest,
    )
    from carbon.development_session.profile import canonical
    from carbon.jax_exam_v3 import (
        ComponentSpec,
        PolicySpec,
        export_portable_graphs,
        load_recipe,
        spec_for,
    )
    from carbon.level4 import allowlist as allowlist_mod
    from carbon.level4 import graph as l4_graph
    from carbon.level4 import staging

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    sp = spec_for(challenge_id, version, spec_dirs=spec_dirs)
    rec = load_recipe(Path(kit_path))
    cfg = dict(rec.config)
    if config_override is not None:
        cfg.update(dict(config_override))

    from carbon.jax_exam_v3.contract_v3 import enable_x64

    al = allowlist_mod.Allowlist(allowlist_mod.v8_bytes())
    with enable_x64(sp.dtype == "float64"):
        kit_j = {k: jnp.asarray(v) for k, v in sp.kit_tensors.items()}
        params0 = rec.init(jax.random.PRNGKey(0), kit_j)
        docs, _ = export_portable_graphs(sp, rec, params0, allowlist=al)

    if isinstance(sp, ComponentSpec):
        fwd_bytes = l4_graph.dumps(docs["forward_graph.json"])
        fwd_dig = _sha_prefixed(fwd_bytes)
        manifest = canonical({"schema": "carbon.level4.manifest.v1", "documents": {"forward": fwd_dig}})
        files = {fwd_dig: fwd_bytes}
    elif isinstance(sp, PolicySpec):
        ip_bytes = l4_graph.dumps(docs["init_policy_graph.json"])
        act_bytes = l4_graph.dumps(docs["act_graph.json"])
        ip_dig, act_dig = _sha_prefixed(ip_bytes), _sha_prefixed(act_bytes)
        manifest = canonical(
            {"schema": "carbon.level4.manifest.v1", "documents": {"init_policy": ip_dig, "act": act_dig}}
        )
        files = {ip_dig: ip_bytes, act_dig: act_bytes}
    else:
        init_bytes = l4_graph.dumps(docs["init_state_graph.json"])
        step_bytes = l4_graph.dumps(docs["step_graph.json"])
        init_dig, step_dig = _sha_prefixed(init_bytes), _sha_prefixed(step_bytes)
        manifest = canonical(
            {"schema": "carbon.level4.manifest.v1", "documents": {"init_state": init_dig, "step": step_dig}}
        )
        files = {init_dig: init_bytes, step_dig: step_bytes}

    sub_digest = staging.check(manifest, files)
    env_doc = staging.envelope(manifest, files)
    env_path = out / "source-envelope.json"
    env_path.write_bytes(canonical(env_doc))
    rt_dig, _, _ = staging.from_envelope(json.loads(env_path.read_text(encoding="utf-8")))
    if rt_dig != sub_digest:
        raise RuntimeError(f"Envelope roundtrip digest mismatch: {rt_dig} != {sub_digest}")

    if write_submission_dir:
        sub_dir = out / "submission"
        if sub_dir.exists():
            shutil.rmtree(sub_dir)
        sub_dir.mkdir(parents=True, exist_ok=True)
        (sub_dir / "manifest.json").write_bytes(manifest)
        for dig, raw in files.items():
            (sub_dir / f"{dig[7:]}.json").write_bytes(raw)

    material = physical_material.bundle_material(challenge_id, version)
    kit_meta = material["construction_kit"]
    train_frac = float(cfg.get("train_fraction", 0.85))
    rec_dict = {
        "schema": "carbon.construction-recipe.v1",
        "challenge": {
            "id": challenge_id,
            "version": version,
            "train_digest": kit_meta["train_digest"],
            "interface_digest": kit_meta["interface_digest"],
            "construction_limits_digest": kit_meta["construction_limits_digest"],
        },
        "source": {
            "kind": "graph",
            "submission_digest": sub_digest,
        },
        "procedure": {
            "entrypoint": None,
            "configuration": {"trainer": "jax_v3", **cfg},
            "train_use": {"dataset": "public_train", "train_fraction": train_frac},
            "initial_state": None,
        },
        "output": {
            "format": "carbon.numeric-graph.v1",
            "interface_digest": trust_declaration_digest(kit_meta["interface_digest"]),
        },
    }
    rec_obj = ConstructionRecipe.from_dict(rec_dict)
    rec_path = out / "recipe.json"
    rec_path.write_text(json.dumps(rec_obj.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {
        "submission_digest": sub_digest,
        "recipe_digest": rec_obj.digest,
        "source_envelope_path": str(env_path),
        "recipe_json_path": str(rec_path),
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Export turnkey Carbon-JAX v3 source-envelope.json + recipe.json")
    p.add_argument("--challenge", required=True)
    p.add_argument("--version", required=True)
    p.add_argument("--kit", required=True, type=Path)
    p.add_argument("--out-dir", required=True, type=Path)
    p.add_argument("--spec-dir", action="append", type=Path)
    p.add_argument("--write-submission-dir", action="store_true")
    args = p.parse_args(argv)
    rep = export_submission_envelope_v3(
        args.challenge,
        args.version,
        args.kit,
        args.out_dir,
        spec_dirs=args.spec_dir,
        write_submission_dir=args.write_submission_dir,
    )
    print(json.dumps(rep, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
