"""The graph route v2 versions' rebuild wall (OWNER-SANDBOX-REBUILD-WALL-01, testnet,
reset to 648 s by OWNER-REBUILD-WALL-11MIN-01; the Validator's design and conditions,
2026-10-23).

Motor 1.4, Cooling 1.4, F08 1.5 and F02 2.4 build and infer under a 648 s
wall (947 s for the whole task), in their limits document and in the launch; every older version stays
byte for byte at 600 s. Claims tested:

- each new version's limits document moves only by its wall fields (build,
  inference, whole task): set back to 600/600/1800 they reproduce the document served
  before this change;
- the older versions' kits are unchanged (`test_graph_route_v2.BASE_KITS`)
  and the shared C-03 profiles keep their digests;
- the sandbox enforces the wall: a new version's launch runs under 648 s
  (its profile states it), an older one is refused beyond 600 s, and the
  longer wall is never available to the miner lane, the G5 lane or
  dependency preparation.
"""

from __future__ import annotations

import pytest
import rc43_surfaces
import registry_rows
from test_graph_route_v2 import BASE_KITS, OVERLAY

from carbon.challenge_kit import physical_material, version_registry
from carbon.challenge_kit.version_registry import REBUILD_LIMIT_SECONDS
from carbon.development_session import bundle_construction_worker as worker
from carbon.development_session.profile import canonical, digest
from carbon.development_session.research_carrier import (
    G5_PROVENANCE,
    LIBRARY_BUILD_PROVENANCE,
    LIBRARY_PREP_PROVENANCE,
    _run_locked,
    _worker_profile,
)

#: The served v2 versions: a row-served path C stand-in-only version is not served off an explicitly testnet door.
NEW = sorted(
    k
    for k in version_registry.keys(graph_adapter="v2")
    if registry_rows.served_version(k)
)
WALLS = ("build_wall_seconds_max", "inference_wall_seconds_max")

#: Each new version's limits digest as served at 600 s (rc8 1ea4c49ad), the
#: document its 600-second form must reproduce.
AT_600 = {
    ("chip-cold-plate", "1.4"): (
        "203847f2cdd826190a1a2b607f5d9fd750e7e76882d9b103942ac7545906ac29"
    ),
    ("electric-motor-magnetics", "1.4"): (
        "07d08ec38eda6f78b34880846e3dc9cbbf840b2f732cd5517b77373a6fe71d45"
    ),
    ("f02", "2.4"): "639c1bfb05965cde5bab24e1e95271dbc6df8de4d48a57068cbb9ff18c5dc3eb",
    ("f08-ribbed-bracket", "1.5"): (
        "ae6be62f31881aa2ce41e5dd631349672d101fdb4b351e9a3260f4bf0e8e3650"
    ),
    # the pool-graded versions (M2/M3; new, pre-publish): the same form, computed at their registration
    ("chip-cold-plate", "1.5"): (
        "b38c41dab4e087f54602a4a581658044976035bc0edb5782129a770424c1ab5c"
    ),
    ("electric-motor-magnetics", "1.5"): (
        "24040368eb188187769166a542af6a47d94069da218ccc00c9fad0577a1e171c"
    ),
    ("f02", "2.5"): "d846146d851e09ca0091ba1cb4a23a253cd5355cff396c44a3e6bb6bfed9cfb5",
    ("f08-ribbed-bracket", "1.6"): (
        "56e2cf8577153a9e15c460a0a846c87ed70fc54c8792fbe1141cf9377fa0d175"
    ),
    # Prospective identity measured on the canonical VM; no old pin changes.
    ("f08-ribbed-bracket", "1.7"): (
        "097f30513609ad91078d46896f1e78e3aede884a5bddb0ec87c195eb35c40c0f"
    ),
}
#: The two new versions whose served catalog the catalog freeze moved (frozen
#: catalog 0530c1d41, "catalog v2 entries"): the catalog digest served at rc10
#: 385bc1279 and the 600-second limits digest then. Their documents differ now
#: in `backbone_catalog.digest` only (asserted below). Motor 1.4 and Ribbed
#: Bracket 1.5 did not move.
FREEZE_MOVED = {
    ("chip-cold-plate", "1.4"): (
        "sha256:f6a9b9c5ca937cd491d9df97c43e309832f87f2897cce2828e8810e3f2cc5924",
        "35f7a59244dc715b62915758b9896c6069d1169c5ac244595db4e8b9d5ec9e60",
    ),
    ("f02", "2.4"): (
        "sha256:a33b56d54e804f3bd2c82580cd518b54c1296e82a3a020b4cfe1d67830bdc63d",
        "a6195b4ea335306f10ad647caf9d9f51748b9ca0339916ac69ddb5c0ebd2c50c",
    ),
}
#: The new versions' kits, re-pinned once: new version, pre-publish,
#: OWNER-SANDBOX-REBUILD-WALL-01.
NEW_KITS = {
    ("chip-cold-plate", "1.4"): (
        "afd16c41239081cef4a4447b6fc725d3506c72fb489ad79b13ffe0c7a7c930a0"
    ),
    ("electric-motor-magnetics", "1.4"): (
        "a6c1c9f13bed863ae427caaf6898c311dbda59f4f654184fea87c2ce8f37a40d"
    ),
    ("f02", "2.4"): "eec25b85d0cd31b5b35db0eb6441cb8428b2c2f874de7c9c6512c16807071dfa",
    ("f08-ribbed-bracket", "1.5"): (
        "c50a11fd96f410b633ddf9440b760667a8da5dc2ad38808986dadf14d2e22afc"
    ),
    ("chip-cold-plate", "1.5"): (
        "7bfb4366cba785d11546aa6882ae13c3a457cba6e88df02b662becf61d68ee72"
    ),
    ("chip-cold-plate", "1.6"): (
        "39a7b6fe1c19274382097a0d41bc0b20ca18a4b0b2be9ba411b0986d29017215"
    ),
    ("electric-motor-magnetics", "1.5"): (
        "391dbddcf047326654b172f3e8b34cd6fa10070cbdec071981867e8b4e0f186f"
    ),
    ("f02", "2.5"): "567f31adcab3cb3ab0b7385eb2c1a89f63016a61fa130489c6ea3b5eb87e04e1",
    ("f08-ribbed-bracket", "1.6"): (
        "44a9dbf57444cdf6b484fe9b76aa690c3acb7bf24667060dc2971f6b3220d4d8"
    ),
    ("f08-ribbed-bracket", "1.7"): (
        "b7834da20f87ba2d55288a370d6f1ca407d00cef19699a3cb7ff5bfe593e751b"
    ),
}
#: The shared C-03 profiles (CPU build, G5 compile) at rc8 1ea4c49ad.
C03_PROFILES = {
    LIBRARY_BUILD_PROVENANCE: (
        "sha256:0d1168fb5bbffde24617c54df2cedfcb092d73b97f88fa8aae400f430869347f"
    ),
    G5_PROVENANCE: (
        "sha256:8893b027e89a6635964f45704afad73fcfc2a2dcefaec899a1a45457ab17dd7e"
    ),
}


def _limits(cid, version):
    # the version's own public module: a version a build row serves (RB 2.0, f08_v2_public) has its own, never its family's
    return physical_material._public(cid, version).construction_limits_document(
        cid, version
    )


def _binding(cid, version):
    kit = physical_material.construction_kit(cid, version)
    return {
        "challenge_id": cid,
        "challenge_version": version,
        "train_digest": kit["train_digest"],
        "interface_digest": kit["interface_digest"],
        "construction_limits_digest": kit["construction_limits_digest"],
    }


def test_exactly_the_graph_route_v2_versions_declare_the_wall():
    assert REBUILD_LIMIT_SECONDS == 648
    # the pinned versions, plus the overlay versions (each checked by property below, never pinned here)
    assert [key for key in NEW if key not in OVERLAY] == sorted(NEW_KITS)
    assert set(OVERLAY) <= set(NEW)
    assert set(AT_600) == set(NEW_KITS) - {("chip-cold-plate", "1.6")}
    for key, entry in version_registry.VERSIONS.items():
        if not registry_rows.served_version(key):
            # a stand-in-only version off testnet: its overlay wall is checked on testnet
            continue
        expected = REBUILD_LIMIT_SECONDS if key in NEW_KITS or key in OVERLAY else None
        assert entry.rebuild_wall_seconds == expected, key


@pytest.mark.parametrize("key", NEW)
def test_a_new_version_moves_only_by_its_wall_fields(key, monkeypatch):
    from carbon.challenge_kit import served_versions

    if key not in OVERLAY:
        assert physical_material.construction_kit(*key)[
            "construction_limits_digest"
        ] == ("sha256:" + NEW_KITS[key])
    # The rc8 document predates the large-profile publication (a separate move,
    # pinned by test_published_policy_is_enforced): the wall is checked before it.
    monkeypatch.setattr(served_versions, "worker_resources", lambda *_: None)
    rc43_surfaces.learning_rate_as_in_rc43(monkeypatch)
    document = _limits(*key)
    policy = document["reconstruction_resource_policy"]
    assert [policy[name] for name in WALLS] == [REBUILD_LIMIT_SECONDS] * 2
    # the whole-task wall: 947, or the version's own owner-set override (Motor 1.8: 1590, `task_wall_overrides`)
    from carbon.challenge_kit import task_wall_overrides

    assert policy[
        "total_reconstruction_wall_seconds_max"
    ] == task_wall_overrides.OVERRIDES.get(key, 947)
    at_600 = {
        **document,
        "reconstruction_resource_policy": {
            **policy,
            **dict.fromkeys(WALLS, 600),
            "total_reconstruction_wall_seconds_max": 1800,
        },
    }
    key_600 = key
    entry = version_registry.entry(*key)
    # where the version's TRAIN lineage starts: the nearest predecessor sharing its TRAIN that is pinned here, else the
    # first version or the own-TRAIN version (Motor 1.9 for 1.10, RB 2.0 for 2.1, AI chip cooling 1.0 for 1.1)
    root = key
    while root not in AT_600:
        previous = version_registry.entry(*root).predecessor
        if (
            previous is None
            or version_registry.entry(root[0], previous).train != entry.train
        ):
            break
        root = (root[0], previous)
    if key in OVERLAY and root not in AT_600:
        # its OWN frozen TRAIN (Motor / Cooling 1.8), or a FIRST version with no predecessor (a new family registered
        # by data): not "its predecessor's document plus the wall"; the walls are checked above, and no catalog receipt
        # binds its TRAIN, so it serves no carried entry
        from carbon.backbone_catalog import served

        assert served.document(*key)["entries"] == {}
        return
    if key == ("chip-cold-plate", "1.6") or key in OVERLAY:
        # A scoring successor changes no construction setting. Restore its identity and lineage, then require the
        # existing predecessor document's pin: for an overlay version, the nearest predecessor that is pinned here
        # (so a new overlay version needs no edit to this file).
        from carbon.backbone_catalog import served

        key_600 = (key[0], version_registry.entry(*key).predecessor)
        while key_600 not in AT_600:
            key_600 = (key[0], version_registry.entry(*key_600).predecessor)
        at_600["challenge"] = {"id": key_600[0], "version": key_600[1]}
        new_catalog, old_catalog = served.document(*key), served.document(*key_600)
        assert {**new_catalog, "challenge": old_catalog["challenge"]} == old_catalog
        at_600["backbone_catalog"] = {
            **at_600["backbone_catalog"],
            "digest": served.digest(*key_600),
        }
        at_600["graph_training_adapter"] = {
            **at_600["graph_training_adapter"],
            "predecessor": version_registry.entry(*key_600).predecessor,
        }
    assert digest(canonical(at_600)) == "sha256:" + AT_600[key_600]
    if key in FREEZE_MOVED:
        old_catalog, old_at_600 = FREEZE_MOVED[key]
        assert document["backbone_catalog"]["digest"] != old_catalog
        restored = {
            **at_600,
            "backbone_catalog": {**at_600["backbone_catalog"], "digest": old_catalog},
        }
        assert digest(canonical(restored)) == "sha256:" + old_at_600


@pytest.mark.parametrize("key", sorted(BASE_KITS))
def test_an_older_version_keeps_600_seconds(key):
    policy = _limits(*key)["reconstruction_resource_policy"]
    assert [policy[name] for name in WALLS] == [600, 600]
    assert policy["total_reconstruction_wall_seconds_max"] == 1800
    assert worker.rebuild_wall_kwargs(_limits(*key)) == {}


def test_the_shared_c03_profiles_keep_their_digests():
    for provenance, pinned in C03_PROFILES.items():
        assert _worker_profile(None, provenance).digest == pinned


def test_the_rebuild_profile_differs_only_in_its_wall_and_resource_class():
    base = _worker_profile(None, LIBRARY_BUILD_PROVENANCE).body
    wall = _worker_profile(
        None, LIBRARY_BUILD_PROVENANCE, rebuild_wall_seconds=REBUILD_LIMIT_SECONDS
    ).body
    assert wall["deadline_seconds"] == REBUILD_LIMIT_SECONDS
    assert base["deadline_seconds"] == 600
    assert wall["b02c"]["resource_class_digest"] == digest(
        f"2cpu-4gib-noswap-{REBUILD_LIMIT_SECONDS}seconds".encode()
    )
    assert base["b02c"]["resource_class_digest"] == digest(
        b"2cpu-4gib-noswap-600seconds"
    )
    rest = {k: v for k, v in wall.items() if k not in ("deadline_seconds", "b02c")}
    assert rest == {
        k: v for k, v in base.items() if k not in ("deadline_seconds", "b02c")
    }
    for refused in (600, 647, 649, 1800, 3600):
        with pytest.raises(ValueError, match="unsupported rebuild wall"):
            _worker_profile(
                None, LIBRARY_BUILD_PROVENANCE, rebuild_wall_seconds=refused
            )
    with pytest.raises(ValueError, match="unsupported rebuild wall"):
        _worker_profile(None, G5_PROVENANCE, rebuild_wall_seconds=1800)


@pytest.mark.parametrize("key", NEW + sorted(BASE_KITS))
def test_each_version_s_launch_takes_its_own_wall(key):
    """The worker reads the wall from the version's trusted document, which
    the resource-policy check accepts against the profile that enforces it."""
    document = _limits(*key)
    assert worker.verify_direct_resource_policy(_binding(*key), document) == (
        physical_material.construction_kit(*key)["construction_limits_digest"]
    )
    expected = (
        {"rebuild_wall_seconds": REBUILD_LIMIT_SECONDS}
        if key in NEW_KITS or key in OVERLAY
        else {}
    )
    assert worker.rebuild_wall_kwargs(document) == expected
    assert worker.rebuild_wall_kwargs(None) == {}


def _launch(seconds, provenance=LIBRARY_BUILD_PROVENANCE, **kwargs):
    """The carrier's wall check, stopped at the next check (no stage given)."""
    return _run_locked(
        None,
        owner="o",
        identity="i",
        source="",
        files=None,
        image=None,
        seconds=seconds,
        provenance=provenance,
        extra_resources={},
        **kwargs,
    )


def test_the_sandbox_enforces_648_for_a_new_version_and_600_otherwise():
    wall = {"rebuild_wall_seconds": REBUILD_LIMIT_SECONDS}
    # Within its wall a new version's launch passes the wall check (and stops
    # at the next one); beyond it, refused.
    for seconds in (40, 600, 601, REBUILD_LIMIT_SECONDS):
        with pytest.raises(ValueError, match="closed stage required"):
            _launch(seconds, **wall)
    with pytest.raises(ValueError, match="bounded worker wall allowance"):
        _launch(REBUILD_LIMIT_SECONDS + 1, **wall)
    # An older version's launch is refused beyond 600 s.
    with pytest.raises(ValueError, match="closed stage required"):
        _launch(600)
    for seconds in (601, 1800):
        with pytest.raises(ValueError, match="bounded worker wall allowance"):
            _launch(seconds)


@pytest.mark.parametrize(
    "provenance", ["MINER_SELF_REPORTED", G5_PROVENANCE, LIBRARY_PREP_PROVENANCE]
)
def test_the_longer_wall_is_never_another_lane_s(provenance):
    with pytest.raises(ValueError, match="unsupported rebuild wall"):
        _launch(600, provenance, rebuild_wall_seconds=REBUILD_LIMIT_SECONDS)
    with pytest.raises(ValueError, match="unsupported rebuild wall"):
        _launch(600, rebuild_wall_seconds=1200)


def test_the_owner_wall_is_648_per_part_and_947_for_the_whole_task():
    """OWNER-REBUILD-WALL-11MIN-01: 2 x the slowest served entry (323.8 s) per part; the
    task wall adds twice the measured 149.5 s non-build part. A version without a rebuild
    wall keeps the legacy 1800 s task wall, so its published kit bytes do not move."""
    from carbon.challenge_kit.version_registry import (
        REBUILD_TASK_WALL_SECONDS,
        task_wall_seconds,
    )
    from carbon.development_session.local_diagnostic_plan import (
        MAX_PROCESS_WALL_SECONDS,
        MAX_TASK_WALL_SECONDS,
    )

    assert (REBUILD_LIMIT_SECONDS, REBUILD_TASK_WALL_SECONDS) == (648, 947)
    assert REBUILD_LIMIT_SECONDS == -(-2 * 323.8 // 1)
    assert REBUILD_TASK_WALL_SECONDS == REBUILD_LIMIT_SECONDS + 2 * 149.5
    assert MAX_PROCESS_WALL_SECONDS <= REBUILD_TASK_WALL_SECONDS
    assert task_wall_seconds(REBUILD_LIMIT_SECONDS) == 947
    assert task_wall_seconds(None) == MAX_TASK_WALL_SECONDS == 1800


def test_the_mining_guide_states_the_same_two_numbers():
    from pathlib import Path

    from carbon.challenge_kit.version_registry import REBUILD_TASK_WALL_SECONDS

    text = (Path(__file__).resolve().parents[2] / "docs" / "MINING.md").read_text()
    line = next(row for row in text.splitlines() if "**Build time limit.**" in row)
    assert f"{REBUILD_LIMIT_SECONDS} seconds" in line
    assert f"{REBUILD_TASK_WALL_SECONDS} seconds" in line
    assert "30 minutes" not in line
