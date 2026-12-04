"""Review checks the miner's own intake against the version picked beside it, not against the Challenge id alone.

A Challenge id has one default campaign; a receiver serves exactly one Challenge version. Sent by id only, an intake of
any other version was refused `intake_serves_another_chain_or_challenge` (miner-ux, 27 Nov 2026: the setup page's
picker showed "id@version" and sent the id). The page's side is in control_center_page_check.cjs.
"""

import json
from types import SimpleNamespace

import pytest
from test_miner_launchpad_environment_setup import Checks, Onboarding, completed

from carbon.challenge_registry.campaigns import campaign_for_id
from scripts.dev.miner_launchpad import environment_setup as environment
from scripts.dev.miner_launchpad import runner

HOTKEY = "5" + "A" * 47
URL = "http://127.0.0.1:9080"
OTHER_URL = "http://127.0.0.1:9081"
#: Its id's default version takes an intake, so a Review by id reaches the version comparison.
RIBBED_BRACKET = "f08-ribbed-bracket"
#: Its id's default version takes no intake, though later versions do.
MOTOR = "electric-motor-magnetics"


def a_version_that_is_not_the_ids_default(challenge_id):
    """An intake version, read from the registry, that its Challenge id alone does not resolve to."""
    default = campaign_for_id(challenge_id).key.version
    for item in environment.intake_challenges():
        if item["id"] == challenge_id and item["version"] != default:
            return challenge_id, item["version"]
    raise AssertionError(f"{challenge_id} has no intake version besides its default")


class Serving(Checks):
    """The receiver serves `served`; the comparison with the campaign is the real one."""

    served = None

    def intake(self, url, campaign=None):
        challenge_id, version = self.served
        facts = {
            "receiver": HOTKEY,
            "snapshot": {"id": "s"},
            "challenge": {"id": challenge_id, "version": version},
        }
        return environment.LiveChecks.intake(
            None, url, SimpleNamespace(intake_check=lambda _: facts, key=campaign.key)
        )


@pytest.fixture
def served():
    assert campaign_for_id(RIBBED_BRACKET).intake_check is not None
    return a_version_that_is_not_the_ids_default(RIBBED_BRACKET)


@pytest.fixture
def setup(tmp_path, served):
    state = tmp_path / "state"
    state.mkdir(mode=0o700)
    checks = Serving()
    checks.served = served
    made = environment.EnvironmentSetup(state, onboarding=Onboarding(), checks=checks)
    completed(tmp_path, made)
    return made


def request(challenge_id, url=URL, **extra):
    return {
        "confirm": True,
        "intakes": {challenge_id: url},
        "receiver_hotkey": HOTKEY,
        **extra,
    }


def test_by_id_alone_another_versions_intake_is_refused(setup, served):
    with pytest.raises(environment.SetupRefused) as refused:
        setup.review(request(served[0]))
    assert refused.value.code == "intake_serves_another_chain_or_challenge"


def test_a_version_whose_id_default_takes_no_intake_is_accepted_when_named(setup):
    assert campaign_for_id(MOTOR).intake_check is None
    challenge_id, version = a_version_that_is_not_the_ids_default(MOTOR)
    setup.checks.served = (challenge_id, version)
    with pytest.raises(environment.SetupRefused) as refused:
        setup.review(request(challenge_id))
    assert refused.value.code == "challenge_has_no_intake"
    setup.review(request(challenge_id, intake_versions={challenge_id: version}))
    assert setup._record()["intake_versions"][challenge_id]["version"] == version


def test_with_its_version_the_intake_is_accepted_and_the_profile_is_unchanged_in_shape(
    setup, served
):
    challenge_id, version = served
    setup.review(request(challenge_id, intake_versions={challenge_id: version}))
    profile = runner.validated_profile(json.loads(setup.profile_path.read_bytes()))
    assert profile["intakes"][challenge_id] == URL
    # The version is setup's own note: the runner profile gains no new field.
    assert "intake_versions" not in json.loads(setup.profile_path.read_bytes())
    assert setup._record()["intake_versions"] == {
        challenge_id: {"url": URL, "version": version}
    }


def test_the_version_is_kept_for_the_same_address_only(setup, served):
    challenge_id, version = served
    setup.review(request(challenge_id, intake_versions={challenge_id: version}))
    # An update's Review sends addresses alone.
    setup.review(request(challenge_id))
    assert setup._record()["intake_versions"][challenge_id]["version"] == version
    with pytest.raises(environment.SetupRefused) as refused:
        setup.review(request(challenge_id, url=OTHER_URL))
    assert refused.value.code == "intake_serves_another_chain_or_challenge"
    # A Review that names no intake forgets the version with it.
    setup.review({"confirm": True})
    assert "intake_versions" not in setup._record()


def test_the_picked_version_must_be_the_one_the_receiver_serves(setup, served):
    challenge_id, version = served
    default = campaign_for_id(challenge_id).key.version
    assert default != version
    with pytest.raises(environment.SetupRefused) as refused:
        setup.review(request(challenge_id, intake_versions={challenge_id: default}))
    assert refused.value.code == "intake_serves_another_chain_or_challenge"
    assert version in refused.value.next_step


@pytest.mark.parametrize(
    "versions",
    [["1.0"], {"not-named-in-intakes": "1.0"}, {"": ""}],
)
def test_a_malformed_intake_versions_is_refused(setup, served, versions):
    with pytest.raises(environment.SetupRefused) as refused:
        setup.review(request(served[0], intake_versions=versions))
    assert refused.value.code == "intakes_map_challenge_ids_to_urls"
    assert refused.value.next_step == environment.INTAKE_VERSION_STEP


DEAD_URL = "http://127.0.0.1:9082"


class OneDoorDown(Serving):
    """The receiver at `DEAD_URL` no longer answers; every other address is served as in `Serving`."""

    def intake(self, url, campaign=None):
        if url == DEAD_URL:
            raise environment.SetupRefused(
                "intakes",
                "intake_unreachable",
                next_step=environment.LOOPBACK_UNREACHABLE_STEP,
            )
        return super().intake(url, campaign)


def test_a_saved_address_that_no_longer_answers_is_named(setup, served):
    """Review checks every saved address again (review-c 14366): the refusal says which one, by its Challenge and
    the address the miner gave, and how to stop using it."""
    challenge_id, version = served
    # saved while it answered
    setup.review(
        request(challenge_id, url=DEAD_URL, intake_versions={challenge_id: version})
    )
    checks = OneDoorDown()
    checks.served = served
    setup.checks = checks
    with pytest.raises(environment.SetupRefused) as refused:
        setup.review(request(challenge_id, url=DEAD_URL))
    assert refused.value.code == "intake_unreachable"
    step = refused.value.next_step
    assert step.startswith(
        f"Your grading address for {challenge_id} ({DEAD_URL}) failed this check."
    )
    assert environment.LOOPBACK_UNREACHABLE_STEP in step
    assert step.endswith(environment.REMOVE_DOOR_STEP)


def test_a_newly_typed_address_keeps_its_refusal_as_it_was(setup, served):
    """An address never saved has nothing to remove: its refusal is not reworded (release on 585f77f5)."""
    challenge_id, version = served
    checks = OneDoorDown()
    checks.served = served
    setup.checks = checks
    with pytest.raises(environment.SetupRefused) as refused:
        setup.review(
            request(challenge_id, url=DEAD_URL, intake_versions={challenge_id: version})
        )
    assert refused.value.code == "intake_unreachable"
    assert refused.value.next_step == environment.LOOPBACK_UNREACHABLE_STEP


def test_a_named_address_shows_no_user_password_query_or_fragment():
    shown = environment._door_address(
        "https://user:secret@host.example:8443/in?token=x#y"
    )
    assert shown == "https://host.example:8443/in"


def test_a_review_that_names_no_address_writes_none_of_the_miner_s_own(setup, served):
    """Removing a saved address on the page is a Review that sends the others only; none at all removes them all."""
    challenge_id, version = served
    setup.review(request(challenge_id, intake_versions={challenge_id: version}))
    assert challenge_id in json.loads(setup.profile_path.read_bytes())["intakes"]
    setup.review({"confirm": True})
    assert challenge_id not in json.loads(setup.profile_path.read_bytes()).get(
        "intakes", {}
    )


def test_a_version_that_is_not_registered_is_refused(setup, served):
    with pytest.raises(environment.SetupRefused) as refused:
        setup.review(request(served[0], intake_versions={served[0]: "999.0"}))
    assert refused.value.code == "challenge_not_implemented"
