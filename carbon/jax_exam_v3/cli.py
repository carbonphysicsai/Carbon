"""One-command Carbon-JAX v3 CLI: preflight, build-and-verify-kit, seal-pack, grade-submission."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

from .adapter_v3 import build_and_audit_v3
from .auditor_v3 import preflight_kit
from .contract_v3 import ContractV3Refused
from .registry_v3 import default_train_data, spec_for
from .scorer_v3 import grade_submission, seal_pack
from .trainer_v3 import save_v3_state, train_v3


def _try_emit_envelope(
    cid: str, ver: str, kit: Path, out_dir: Path, cfg: dict, sdirs: list[Path] | None
) -> dict:
    try:
        from scripts.dev.export_submission_envelope_v3 import (
            export_submission_envelope_v3,
        )

        return export_submission_envelope_v3(
            cid, ver, kit, out_dir, config_override=cfg, spec_dirs=sdirs
        )
    except (ImportError, OSError, ValueError, RuntimeError):
        return {}


def _load_u_scales(path: Path) -> np.ndarray:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, list):
        return np.asarray(raw, dtype=np.float64)
    if isinstance(raw, dict):
        return np.asarray(
            raw["u_scales"] if "u_scales" in raw else list(raw.values()),
            dtype=np.float64,
        )
    raise ValueError("invalid u-scales JSON")


def _print_preflight(rep: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(rep, indent=2, sort_keys=True))
        return
    b, t, g, l, p, st = (
        rep["budgets"],
        rep["timing"],
        rep["gradients"],
        rep["laws"],
        rep["public_accuracy"],
        rep["self_trust"],
    )
    print(
        f"Preflight {rep['challenge_id']}@{rep['version']}: {'PASS' if rep['ok'] else 'FAIL'} errors={rep['errors']}"
    )
    print(
        f"  Budgets: params={b['param_bytes']}/{b['param_bytes_max']}B kit={b['kit_bytes']}/{b['kit_bytes_max']}B fconst={b['float_const_bytes']}/{b['float_const_bytes_max']}B nfconst={b['non_float_const_bytes']}/{b['non_float_const_bytes_max']}B"
    )
    print(
        f"  Timing:  compile={t['compile_s']}s fwd={t['fwd_median_ms']}ms/{t['fwd_limit_ms']}ms vg={t['vg_median_ms']}ms/{t['vg_limit_ms']}ms zero_coords={g['zero_grad_coords']}"
    )
    print(f"  Laws:    passed={l['passed']} err={l['error']} margins={l['margins']}")
    print(
        f"  Public:  cal_rows={p['cal_rows']} oof_rmse={p['oof_rmse']} oof_nrmse={p['oof_norm_rmse']} trust={st['bucket']} (z2={st['mean_z2']})"
    )
    if rep["hints"]:
        print("  Hints:   " + " | ".join(rep["hints"]))
    if rep["errors"]:
        from carbon.development_session.refusal_catalog_v3 import format_actionable_box

        for ec in dict.fromkeys(rep["errors"]):
            print(format_actionable_box(ec))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m carbon.jax_exam_v3.cli")
    sub = p.add_subparsers(dest="cmd", required=True)

    pf = sub.add_parser("preflight")
    for a, kw in (
        ("--challenge", {"required": True}),
        ("--version", {"required": True}),
        ("--kit", {"required": True, "type": Path}),
        ("--spec-dir", {"action": "append", "type": Path}),
        ("--seed", {"type": int, "default": 0}),
        ("--json", {"action": "store_true"}),
    ):
        pf.add_argument(a, **kw)
    b = sub.add_parser("build-and-verify-kit")
    for a, kw in (
        ("--challenge", {"required": True}),
        ("--version", {"required": True}),
        ("--kit", {"required": True, "type": Path}),
        ("--out-dir", {"type": Path}),
        ("--spec-dir", {"action": "append", "type": Path}),
        ("--seed", {"type": int, "default": 0}),
    ):
        b.add_argument(a, **kw)
    s = sub.add_parser("seal-pack")
    for a, kw in (
        ("--challenge", {"required": True}),
        ("--version", {"required": True}),
        ("--records-jsonl", {"required": True, "type": Path}),
        ("--public-train-npz", {"required": True, "type": Path}),
        ("--out-dir", {"required": True, "type": Path}),
        ("--in-range-jsonl", {"type": Path}),
        ("--in-range-fraction", {"type": float, "default": 0.15}),
        ("--u-scales-json", {"required": True, "type": Path}),
        ("--zero-panel-recipes", {"nargs": "+", "required": True, "type": Path}),
        ("--spec-dir", {"action": "append", "type": Path}),
        ("--n-min", {"type": int, "default": 12}),
        ("--h-min", {"type": float, "default": 2.25}),
        ("--h-lo", {"type": float, "default": 2.0}),
        ("--floor-u", {"type": float, "default": 0.03}),
        ("--in-range-p90-limit", {"type": float, "default": 3.0}),
        ("--seed", {"type": int, "default": 0}),
        ("--evaluation-pack-snapshot", {"type": Path}),
        ("--tangent-weight", {"type": float, "default": None}),
        ("--tangent-u-scales", {"type": Path, "default": None}),
    ):
        s.add_argument(a, **kw)
    g = sub.add_parser("grade-submission")
    for a, kw in (
        ("--sealed-pack", {"required": True, "type": Path}),
        ("--kit", {"required": True, "type": Path}),
        ("--out-dir", {"type": Path}),
        ("--spec-dir", {"action": "append", "type": Path}),
        ("--seed", {"type": int, "default": 0}),
    ):
        g.add_argument(a, **kw)
    er = sub.add_parser("explain-refusal")
    er.add_argument("code")
    er.add_argument("--json", action="store_true")

    args = p.parse_args(argv)
    sdirs = getattr(args, "spec_dir", None)
    try:
        if args.cmd == "explain-refusal":
            from carbon.development_session.refusal_catalog_v3 import (
                explain,
                format_actionable_box,
            )

            print(
                json.dumps(explain(args.code).to_dict(), indent=2, sort_keys=True)
                if args.json
                else format_actionable_box(args.code)
            )
            return 0
        if args.cmd == "preflight":
            rep = preflight_kit(
                spec_for(args.challenge, args.version, spec_dirs=sdirs),
                args.kit,
                seed=args.seed,
            )
            _print_preflight(rep, args.json)
            return 0 if rep["ok"] else 2
        if args.cmd == "build-and-verify-kit":
            model, audit = build_and_audit_v3(
                args.challenge,
                args.version,
                args.kit,
                seed=args.seed,
                out_dir=args.out_dir,
                spec_dirs=sdirs,
            )
            env_rep = (
                (
                    save_v3_state(model, args.out_dir),
                    _try_emit_envelope(
                        args.challenge,
                        args.version,
                        args.kit,
                        args.out_dir,
                        model.recipe.config,
                        sdirs,
                    ),
                )[1]
                if args.out_dir is not None
                else {}
            )
            print(
                json.dumps(
                    {
                        "status": "ADMITTED",
                        "train_metrics": model.train_metrics,
                        "audit": audit,
                        **({"submission_envelope": env_rep} if env_rep else {}),
                    },
                    indent=2,
                    sort_keys=True,
                )
            )
            return 0
        if args.cmd == "seal-pack":
            res = seal_pack(
                spec_for(args.challenge, args.version, spec_dirs=sdirs),
                records_jsonl=args.records_jsonl,
                public_train_npz=args.public_train_npz,
                u_scales=_load_u_scales(args.u_scales_json),
                zero_panel_recipes=list(args.zero_panel_recipes),
                out_dir=args.out_dir,
                in_range_jsonl=args.in_range_jsonl,
                in_range_fraction=args.in_range_fraction,
                n_min=args.n_min,
                h_min=args.h_min,
                h_lo=args.h_lo,
                floor_u=args.floor_u,
                in_range_p90_limit=args.in_range_p90_limit,
                seed=args.seed,
                evaluation_pack_snapshot_dir=args.evaluation_pack_snapshot,
                tangent_weight=args.tangent_weight,
                tangent_u_scales=(
                    _load_u_scales(args.tangent_u_scales)
                    if args.tangent_u_scales
                    else None
                ),
            )
            print(json.dumps(res, indent=2, sort_keys=True))
            return 0
        man = json.loads(
            (args.sealed_pack / "sealed_manifest_v3.json").read_text(encoding="utf-8")
        )
        sp = spec_for(man["challenge_id"], man["version"], spec_dirs=sdirs)
        tr_x, tr_y, sf = default_train_data(sp)
        model = train_v3(sp, args.kit, tr_x, tr_y, seed=args.seed, sigma_floor=sf)
        receipt = grade_submission(
            sp, model, args.sealed_pack, train_inputs=tr_x, out_dir=args.out_dir
        )
        print(json.dumps(receipt, indent=2, sort_keys=True))
        return 0 if receipt["koth_admitted"] else 1
    except ContractV3Refused as exc:
        from carbon.development_session.refusal_catalog_v3 import explain

        e = explain(exc.code)
        print(
            json.dumps(
                {
                    "status": "REFUSED",
                    "code": exc.code,
                    "detail": exc.detail,
                    "what_failed": e.what_failed,
                    "how_to_fix": e.how_to_fix,
                }
            ),
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
