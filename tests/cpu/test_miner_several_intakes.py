"""One miner runner profile with several own intakes, one per Challenge (miner-x 14299; M12 three testnet doors).

Review keeps a miner's own intakes as a map keyed by Challenge id and pins each one's receiver from `receivers`
(Challenge id -> validator hotkey). These tests hold that a Review with two or three own intakes writes all of them,
each with its own receiver, whether the doors share one validator hotkey (one host, M12) or not, and that the
one-intake rules still refuse. The Challenges are the registry's intake Challenges, by position; no family is named.
No chain, provider, image or intake is contacted: the checks are fixtures and the checkout's revision is patched.
"""

from __future__ import annotations

import json

import pytest
from test_miner_launchpad_environment_setup import (
    HOTKEY,
    REVISION,
    RUNTIME,
    Checks,
    Onboarding,
    completed,
)

from scripts.dev.miner_launchpad import environment_setup as environment
from scripts.dev.miner_launchpad import runner
from scripts.dev.miner_launchpad.environment_setup import (
    EnvironmentSetup,
    SetupRefused,
    intake_challenges,
)

OTHER = "5FHneW46xGXgs5mUiveU4sbTyGBzmstUspZC92UhjJM694ty"
THIRD = "5GrwvaEF5zXb26Fz9rcQpDWS57CtERHpNehXCPcNoHGKutQY"


class Doors(Checks):
    """Fixture checks: this checkout's compute, and each intake address answering with its own receiver."""

    def __init__(self, receivers):
        super().__init__()
        self.receivers = dict(receivers)

    def compute(self, image, analysis):
        self.calls.append(("compute", image, analysis))
        implementation = {**RUNTIME["implementation"], "revision": REVISION}
        return {**RUNTIME, "implementation": implementation}

    def intake(self, url, campaign=None):
        self.calls.append(("intake", url))
        return {"receiver": self.receivers[url], "snapshot": "fixture"}


@pytest.fixture
def state(tmp_path):
    root = tmp_path / "state"
    root.mkdir(mode=0o700)
    return root


@pytest.fixture
def head(monkeypatch):
    """The checkout's revision, as setup reads it."""
    monkeypatch.setattr(environment, "checkout_revision", lambda repo=None: REVISION)


def _doors(count, hotkeys):
    """Up to ``count`` intake Challenges with different ids: {id: url}, {id: receiver hotkey} and {id: version}.

    Each door is named with its listed version (`intake_versions`), as a miner names the version beside the address:
    for some Challenges the id alone resolves to a campaign with no intake check (release g10608), so a Review of
    several doors sends every version."""
    versions = {}
    for challenge in intake_challenges():
        versions.setdefault(challenge["id"], challenge["version"])
    if len(versions) < 2:
        pytest.skip("the registry has fewer than two intake Challenges")
    ids = list(versions)[:count]
    urls = {cid: f"https://door-{index}.example.org" for index, cid in enumerate(ids)}
    return urls, dict(zip(ids, hotkeys)), {cid: versions[cid] for cid in ids}


def _setup(tmp_path, state, urls, receivers):
    checks = Doors({urls[cid]: receivers[cid] for cid in urls})
    setup = EnvironmentSetup(state, onboarding=Onboarding(), checks=checks)
    completed(tmp_path, setup)
    return setup, checks


@pytest.mark.parametrize("hotkeys", [(HOTKEY, OTHER, THIRD), (HOTKEY,) * 3])
def test_one_profile_holds_an_own_intake_per_challenge(tmp_path, state, head, hotkeys):
    urls, receivers, versions = _doors(3, hotkeys)
    setup, checks = _setup(tmp_path, state, urls, receivers)
    setup.review(
        {
            "confirm": True,
            "intakes": urls,
            "receivers": receivers,
            "intake_versions": versions,
        }
    )
    written = runner.validated_profile(json.loads(setup.profile_path.read_bytes()))
    assert written["receivers"] == receivers
    own = setup._record()["profile"]["intakes"]
    for cid, url in urls.items():
        assert own[cid] == {"url": url, "source": "yours", "receiver": receivers[cid]}
    read = {call[1] for call in checks.calls if call[0] == "intake"}
    assert read == set(urls.values())


def test_several_own_intakes_keep_the_one_intake_refusals(tmp_path, state, head):
    urls, receivers, versions = _doors(3, (HOTKEY, OTHER, THIRD))
    setup, _ = _setup(tmp_path, state, urls, receivers)
    first = next(iter(urls))
    missing = {cid: key for cid, key in receivers.items() if cid != first}
    for request, code in (
        # receiver_hotkey names exactly one intake: never several
        (
            {"intakes": urls, "receiver_hotkey": HOTKEY},
            "receiver_hotkey_names_one_intake",
        ),
        # every own intake needs its receiver
        ({"intakes": urls, "receivers": missing}, "receiver_hotkey_required"),
    ):
        with pytest.raises(SetupRefused) as refused:
            setup.review({"confirm": True, "intake_versions": versions, **request})
        assert (refused.value.field, refused.value.code) == ("receiver_hotkey", code)
    assert not setup.profile_path.exists()


def test_a_second_intake_reporting_another_receiver_is_refused(tmp_path, state, head):
    urls, receivers, versions = _doors(2, (HOTKEY, OTHER))
    setup, _ = _setup(tmp_path, state, urls, receivers)
    second = list(urls)[1]
    # the request names another hotkey than the door reports
    wrong = {**receivers, second: THIRD}
    request = {"intakes": urls, "receivers": wrong, "intake_versions": versions}
    with pytest.raises(SetupRefused) as refused:
        setup.review({"confirm": True, **request})
    assert (refused.value.field, refused.value.code) == (
        "receiver_hotkey",
        "intake_receiver_mismatch",
    )
    assert not setup.profile_path.exists()
