"""Constitutional invariant (`AGENTS.md` §6.11, `B1`, `B2`):
- Submission fee modules never reach scoring, weights, KOTH, Ladder, or top-level receiver imports.
- `pyproject.toml` and `carbon/reconstruction/worker/build_inputs.txt` carry no fee edits (`B1`),
  and `lean_recipe._source_identity()` / `_implementation_identity()` remain untouched.
- No live `submission_fee_policy.json` is tracked inside `scripts/validator_host_classes/` (`B2`).
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.invariant

ROOT = Path(__file__).resolve().parents[2]
FEE_MODULES = (
    "carbon.chain.fee_burns",
    "carbon.chain.fee_poster",
    "carbon.chain.gamma_poster",
    "carbon.challenge_validator.submission_fee",
)
#: Protected scientific, ranking, and reward surfaces that must never load fee code.
SURFACES = (
    "carbon/scoring",
    "carbon/rewards",
    "carbon/chain/sdk_weights.py",
    "carbon/challenge_validator/scoring.py",
    "carbon/challenge_validator/battery_scoring.py",
    "carbon/challenge_validator/cooling_scoring.py",
    "carbon/challenge_validator/design_scoring.py",
    "carbon/challenge_validator/motor_scoring.py",
    "carbon/challenge_validator/koth_registry.py",
    "carbon/challenge_validator/ladder_store.py",
    "carbon/challenge_validator/exam_cap.py",
    "carbon/challenge_validator/direct_intake.py",
    "carbon/challenge_validator/direct_receiver.py",
    "carbon/challenge_validator/lean_recipe_retention.py",
    "carbon/challenge_validator/version_close.py",
    # PR 1437 C7: the operator remedy tools name submission_fee only inside an applied
    # remedy (`_fee_refusal`); importing them must still load no fee module
    "carbon/challenge_validator/infra_requeue.py",
    # the relaunch regrade tool (owner RELAUNCH-REGRADE-ALL-5DEC-PAID-SUBMISSIONS-LEADER-IS-KING) names submission_fee
    # only inside its lazy credit guard and settlement consume, so importing it loads no fee module
    "carbon/challenge_validator/relaunch_rebind.py",
    "scripts/dev/miner_launchpad/controller.py",
)
#: Closed allow-list of files in `carbon/` and `scripts/` that may name the new fee modules.
NAMERS = {
    "carbon/chain/fee_burns.py",
    "carbon/chain/fee_poster.py",
    # the Dual-Rail Gamma twin of the fee poster (owner DUAL-RAIL-GAMMA-FEES-12-DOORS-SIGNER)
    "carbon/chain/gamma_poster.py",
    "carbon/chain/external_signer.py",
    "carbon/challenge_validator/submission_fee.py",
    "carbon/challenge_validator/version_close.py",
    # C7 (owner: a credit OR a free re-run, never both): a lazy call on apply only, and a
    # protected SURFACE above, so importing the tool still loads no fee module
    "carbon/challenge_validator/infra_requeue.py",
    "carbon/challenge_validator/direct_intake.py",
    "carbon/challenge_validator/direct_receiver.py",
    "carbon/development_session/direct_submission.py",
    # the relaunch regrade tool: the same C7 credit guard on the OLD door (a credit OR a regrade, never both) and the
    # consume of the original settlement, each a lazy import on apply only; a protected SURFACE above
    "carbon/challenge_validator/relaunch_rebind.py",
    "scripts/dev/rehearse_testnet_submission_fee.py",
}
#: Dual-Rail Gamma (owner DUAL-RAIL-GAMMA-FEES-12-DOORS-SIGNER): the door's Gamma reader and arming modules are fee
#: modules for the leak walk and may name the fee modules (kept apart from the base lists so other fee patches compose)
FEE_MODULES += (
    "carbon.chain.gamma_spends",
    "carbon.challenge_validator.gamma_fee",
)
NAMERS |= {
    "carbon/chain/gamma_spends.py",
    "carbon/challenge_validator/gamma_fee.py",
}


def _attack_store_check():
    path = ROOT / "tests/invariants/test_attack_store_unreachable.py"
    spec = importlib.util.spec_from_file_location("_fee_walk", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CHECK = _attack_store_check()


def _modules(root: Path, surfaces: tuple[str, ...]) -> list[str]:
    names = []
    for path in CHECK._starts(root, surfaces):
        names.append(CHECK.SCAN._module_name(path, root))
    return sorted(set(names))


def _leaked(loaded: set[str]) -> list[str]:
    return sorted(
        name
        for name in loaded
        if any(name == f or name.startswith(f + ".") for f in FEE_MODULES)
    )


def test_importing_scoring_weights_koth_ladder_and_receivers_loads_no_submission_fee_module():
    for surface in SURFACES:
        assert (ROOT / surface).exists(), surface
    modules = _modules(ROOT, SURFACES)
    assert "carbon.scoring.grade_feedback" in modules
    # private code/main has no settlement waterfall module (another team, public review only): the walk
    # must still see the rewards package
    assert "carbon.rewards.core" in modules
    assert "carbon.challenge_validator.direct_intake" in modules
    assert "carbon.challenge_validator.direct_receiver" in modules
    assert "carbon.challenge_validator.version_close" in modules
    loaded, _ = CHECK.import_all(modules)
    assert set(modules) <= loaded
    assert not _leaked(loaded)


def test_only_allowlisted_intake_signer_and_client_modules_name_submission_fee_modules():
    pattern = re.compile(r"\b(?:fee_burns|fee_poster|submission_fee)\b")
    found = set()
    for top in ("carbon", "scripts"):
        for path in (ROOT / top).rglob("*.py"):
            if pattern.search(path.read_text(encoding="utf-8", errors="replace")):
                found.add(path.relative_to(ROOT).as_posix())
    assert found <= NAMERS, sorted(found - NAMERS)
    assert "carbon/challenge_validator/submission_fee.py" in found
    assert "carbon/chain/fee_burns.py" in found


def test_planted_submission_fee_import_in_scoring_fails_runtime_check(tmp_path: Path):
    for name, text in {
        "carbon/__init__.py": "",
        "carbon/scoring/__init__.py": "",
        "carbon/scoring/planted.py": (
            "from carbon.challenge_validator import submission_fee\n"
        ),
        "carbon/challenge_validator/__init__.py": "",
        "carbon/challenge_validator/submission_fee.py": "X = 1\n",
    }.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    loaded, _ = CHECK.import_all(_modules(tmp_path, ("carbon/scoring",)), root=tmp_path)
    assert _leaked(loaded) == ["carbon.challenge_validator.submission_fee"]


def test_miner_signer_fee_burn_imports_nothing_from_carbon():
    signer_file = ROOT / "carbon_miner_signer/fee_burn.py"
    text = signer_file.read_text(encoding="utf-8")
    assert not re.search(r"^\s*(?:from|import)\s+carbon\b", text, re.MULTILINE)
    assert not (ROOT / "carbon_miner_signer/fee_burn_record.json").exists()


def test_worker_build_inputs_source_identity_and_repo_policy_cleanliness():
    """Enforce `B1`, `B2`, and actual `_source_identity()` assertion."""
    pyproject_text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "fee_burn_record" not in pyproject_text
    assert not (
        ROOT / "scripts/validator_host_classes/submission_fee_policy.json"
    ).exists()

    build_inputs = {
        line.strip()
        for line in (ROOT / "carbon/reconstruction/worker/build_inputs.txt")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    fee_paths = {
        "carbon/chain/fee_burns.py",
        "carbon/chain/fee_poster.py",
        "carbon/challenge_validator/submission_fee.py",
        "carbon_miner_signer/fee_burn.py",
    }
    assert not (build_inputs & fee_paths)

    from carbon.challenge_validator import lean_recipe

    source_paths = {str(p) for p in getattr(lean_recipe, "_SOURCE_PATHS", ())}
    assert not (source_paths & fee_paths)
    # `N17`: pin the private code/main worker digests (release FEE_PORT_IDENTITIES: equal on 38f89c65,
    # 5814c5a7 and the port), so any accidental movement by fee code fails CI. Moved on purpose by the synthetic_test
    # entry portfolio (exam_registry.py is a worker source file; release SYNSTATE_IDENTITIES, row 14066), then by
    # research_carrier / research_tasks (worker sources: no-box CPU wall and Motor 1.9 build wall never count, L7/L11),
    # then by the fee review fixes (lean_recipe, research_carrier, research_tasks; release IDENT_g168_46202d9b),
    # then by the Motor 1.9 testnet 567 head on stand-in R (exam_registry path C filter; release IDENT_g168_4f74351d),
    # then by graph trainer v5 (physical_graph_trainer_v5 a new worker source; adapter_v2 and the graph worker stage it
    # for versions naming trainer v5 only; release IDENT relaunch line on 7225a494, 5 Dec 2026), then by the GPU
    # precision fix (level4/interpret.py binds an unset matmul precision at HIGHEST; owner GPU-PRECISION-FIX-NOW-ALL-3;
    # release IDENT relaunch line on ac198f9b, 6 Dec 2026), then by the 9 Dec 2026 public sync (physical_graph_trainer_v6
    # added as a worker source). Both pins below are what this repository's own tree computes. The live doors run their
    # own tree's identity (dc72f4ac on 13 Dec 2026), which the door-to-worker gate checks with v3_door_source_identity;
    # this test is not that gate and does not claim the doors run this value.
    # The Wave 3B-1 public release moved both pins on purpose: it adds refusal codes to
    # development_session/build_refusal_v2.py, which is a worker source file.
    assert (
        lean_recipe._source_identity()
        == "sha256:0a6caececc8230bdd562cf91da81caf715254faffb6fe8e88225113cf0fefde9"
    )
    assert (
        lean_recipe._implementation_identity()
        == "sha256:d34120a4e141c75a2c4ff4217cf4c188fca4b4d325afbb3adb08fdda1e372545"
    )
