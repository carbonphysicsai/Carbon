"""One long-lived supervisor owns a runner's campaign threads (LP-PROD-C).

A campaign's work - the launch that prepares it, Carbon's agent loop, a
miner's practice, freeze or submit - runs on a thread for minutes or hours.
Before this module that thread lived in whichever process received the
request, including a short-lived MCP stdio process: when the miner's client
exited, the thread died with it, a launch was left QUEUED with no frozen
manifest, and closing a client sent every live campaign an irreversible stop.

Now one process per runner database and principal supervises:

- **The Control Center**, while it runs, is the supervisor (`SUPERVISOR`).
  It starts its own requests on its own threads and drains everything other
  clients queue.
- **Otherwise a detached supervisor** (`DETACHED`) does: a client that queues
  work and finds no supervisor alive starts
  ``python -m scripts.dev.miner_launchpad.supervisor --configuration PROFILE``
  in a new session, so it outlives the client. It exits once nothing is
  queued and none of its threads is alive.
- **Clients** (`CLIENT`: every MCP door) never own a campaign thread. They
  run the operations table's gates, record what was admitted in the queue
  below, wake or start the supervisor, and observe.

Exactly one supervisor holds the lock for a runner database and principal at
a time: an OS lock (`controller.owner_lock`) in a directory beside the
database, released by the OS when its process exits. Only the holder starts
queued work, and only the holder recovers campaigns a dead process left
behind, because only then is every earlier holder known to be gone.

**A Control Center that starts while a detached supervisor holds the lock
takes over** (the handover): it holds a second OS lock, its presence, for as
long as it runs. A detached supervisor that sees it starts nothing more,
pauses Carbon's agent in each campaign it runs (`paused_for_handover`), lets
the miner's operations finish, then releases the lock and exits; the Control
Center takes the lock and resumes what was paused for it. Until then the
Control Center queues its own work like a client, and if it closes first,
what it admitted is withdrawn or paused, as closing it would pause what it
supervised.

The queue (`launchpad_dispatch`, in the runner's own database) holds what a
client admitted, not authority: the supervisor re-reads the runner profile,
refuses an item admitted under a different profile, and re-reads the chain for
a launch it rebuilds (`RunnerAdapter._recorded_launch`). A claimed item is
never started twice. One whose supervisor died is marked interrupted and never
replayed: the campaign's ledger, not the queue, says what may have been
dispatched. (A launch that died before it was prepared, with nothing
outstanding, is carried out again once, as a new item: nothing could have been
dispatched for it. See `RunnerAdapter._redispatch_stranded`.)

`INLINE` is the historical single-process behaviour, kept for fixtures and
tests that drive a host directly: it starts its own threads and recovers at
construction, but never re-dispatches.

Refusals that happen on a supervisor thread, where no caller can see them,
are kept as the campaign's `last_refusal`: a closed code, the next action
from `NEXT_ACTIONS`, and when (`refusal`). No exception text, provider
response or path is ever kept. A refusal returned to its caller stays the
caller's `{error}`; the same table, served as the refusal catalog
(`catalog`, `GET /api/v1/refusals`), says what to do next for any code.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import signal
import sys
import threading
import time
from pathlib import Path

from carbon.development_session import supported_setup

INLINE, SUPERVISOR, DETACHED, CLIENT = "inline", "supervisor", "detached", "client"
ROLES = (INLINE, SUPERVISOR, DETACHED, CLIENT)
#: How often a supervisor looks for queued work when nothing wakes it.
POLL_SECONDS = 0.5
#: How long a detached supervisor stays with nothing queued and no live
#: thread before it exits.
IDLE_EXIT_SECONDS = 10.0
#: How long a starting (or re-arming) supervisor keeps trying for the lock.
#: A client's liveness probe holds it for microseconds; a supervisor holds it
#: for its whole life, so a few seconds tells the two apart.
ACQUIRE_SECONDS = 3.0
#: How long closing a supervisor waits for its paused threads to settle.
CLOSE_JOIN_SECONDS = 5.0

#: Queue item states. A QUEUED item is admitted and not started; RUNNING was
#: claimed by one supervisor; DONE never runs again.
QUEUED, RUNNING, DONE = "QUEUED", "RUNNING", "DONE"
#: The `last_refusal` a detached supervisor records on a campaign whose agent
#: it paused so a starting Control Center could take it over. Only a Control
#: Center resumes it; any other supervisor keeps the pause (D4).
HANDED_OVER = "paused_for_handover"
#: What a queue item carries out: the campaign's run (a launch or resume), or
#: one of a miner's operations. A commit runs here because the miner's signer
#: waits on its own terminal for the miner to confirm (LAUNCHPAD-ACCEPT-02).
OPERATIONS = ("run", "practice", "freeze_candidate", "submit", "commit")
#: LAUNCHPAD-PRACTICE-RETRY-01: how many times one interrupted practice is
#: sent again on its own, when the miner turned that on in their runner
#: profile (`runner.PRACTICE_AUTO_RETRY`). A fixed engineering cap, counted
#: from the queue (`practice_retries`), so a practice that keeps being
#: interrupted never loops: after the cap it waits for its miner's one-step
#: retry (resume with retry_interrupted).
PRACTICE_RETRY_CAP = 2

#: Ledger control states in which some process was working when it last
#: wrote. Seen by a supervisor holding the campaign's free ownership lock,
#: they are stale: that process is gone.
IN_FLIGHT = frozenset(
    {
        "QUEUED",
        "RECONCILING",
        "RUNNING",
        "PAUSE_REQUESTED",
        "RESUME_REQUESTED",
        "STOPPING",
    }
)
TERMINAL = frozenset({"COMPLETED", "STOPPED"})

_CODE = re.compile(r"[a-z][a-z0-9_]{0,63}|[A-Z][A-Z0-9_]{0,63}")

#: The next step for each refusal or interruption code a supervisor records,
#: and for every closed code either door answers. Closed: a code not listed
#: gets `FALLBACK_ACTION`, and the code itself is still shown, so a new code
#: from another slice reaches the miner before this table names it.
#:
#: The one source of next steps (W1): the browser's door (`controller.
#: error_body`), the MCP door (`operations.refusal`, which adds only the field
#: to correct), a campaign's `last_refusal` and the refusal catalog all read
#: this table, so one code has one next step whichever way the miner meets it.
#: Each step is fixed text; it names an MCP tool in parentheses where one
#: helps, as the Control Center's own steps do.
NEXT_ACTIONS = {
    # A Graphite tool result withheld by the protected-material guard: the
    # request itself was fine; the record names the classes that matched.
    "protected_material_in_result": (
        "Carbon withheld this tool result because it named material an agent "
        "is never shown; the request itself was not wrong. Use another source "
        "for what you needed; if the result was Carbon's own public document, "
        "report the campaign and the marker classes its refusal record names."
    ),
    # A catalog backbone with no official GPU receipt on the validator yet: Carbon's GAP
    # (`challenge_validator.dispatch`; `backbone_catalog.served.expand_official` refuses it
    # before anything is reserved), never the miner's setup.
    "catalog_gpu_receipt_pending": (
        "This backbone is not yet GPU-checked on the validator, so it cannot "
        "be graded officially yet. This is on Carbon's side and does not count "
        "against you; nothing was charged. Under Backbone, pick one marked "
        "neither 'practice only' nor 'not yet GPU-checked on the validator', or "
        "submit a model built from your own graph. Practice on this backbone "
        "still works, and your campaign and frozen candidate are kept."
    ),
    "submission_policy_invalid": "Restore the campaign’s original frozen launch records; this policy cannot change on resume.",
    "submission_retained_by_policy": "This launch retains candidates without commitment or validator submission. Launch a separate campaign to submit.",
    "construction_checks_unavailable": (
        "A required construction check has no current acceptance evidence. "
        "This attempt stopped before execution or signing. Use the registered "
        "base settings or wait for the named check; changing a level label "
        "does not resolve it."
    ),
    # One line for the whole GAP class (Validator, 2026-10-20): the public
    # receipt carries only this code, never the private reason or op.
    "carbon_capability_gap": (
        "Carbon capability gap: this doesn't count against you; the op is on "
        "Carbon's add list; see the kit's supported-ops notes for an "
        "alternative (the carbon.level4.tooling.lower_torch module docs)."
    ),
    "construction_staging_connection_reset": (
        "The validator kept dropping the connection while your source "
        "uploaded, until the transfer time ran out. The validator keeps what "
        "it already received, so submit the same recipe again and the upload "
        "continues from there. If it keeps happening, check for a proxy or an "
        "unstable network between you and the validator."
    ),
    "construction_selector_retired": (
        "Remove construction_level, construction_variant_digest, and arm from "
        "the launch request (carbon_launch). For a new direct campaign, supply "
        "the construction recipe when practicing (carbon_practice). A campaign "
        "created with the retired selectors cannot be replayed as a direct "
        "campaign; launch a new one."
    ),
    "invalid_tools_session_token": (
        "Use the current agent tools session's own 32-character lowercase "
        "hexadecimal exclusive_token. If that token is unavailable, return "
        "to the normal agent tools session setup; do not use another "
        "session's token."
    ),
    # The campaign's own lock and state.
    "campaign_busy": (
        "Another session holds this campaign: an attached agent, the "
        "Control Center's tools, or an operation still running. Right after a "
        "launch the campaign is busy until its launch run finishes (state QUEUED, "
        "then READY): wait for it (carbon_wait with the campaign, or watch the "
        "page) and try again. Otherwise detach it (carbon_detach_campaign) or "
        "close the tools, then try again."
    ),
    "campaign_stopped": "This campaign is stopped. Launch a new one to continue.",
    "campaign_paused": "This campaign is paused. Resume it, then try again.",
    "campaign_complete": "This campaign is complete. Launch a new one to continue.",
    "reconciliation_required": (
        "Work may have been dispatched and its outcome is unknown. Reconcile "
        "the campaign (halt with action=reconcile) before anything else runs."
    ),
    "unresolved_operation": (
        "An earlier operation's outcome is unknown. Reconcile the campaign "
        "(halt with action=reconcile); nothing is resent blindly."
    ),
    # Why Reconcile would not settle a model call whose outcome is unknown
    # (LP-PROD-A's `research_agent.SETTLEMENT_REFUSALS`, reached through the
    # reconcile action since W2): A's own steps, as sentences, so the catalog
    # and a `last_refusal` name them. The reconcile's answer at either door
    # carries A's step itself (`runner.stepped`). The call stays unresolved.
    "operation_unavailable": "This owner has no such operation.",
    "not_a_provider_call": (
        "This operation is not a model call; reconcile it through its own path."
    ),
    "not_uncertain": "This call's outcome is known; there is nothing to settle.",
    "provider_charge_invalid": (
        "The retained provider charge is malformed; check the provider's own "
        "usage record before this campaign makes another call."
    ),
    "settlement_journal_invalid": (
        "The immutable settlement journal is corrupt or conflicts with this "
        "call; keep the campaign stopped and review its retained records."
    ),
    "request_changed": (
        "The retained request differs from the one reserved; keep the campaign "
        "as it is and report it."
    ),
    "charge_exceeds_reservation": (
        "The provider reported a charge above the call's reservation, which the "
        "ledger cannot book; reconcile it against the provider's own usage "
        "record before this campaign makes another call."
    ),
    "usage_exceeds_reservation": (
        "The provider reported token usage beyond what the call reserved, and "
        "nothing Carbon recorded shows its charge fits the reservation, which "
        "is all the ledger can book; reconcile it against the provider's own "
        "usage record before this campaign makes another call."
    ),
    "call_in_flight": (
        "A model call of this campaign is still being admitted or in flight "
        "(it holds the campaign's provider-call lease), or this host cannot "
        "show that none is; settle once it has ended or its process has exited."
    ),
    "control_fenced": (
        "This is not the campaign's reconcile action: settle only from the "
        "reconcile action, under the campaign's owner lock and its current "
        "control generation."
    ),
    # Interruptions this module records.
    "operation_interrupted": (
        "The operation stopped before it finished, most likely because the "
        "process running it exited. Observe the campaign, then try again; "
        "reconcile first if it asks for reconciliation."
    ),
    # The one-step retry of an interrupted practice (LAUNCHPAD-PRACTICE-RETRY-01).
    "no_interrupted_practice": (
        "This campaign has no interrupted practice to send again: its last "
        "refusal is not a practice's operation_interrupted, or that practice's "
        "request was not recorded. Observe the campaign, then practise "
        "(carbon_practice) with the recipe you want."
    ),
    "retry_interrupted_boolean_required": "Send retry_interrupted as true or false.",
    # M1 E2E H19: an agent sent a Strategy 1.0 and read only "Read the code".
    "construction_recipe_malformed": (
        "That is not a construction recipe. A recipe is a JSON object with "
        'exactly these keys: schema ("carbon.construction-recipe.v1"), '
        "challenge, source, procedure and output; a Strategy 1.0 "
        "({schema_version, backbone, parameters}) is not one. Easiest: call "
        "toolbox {challenge, challenge_version}; its catalog list holds a "
        "ready recipe for every backbone. Copy one and change only "
        "procedure.configuration."
    ),
    "construction_recipe_source_invalid": (
        "The recipe's source is not one this version takes. Copy a catalog "
        "recipe from toolbox {challenge, challenge_version} (source "
        "{kind: catalog, catalog_id, catalog_digest}) and keep its source as "
        "it is."
    ),
    "construction_recipe_procedure_invalid": (
        "The recipe's procedure is not valid: keep entrypoint, train_use and "
        "initial_state as the toolbox's catalog recipe has them, and change "
        "only configuration, with the settings the entry lists."
    ),
    "construction_recipe_binding_mismatch": (
        "The recipe names another Challenge, version or kit: copy challenge "
        "and output from the toolbox's catalog recipe for this campaign's "
        "exact version."
    ),
    # Owner TRUST-REQUIRED-3EXAMS (door-code a760010c): a version whose Spec offers trust refuses a recipe that does not
    # declare it, at intake, build and regrade. No charge sentence: the code path does not decide one here.
    "construction_recipe_trust_required": (
        "This version requires one confidence value for each scored output, and this recipe does "
        "not declare them (its output binds the version's base interface, not its trust interface), "
        "so it was refused before anything was built or graded. Make your model give the confidence "
        "outputs and bind the recipe's output to the trust interface the version describes, then "
        "submit again. Your frozen candidate is kept."
    ),
    # A submit, or a result read, that met the miner's own withdrawal of its queued submission (owner GO 15 Nov 2026):
    # never the round's verdict; the same words as the kit's (`direct_submission.WITHDRAW_WORDS`).
    "withdrawn_by_miner": (
        "You withdrew this submission while it was still queued: it was not built or graded and used no try. Your "
        "frozen candidate is kept: submit again when ready. Each withdrawal of the same model counts toward the "
        "validator's limit of retries for that model on this exam."
    ),
    "no_submitted_result": (
        "No submit of this campaign reached a validator yet, so there is no "
        "grade to read. If a submit was refused, its reason is the campaign's "
        "last refusal (observe, or the Submission tab): fix that and submit."
    ),
    "campaign_interrupted": (
        "The campaign stopped before it finished. Resume it; reconcile first "
        "if it asks for reconciliation."
    ),
    # M1 E2E U24: the model provider, not the campaign, failed the call.
    "model_provider_unknown": (
        "Your model provider did not answer the agent's call in time, or its "
        "answer could not be read. Reconcile, then Resume; if it repeats, "
        "lower the max output per reply or choose a faster model."
    ),
    "model_provider_transient_server": (
        "Your model provider failed the agent's call with a server error. "
        "Reconcile, then Resume; if it repeats, try again later or choose "
        "another model."
    ),
    "model_provider_server_unavailable": (
        "Your model provider was unavailable. Resume later; nothing was "
        "charged for that call."
    ),
    "model_provider_unreachable": (
        "Your model provider could not be reached from this machine (no "
        "connection or no such host). Check the network, then Resume."
    ),
    "model_provider_rate_limited": (
        "Your model provider rate-limited the agent. Wait, then Resume."
    ),
    "model_provider_quota_exhausted": (
        "Your model provider says your account's quota or credit is used up. "
        "Add credit with the provider, then Resume."
    ),
    "model_provider_auth_credential": (
        "Your model provider refused the key. Set a working key under Set "
        "up, Inference, then Resume."
    ),
    "model_provider_context_limit": (
        "Your model provider refused the agent's request as longer than the "
        "model accepts. Choose a model with a longer context, or launch a new "
        "campaign."
    ),
    "model_provider_invalid_request": (
        "Your model provider rejected the agent's request as invalid. Choose "
        "another model, or launch a new campaign."
    ),
    "paused_when_supervisor_closed": (
        "The Control Center (or the supervisor running this campaign) closed, "
        "so the campaign was paused, not stopped. Resume it to continue."
    ),
    "paused_for_handover": (
        "Paused for a moment so the Control Center could take this campaign "
        "over from the background supervisor running it; the Control Center "
        "resumes it on its own once it has it. If it stays paused, resume it."
    ),
    "withdrawn_when_supervisor_closed": (
        "The Control Center closed before this request started, so it was "
        "withdrawn and nothing ran. Send it again."
    ),
    # Launch and profile.
    "launch_choices_unrecorded": (
        "This launch was recorded before its choices were kept, so it cannot "
        "be restarted exactly. Stop it and launch again."
    ),
    "launch_record_differs": (
        "This launch's record no longer matches what was admitted. Stop it "
        "and launch again."
    ),
    "profile_differs_from_request": (
        "The runner profile changed after this request was admitted, or the "
        "Control Center and your agent use different profiles. Use one "
        "profile, then send the request again."
    ),
    "dispatch_configuration_changed": (
        "The runner profile changed after this request was admitted. Review "
        "it, then resume or send the request again."
    ),
    "profile_changed_since_launch": (
        "Something this campaign was frozen with has changed in your runner "
        "profile since launch (the accepted revision, its images, the hotkey "
        "or the research guidance), so it cannot continue under this profile. "
        "Launch a new campaign; this one stays readable and can be stopped."
    ),
    "carbon_updated_rerun_installer": (
        "Carbon in this checkout is not the revision your runner profile "
        "accepted: it was updated, or its worker image was rebuilt. Re-run the "
        "installer so your profile accepts this checkout and its images, then "
        "launch. Campaigns frozen under the earlier revision stay readable."
    ),
    "campaign_frozen_on_old_revision": (
        "This campaign was frozen under an earlier Carbon revision than the "
        "one your runner profile accepts now, so it cannot practise, freeze "
        "or submit on this checkout. Launch a new campaign, practise and "
        "freeze the same recipe in it, then submit. Your hotkey's on-chain "
        "commitment for that recipe still applies: it binds the Challenge, "
        "its contract and the strategy, not the campaign, so there is "
        "nothing to recommit. This campaign stays readable."
    ),
    "campaign_readback_unavailable": (
        "This campaign's records could not be read back consistently. Nothing "
        "was changed. Export its record if you need it, and launch a new "
        "campaign to continue."
    ),
    "campaign_read_failed": (
        "This campaign could not be read just now. Nothing was changed. Reload "
        "the page; if it persists, restart the Control Center."
    ),
    "operation_not_completed": (
        "The request did not complete. Observe the campaign: its state and "
        "last refusal say what happened. Then try again."
    ),
    "readback_unavailable": (
        "This could not be read back. Nothing was changed. Reload the page; if "
        "it persists, restart the Control Center."
    ),
    "research_profile_unavailable": (
        "Your runner profile is missing, disabled or cannot be read. Check it "
        "under Set up your environment (carbon_setup_status), or check the "
        "profile this server was started with, then try again."
    ),
    "research_dispatch_disabled": (
        "Research dispatch is disabled in this runner profile. Enable it, then resume."
    ),
    "research_runtime_interface_unavailable": (
        "This runner profile names a runtime the runner cannot assemble. "
        "Set up your environment again, then resume."
    ),
    "challenge_retired": (
        "This Challenge is retired. Launch a campaign on another "
        "(carbon_challenges_v1__list lists them)."
    ),
    # Registration and the miner's signer (operations._registered, SignerCode).
    # Also a practice-only profile's answer to freeze, submit and commit
    # (practice_only.REGISTERED_ONLY): the same steps upgrade it.
    "registration_required": (
        "This needs a hotkey registered on the subnet and your signer. "
        "Register it in your own wallet tooling (carbon_onboarding_prepare "
        "gives the unsigned call), confirm it at Setup's first step "
        "(carbon_setup_begin), start your signer, then Review and launch "
        "again (carbon_setup_review) and try again or resume. Practice "
        "campaigns you ran without registering stay readable."
    ),
    # Practice-only (Setup's "Practise without registering").
    "practice_campaign_read_only": (
        "This campaign was practised without registering. It stays readable, "
        "but its practice identity is not your hotkey: launch a new campaign "
        "to practise, freeze and submit with your registration."
    ),
    "practice_identity_missing": (
        "Your practice identity file is missing. Choose Practise without "
        "registering again at Setup's first step (carbon_setup_practice), "
        "then Review; campaigns made with the old one stay readable."
    ),
    "practice_identity_not_owner_only": (
        "Your practice identity file must be readable by you alone: run "
        "chmod 600 on it (it is in your setup folder), then try again."
    ),
    "practice_identity_malformed": (
        "Your practice identity file is damaged. Choose Practise without "
        "registering again at Setup's first step (carbon_setup_practice), "
        "then Review."
    ),
    "practice_identity_mismatch": (
        "Your practice identity is not the one your setup recorded. Choose "
        "Practise without registering again at Setup's first step "
        "(carbon_setup_practice), then Review."
    ),
    "registration_unreadable": (
        "The chain could not be read. Try again shortly; nothing was started."
    ),
    "registration_wrong_network": (
        "Your profile points at another network. Set up your environment "
        "again for Carbon's subnet (carbon_setup_status), then resume."
    ),
    "signer_not_running": (
        "Start carbon-miner-signer for your hotkey, then try again. Nothing was signed. "
        "Keep the signer running until your result shows reconstructed: a submit is only "
        "queued until then, and stopping the signer first loses it."
    ),
    "construction_recipe_graph_workspace_missing": (
        "Your recipe's graph files were not found: its manifest, or a document the "
        "manifest names, is missing. For practice, put them in your local workspace "
        "first. For a submit, stage the graph at the receiver first (the Control "
        "Center's stage button, or the stage_construction_graph action), then submit "
        "again. Nothing was submitted."
    ),
    "construction_source_idempotency_conflict": (
        "The receiver already holds a different graph for your hotkey. To replace it, "
        "stage again and pass expected_manifest_digest: the manifest digest returned "
        "when you staged the earlier graph. If you have not staged since a receiver "
        "update (1-2 Nov), it may hold nothing for you now: stage again without "
        "expected_manifest_digest. Nothing was changed."
    ),
    # The receiver holds no graph under the name, so a compare-and-swap has
    # no manifest to compare against (Validator: "no manifest held", never
    # another key's manifest or digest; receiver REFERENCE_NOT_FOUND).
    "construction_source_reference_not_found": (
        "The receiver holds no earlier graph for your hotkey: stage it again "
        "without expected_manifest_digest."
    ),
    "signer_refused": "Your signer declined the request. Check it, then try again.",
    "signer_wrong_hotkey": (
        "Your signer holds a different hotkey than the registered miner. "
        "Start it with the registered hotkey, then try again."
    ),
    "signer_timeout": "Your signer did not answer in time. Check it, then try again.",
    "signer_invalid_signature": (
        "Your signer's signature did not verify, so nothing it signed was "
        "used. Restart carbon-miner-signer, then try again."
    ),
    "signer_protocol": (
        "Something other than carbon-miner-signer answers on the signer "
        "socket. Stop it and start carbon-miner-signer, then try again."
    ),
    # The model provider key, from the runner profile.
    "model_provider_credential_not_configured": (
        "No key file is configured for this campaign's model provider. Add "
        "it under Set up your environment (carbon_setup_inference), then "
        "resume."
    ),
    "model_provider_credential_unusable": (
        "The model provider key file cannot be used (owner-only regular file "
        "required). Fix it under Set up your environment, then resume."
    ),
    # A miner's own journey (research_campaign).
    "the_agent_selects_in_this_campaign": (
        "Carbon's agent selects in this campaign; freeze and submit are its. "
        "Launch with agent=none to select yourself."
    ),
    "campaign_not_prepared": (
        "The campaign is still being prepared. Observe it until it is READY, "
        "then try again."
    ),
    "practice_result_required": (
        "Practice this recipe first; only a practiced recipe can be frozen "
        "and submitted."
    ),
    # Smoke practice (LAUNCHPAD-SMOKE-PRACTICE-01).
    "practice_time_budget_reached": (
        "The full practice ran to the practice time budget and ended without "
        "a result, so this recipe is too heavy to practise in full here. Run "
        "a smoke practice of the same recipe (carbon_practice {campaign, "
        "strategy, hypothesis, mode: smoke}): it runs with its training steps "
        "truncated to fit the budget, and a PASSED smoke practice lets that "
        "exact recipe be frozen. The validator still rebuilds it in full."
    ),
    "practice_could_not_run": (
        "The practice did not finish: it stopped on an infrastructure problem (the "
        "build or a step around it; not your recipe), so no result was made and "
        "nothing counts against you. Practise again; if it repeats, the campaign's "
        "operation folder holds a failure file naming the stage, and a report of it "
        "(Report a problem in the guide) lets Carbon fix it. A host problem such as "
        "Docker or the worker images is named in its own message, not this one."
    ),
    # The practice's own graph or recipe hit a limit (memory or time) or failed on
    # its own account; the refusal carries the limit itself
    # (research_campaign.PracticeNotRun.next_step), this is the fixed fallback.
    "practice_candidate_failed": (
        "Your graph or recipe reached a limit of the practice worker (its memory or "
        "its time) or failed while it ran. This is the recipe's own limit, not an "
        "infrastructure problem: the attempt's reservation is used (the trial counts) "
        "and nothing was scored. Make it lighter and practise again."
    ),
    # The practice's host check failed on capacity; the refusal carries the numbers
    # itself (research_campaign.PracticeNotRun.next_step), this is the fixed fallback.
    "practice_host_too_small": (
        "This machine is too small for the practice worker: Docker must see at least "
        f"{supported_setup.MIN_DOCKER_MEMORY_GIB} GiB of memory and {supported_setup.MIN_CPUS} "
        f"CPUs (the supported machine has {supported_setup.RECOMMENDED_RAM_GB} GB of RAM). "
        "Nothing ran and nothing counts against you. Practise on a bigger machine. "
        "`docker info` shows what Docker sees (MemTotal, NCPU)."
    ),
    "smoke_practice_unavailable": (
        "This Challenge offers no smoke practice. Practise the recipe in full "
        "(omit mode), or lighten it so its full practice fits the budget."
    ),
    "practice_mode_invalid": ("Send mode as full (the default) or smoke, or omit it."),
    "candidate_awaits_submission": (
        "A frozen candidate is waiting. Submit it before freezing another."
    ),
    "freeze_a_candidate_first": (
        "Freeze a practiced recipe (carbon_freeze_candidate), then submit."
    ),
    "final_exams_used": (
        "Both final exams of this campaign are used. Launch a new campaign to continue."
    ),
    # The validator's answer to a DEVELOPMENT submission (carbon.battery).
    # LA-F18: in a campaign where the miner selects, on testnet 567, observe
    # asks the validator for the recorded submission's verdict (read-only, at
    # most once per chain epoch) and stores it as a submit would. Elsewhere
    # the signer refuses that read, and only a submit asks.
    "evaluation_queued": (
        "The validator queued your submission and has no verdict yet. On "
        "testnet 567 you need not submit again: observe asks the validator for "
        "its result, at most once per chain epoch (tempo), and shows the "
        "verdict once there is one. Elsewhere, submit again later "
        "(carbon_submit) to ask for it. The frozen candidate is kept, and it "
        "is the same submission, never a second one."
    ),
    # Validator ruling (a): the receiver refuses a recipe it already graded
    # for this hotkey on its current exam set, before any exam is used.
    "same_recipe_already_submitted": (
        "You already submitted this exact recipe and it was graded on the "
        "current exam set, so it was not graded again and this final exam is "
        "still unused. Its result is the one shown where you first submitted "
        "it (Check for result reads it again). Your frozen candidate is kept. "
        "To use this exam, submit a different recipe (a new campaign, since "
        "this one keeps its frozen candidate), or wait for a new exam set: "
        "then this same recipe is graded again."
    ),
    # One graded exam per Challenge per round (week-1 item 104): refused at
    # admission, before any build, so nothing was built, graded or used.
    "epoch_limit_reached": (
        "One graded exam per Challenge per round, and your graded exam for "
        "this round is already used or in progress. Nothing was built or "
        "graded for this submission and it used none of your allowance. Your "
        "frozen candidate is kept: submit it again when the next round opens "
        "(a round is 360 blocks, about 72 minutes; the receiver's answer names "
        "the block and the time)."
    ),
    "exam_daily_allowance_reached": (
        "You have used your graded exams for the day on this Challenge. "
        "Nothing was built or graded for this submission and it used none of "
        "your allowance. Your frozen candidate is kept: a slot frees as "
        "earlier graded exams age past one day, so submit it again in a later "
        "round."
    ),
    # The one-waiting rule: the receiver's own sentence (`coldkey_waiting`), word for word, then what the client adds: where
    # to withdraw, and which hotkey may be the one waiting. A test holds each to the receiver's text.
    "hotkey_submission_waiting": (
        "One waiting submission per hotkey on this Challenge: this hotkey already has a submission queued, building or "
        "waiting for its grade on this validator. Nothing was built or graded for this submission and it used none of "
        "your allowance. Submit again once that submission has its result, or withdraw it while it is still queued, if "
        "this validator offers withdrawal (withdraw command). To submit a different model now, use Withdraw (while "
        "queued) on the waiting one in the Launchpad first. Your frozen candidate is kept."
    ),
    "coldkey_submission_waiting": (
        "One waiting submission per coldkey on this Challenge: a submission from a hotkey of this coldkey is already "
        "queued, building or waiting for its grade on this validator. Nothing was built or graded for this submission "
        "and it used none of your allowance. Submit again once that submission has its result. Another hotkey under "
        "your coldkey may be the one waiting; a submission still queued can be withdrawn from the Launchpad that made "
        "it (Withdraw (while queued)). The live SN116 challenges do not count waiting submissions per coldkey: they allow "
        "one waiting submission per hotkey (hotkey_submission_waiting), but your daily graded tries are still shared by "
        "all hotkeys under one coldkey. Your frozen candidate is kept."
    ),
    # The allowance-group refusals, in plain words (the receiver's "funder map" and "chain snapshot" are internal names).
    "allowance_group_unmapped": (
        "This is not a mistake on your side. The validator cannot yet place your coldkey in its list for graded exams, "
        "so it cannot grade this submission yet. No graded-exam slot was used for it. Try again later; if it keeps "
        "happening, send us the UTC time and the last 4 characters of your hotkey. Your frozen candidate is kept."
    ),
    "allowance_group_unresolved": (
        "This is not a mistake on your side. The validator cannot yet match your hotkey to its coldkey, so it cannot "
        "take or grade this submission yet. No graded-exam slot was used for it. Try again later; if it keeps "
        "happening, send us the UTC time and the last 4 characters of your hotkey. Your frozen candidate is kept."
    ),
    "direct_provider_registration_unavailable": (
        "The validator could not confirm your hotkey's registration on this subnet from a fresh chain read. Check that "
        "your hotkey is registered (carbon_onboarding_status), then submit again in a few minutes. If it keeps "
        "happening, send us the UTC time and the last 4 characters of your hotkey. Your frozen candidate is kept."
    ),
    # HTTP 410 on a result read (`version_close`): the submission was still queued when its Challenge version closed. No
    # instruction to submit again: whether such a submission is owed a re-run is V2's and the owner's to rule.
    "version_closed": (
        "This submission was still queued when its version of the Challenge closed, so it was closed, not graded, and "
        "nothing was charged. This is not a result about your model."
    ),
    # `lean_recipe` Unavailable: the version is registered but its pool-only exam is not (a new family's version before
    # its rows are complete). Carbon's registration, never the recipe's; no charge sentence (the grade path decides).
    "official_version_without_pool": (
        "The validator knows this version, but its graded exam is not set up yet, so it could not grade this submission. "
        "This is on Carbon's side and is not a result about your model. Submit again once the version is announced as "
        "open. Your frozen candidate is kept."
    ),
    # `lean_recipe_retention` RetentionUnavailable: the version's regrade case bank does not match its declared practice
    # form (dtype or shape). Carbon's material, never the recipe's; no charge sentence (the grade path decides).
    "regrade_case_bank_contract_changed": (
        "The validator's grading material for this version does not match the form the version declares, so the grade "
        "could not run. This is on Carbon's side and is not a result about your model. If it persists, send us the UTC "
        "time and the last 4 characters of your hotkey. Your frozen candidate is kept."
    ),
    # HTTP 503 `status: updating` (`battery.intake.updating_answer`), before anything is read or admitted.
    "door_updating": (
        "Carbon is upgrading the validator; please retry shortly. Nothing was built or graded for this request and "
        "nothing was charged. The Launchpad's Your place in line card shows when the validator is back. Your frozen "
        "candidate is kept."
    ),
    # The Carbon submission terms (owner G-LEAD-50; `carbon.development_session.submission_terms`): from a version's open
    # every submission carries the miner's acceptance of the exact terms text, else the client (before signing) and the
    # validator refuse it. The four text codes are Carbon's side: the served text could not be shown as the version named it.
    "terms_not_accepted": (
        "This version of the Challenge needs you to accept the Carbon submission terms before you submit. Read them and "
        "accept them in the Launchpad (Submission terms), or run: python -m carbon.development_session.submission_terms "
        "--door <the validator's URL>. Nothing was sent, graded or charged. Your frozen candidate is kept."
    ),
    # The door's own two (door-code's terms wire, RECEIPTS 23 Nov 02:43:22Z): the accepted version or sha is not the door's current one; or the
    # door cannot serve or record terms just now (not counted, nothing admitted).
    "terms_mismatch": (
        "The validator's submission terms changed since you accepted them. Read and accept the current version in the "
        "Launchpad (Submission terms), or run: python -m carbon.development_session.submission_terms --door <the "
        "validator's URL>, then submit again. Nothing was graded or charged. Your frozen candidate is kept."
    ),
    "terms_unavailable": (
        "The validator cannot take submissions under its terms just now. This is on Carbon's side: nothing was admitted, "
        "graded or charged, and it does not count against you. Try again later. Your frozen candidate is kept."
    ),
    "terms_facts_invalid": (
        "The validator named its submission terms in a form this client cannot read, so nothing was sent, graded or "
        "charged. This is on Carbon's side. Update Carbon and try again; if it persists, send us the UTC time and the "
        "last 4 characters of your hotkey. Your frozen candidate is kept."
    ),
    "terms_text_unavailable": (
        "The validator's submission terms could not be read just now, so nothing was accepted, sent, graded or charged. "
        "Try again shortly. Your frozen candidate is kept."
    ),
    "terms_text_oversized": (
        "The submission terms the validator served are larger than this client reads, so they were not shown or "
        "accepted. This is on Carbon's side; nothing was sent, graded or charged. Send us the UTC time and the last 4 "
        "characters of your hotkey. Your frozen candidate is kept."
    ),
    "terms_text_digest_mismatch": (
        "The submission terms the validator served do not match the version it named, so they were not shown or "
        "accepted. This is on Carbon's side; nothing was sent, graded or charged. Send us the UTC time and the last 4 "
        "characters of your hotkey. Your frozen candidate is kept."
    ),
    # The validator's own stop cancelled the submission before it ran (`direct_task_cancelled`); the client already sent
    # it once more by itself. Our side: no instruction to submit again.
    "direct_task_cancelled": (
        "The validator stopped before it ran this submission and cancelled it, twice. This is on our side, not a result "
        "about your candidate, and nothing was graded or charged. Your frozen candidate is kept. Check for the result "
        "later; if it still shows cancelled, send us the UTC time and the last 4 characters of your hotkey."
    ),
    # The graph's size limit: named the way miners say it, then the measure.
    "fitted_info_over_budget": (
        "Your graph is over the 32 KiB size limit. It is counted as the compressed (zlib level 9) size of the whole "
        "graph, in bytes, not tokens or characters: the operations, wiring, shapes, constants and every static value "
        "in your ops' parameters all count. Nothing was graded. Your frozen candidate is kept; the kit's rules for "
        "your graph say what counts, and a graph with repeated layers compresses far below pasted numbers."
    ),
    # One line for the whole class (OWNER-BUILD-REFUSAL-SPLIT-01): the public receipt carries only this code, never the
    # private reason (`build_refusal.CODES`: bundle_graph_caps_refused, cap_exceeded, bundle_graph_oversized, ...).
    "candidate_build_refused": (
        "Carbon's build refused your graph because of something in it (not a feature Carbon is missing): for example a "
        "malformed graph, a limit the kit names, or a policy rule. One thing to check first is the 32 KiB size limit: the "
        "compressed (zlib level 9) size of the whole graph, in bytes, not tokens. Nothing was graded. Your frozen "
        "candidate is kept."
    ),
    # LAUNCHPAD-PAGE-USABILITY-01: says what still works and what to do,
    # since a miner usually cannot add an intake until one is published.
    "construction_submission_unserved": (
        "This campaign's level does not submit through a level intake. A "
        "direct campaign (a catalog, graph or bundle recipe) submits to its "
        "construction receiver: freeze a practised recipe and submit again; "
        "if this persists, update Carbon and review your setup."
    ),
    "evaluation_unavailable": (
        "Your frozen candidate is kept, but it cannot be evaluated yet: no "
        "validator deployment or intake is configured for this Challenge in "
        "your runner profile. When a validator intake is published for it, "
        "update Carbon and review again under Set up your environment "
        "(carbon_setup_review), which writes it into your profile, or name a "
        "validator intake you run yourself; then submit again. Until then you "
        "can still launch, practise, observe, and stop or pause your campaign."
    ),
    "evaluation_failed_infra": (
        "The validator's infrastructure failed. That is not a scientific "
        "result. The frozen candidate is kept; submit again later."
    ),
    # A chain read refused or dropped after its retries (12h S4).
    "chain_read_failed_infra": (
        "Carbon could not read the subnet's chain: its endpoint was busy or "
        "unreachable after several tries. That is infrastructure, not your "
        "work; your campaign is kept. Resume it in a minute (carbon_resume, "
        "or Resume in the Control Center)."
    ),
    "intake_unreachable": (
        "The validator intake could not be reached. The frozen candidate is "
        "kept. For an intake on this machine's loopback (a tunnel to a "
        "validator), start the tunnel or the validator, since Carbon cannot "
        "tell which is not running; otherwise check the address and your "
        "connection. Then submit again."
    ),
    # M1 E2E R5-2: a direct campaign's construction receiver did not answer.
    # The profile does name it, so this is never "no intake configured".
    # Validator (E9 follow-up): the codes that can follow a submit, given
    # their own step before the generic one.
    "intake_busy": (
        "The validator is busy and turned your submit away before reading it, "
        "even after several tries. Nothing was sent, charged or graded, and "
        "the frozen candidate is kept. Wait a minute and submit again."
    ),
    "construction_request_deadline": (
        "Your construction receiver did not answer before the submit's "
        "deadline. The frozen candidate is kept. If the receiver did get your "
        "submission, submitting again returns that submission's result; it is "
        "never graded twice. Submit again later."
    ),
    "construction_intake_answer_unrecognised": (
        "Your construction receiver answered in a form this Carbon does not "
        "read. The frozen candidate is kept. If the receiver did get your "
        "submission, submitting again returns that submission's result; it is "
        "never graded twice. If it repeats, the receiver may run another "
        "Carbon version: update Carbon, or ask its operator."
    ),
    "construction_snapshot_unavailable": (
        "Your construction receiver did not report its current exam, so "
        "nothing was signed or sent. The frozen candidate is kept. Submit "
        "again later; if it repeats, ask the receiver's operator."
    ),
    "construction_intake_contract_mismatch": (
        "The intake this campaign submits to is not a DEVELOPMENT receiver "
        "for this Challenge, so nothing was signed or sent. The frozen "
        "candidate is kept. Read your setup (carbon_setup_status, which "
        "changes nothing) to see which Challenge each receiver serves."
    ),
    "construction_intake_identity_mismatch": (
        "The receiver reported other identities than the ones your setup "
        "pins for it, so nothing was signed or sent. The frozen candidate is "
        "kept. Read your setup (carbon_setup_status) and ask the receiver's "
        "operator which receiver serves this Challenge now."
    ),
    "construction_intake_changed_since_submission": (
        "This round's candidate was submitted to another receiver than the "
        "one your setup names now, and nothing was sent. Its result is read "
        "from the receiver it was submitted to; set that one back to read it."
    ),
    "construction_contract_not_registered": (
        "This Carbon does not register this Challenge version's recipe "
        "contract, so nothing was sent. The frozen candidate is kept. Update "
        "Carbon (scripts/install_miner.sh --update), then start a campaign on "
        "the version offered."
    ),
    "construction_contract_binding_mismatch": (
        "The recipe's Challenge binding differs from the contract this Carbon "
        "registers for that version, so nothing was sent. The frozen "
        "candidate is kept. Update Carbon, then start a campaign on the "
        "version offered."
    ),
    "construction_admission_record_required": (
        "Check for result needs this round's own submission record, which is "
        "missing or no longer matches the frozen recipe, so nothing was read. "
        "Submit again from this campaign to record it."
    ),
    "exam_feedback_unavailable": (
        "Your grade could not be read from the receiver just now. Your "
        "submission is not affected. Try Check for result again later."
    ),
    "exam_feedback_reply_invalid": (
        "The receiver's grade answer was not in the form Carbon accepts, so "
        "it is not shown. Your submission is not affected. Try again later; "
        "if it repeats, the receiver may run another Carbon version."
    ),
    "construction_intake_unavailable": (
        "Your construction receiver is configured but could not be reached, "
        "or did not answer. The frozen candidate is kept. If the receiver did "
        "get your submission, submitting again returns that submission's "
        "result; it is never graded twice. For a receiver on this machine's "
        "loopback (a tunnel), start the tunnel; otherwise the receiver may be "
        "down, so ask its operator or wait. Then submit again."
    ),
    # Every other closed code a submission through a validator intake can
    # end with (`carbon.battery.campaign.intake_code`: the intake's and its
    # transport's codes, `intake_client.REFUSALS`, and the trip's own). None
    # is a verdict on the recipe, and none uses the epoch: the frozen
    # candidate is kept, and Carbon builds and your signer signs a fresh
    # request each time you submit (W1; LP-PROD-G's codes).
    "intake_mismatch": (
        "The configured intake serves another chain or Challenge, or is not a "
        "battery intake. Nothing was sent for evaluation; the frozen candidate "
        "is kept. Correct this Challenge's validator intake address under Set "
        "up your environment, then submit again."
    ),
    # LAUNCHPAD-ACCEPT-03: checked before anything is signed.
    "intake_receiver_mismatch": (
        "The validator intake reports another receiver hotkey than the one "
        "your profile pins for this Challenge, so nothing was signed or sent; "
        "the frozen candidate is kept. Read your setup (carbon_setup_status, "
        "which changes nothing) to see the intake address and the receiver "
        "hotkey your profile pins; to change either, the miner reviews setup "
        "again, which rewrites the profile. Then submit again."
    ),
    # Launchpad Test Runner G3: a construction receiver serves exactly one
    # Challenge version, and the intake this submit reached serves another.
    "construction_intake_challenge_mismatch": (
        "The intake this campaign submits to serves another Challenge: each "
        "validator intake serves exactly one Challenge version, so nothing was "
        "signed or sent, and the frozen candidate is kept. Read your setup "
        "(carbon_setup_status, which changes nothing): it shows which "
        "Challenge each intake serves. If none serves this Challenge and "
        "version, no receiver serves it for you yet: practise it now, and add "
        "one when it is published (setup review, which rewrites the profile), "
        "then submit again."
    ),
    "construction_intake_chain_mismatch": (
        "The intake this campaign submits to serves another chain or subnet, "
        "so nothing was signed or sent; the frozen candidate is kept. Check "
        "the intake address under Set up your environment, then submit again."
    ),
    "construction_contract_not_served": (
        "The intake serves this Challenge but not this campaign's construction "
        "contract, so nothing was signed or sent; the frozen candidate is "
        "kept. The intake may run another Carbon version: check it, or use an "
        "intake that serves this version, then submit again."
    ),
    "intake_signer_changed": (
        "This epoch's candidate was submitted under another hotkey than the "
        "signer now running, and nothing was sent. Start carbon-miner-signer "
        "for the hotkey that submitted it, then submit again to read its "
        "result; a candidate is never submitted under a second hotkey."
    ),
    "intake_changed_since_submission": (
        "This epoch's candidate was submitted to another validator intake "
        "than the one now configured. Configure that intake again, then submit "
        "again to read its result; a candidate is never submitted twice."
    ),
    "intake_answer_unrecognised": (
        "The validator intake answered in a way this Carbon does not "
        "recognise, so nothing was evaluated; the frozen candidate is kept. "
        "Check that the intake address serves this Carbon version, then "
        "submit again."
    ),
    # VALIDATOR-29: the intake's score-feed read. Neither is a verdict on
    # the recipe, and neither changes a submission.
    "feed_not_served": (
        "This validator intake does not publish a score feed, so no released "
        "scores were read. Nothing was submitted or changed; the frozen "
        "candidate is kept. Read released scores from an intake that serves "
        "the feed, or check again later."
    ),
    "feed_unavailable": (
        "The validator's score feed could not be read or did not verify, so "
        "no released scores were shown. Nothing was submitted or changed; the "
        "frozen candidate is kept. Scores are released only after the windows "
        "they came from close; check again later."
    ),
    "signer_unavailable": (
        "Your signer did not sign the submission: it is not running, or it "
        "declined. Start carbon-miner-signer for your registered hotkey, then "
        "submit again; the frozen candidate is kept."
    ),
    "rate": (
        "The validator intake is limiting requests from your address. Wait a "
        "minute, then submit again; the frozen candidate is kept."
    ),
    "capacity": (
        "The validator intake is busy. Submit again in a few minutes; the "
        "frozen candidate is kept."
    ),
    "inbox_full": (
        "The validator's queue is full. Submit again later; the frozen "
        "candidate is kept."
    ),
    "body": (
        "The intake refused the submission as larger than it accepts (64 "
        "KiB), so nothing was evaluated; the frozen candidate is kept. Check "
        "that the intake address serves this Carbon version; if it does, this "
        "recipe is too large to submit to it."
    ),
    "body_timeout": (
        "The submission's body did not reach the intake in time, so nothing "
        "was evaluated; the frozen candidate is kept. Check your connection, "
        "then submit again."
    ),
    "peer_header_invalid": (
        "Contact the validator's operator to fix its proxy connection, then retry."
    ),
    "headers": (
        "The intake refused the request's headers (one was repeated), so "
        "nothing was evaluated; the frozen candidate is kept. Check that "
        "nothing between you and the intake, such as a proxy, changes "
        "requests, then submit again."
    ),
    "not_found": (
        "The validator holds no submission of this candidate for your hotkey. "
        "Submit again; the frozen candidate is kept."
    ),
    "tool": (
        "The intake does not take the request this Carbon sends, so nothing "
        "was evaluated; the frozen candidate is kept. Check that the intake "
        "address serves this Carbon version, then submit again."
    ),
    "submission_fields": (
        "The intake does not take the submission this Carbon sends, so "
        "nothing was evaluated; the frozen candidate is kept. Check that the "
        "intake address serves this Carbon version, then submit again."
    ),
    "status_fields": (
        "The intake does not take the status request this Carbon sends; the "
        "frozen candidate is kept. Check that the intake address serves this "
        "Carbon version, then submit again."
    ),
    "snapshot_unknown": (
        "The validator no longer holds the chain snapshot the request named. "
        "Submit again: the request is rebuilt on a fresh snapshot. The frozen "
        "candidate is kept."
    ),
    "snapshot_unavailable": (
        "The validator cannot read the chain right now; that is on its side. "
        "Submit again in a few minutes; the frozen candidate is kept."
    ),
    "hotkey_window_used": (
        "Your hotkey already has its submission for this tempo. Submit again "
        "once the next window opens; the frozen candidate is kept."
    ),
    "receipt_block_missing": (
        "The validator could not date this submission. Submit again; the "
        "frozen candidate is kept."
    ),
    "commitment_contested": (
        "Another hotkey committed this recipe's hash on chain first, so it counts "
        "for that hotkey, not yours: the earliest commitment block, then the "
        "earlier transaction in that block, decides (OWNER-COMMITMENT-POSTER-01 "
        "D6). Recommitting the same hash cannot change that; build and freeze a "
        "different candidate."
    ),
    "commitment_reader_unavailable": (
        "Your hotkey's on-chain commitment could not be read just now, by "
        "this validator or by Carbon before it sent anything; that is not a "
        "verdict on the recipe. Try again in a few minutes, or submit to "
        "another validator; the frozen candidate is kept."
    ),
    "commitment_required": (
        "This validator requires the frozen candidate's hash committed on "
        "chain first. Commit it (carbon_commit with this campaign; your "
        "signer asks you to confirm it in its terminal) or with your own "
        "Bittensor SDK code, then submit again (or resume, where Carbon's "
        "agent selects); the frozen candidate is kept."
    ),
    "commitment_stale": (
        "This validator counts a commitment only if it was posted after your "
        "hotkey's previous admitted submission. Recommit it (carbon_commit "
        "with this campaign and recommit=true; your signer asks you to "
        "confirm it in its terminal), then submit again (or resume, where "
        "Carbon's agent selects); the frozen candidate is kept."
    ),
    # The commitment itself (LAUNCHPAD-ACCEPT-02): the Launchpad's door and
    # the poster (`carbon.chain.commitment_poster.PostCode`).
    "recommit_boolean_required": "Send recommit as true or false.",
    "commitment_not_offered": (
        "This campaign's Challenge uses no on-chain commitment. Submit "
        "without one (carbon_submit)."
    ),
    "commitment_digest_unavailable": (
        "Carbon could not work out the frozen candidate's commitment digest, "
        "so nothing was asked or sent. Report it; the frozen candidate is "
        "kept."
    ),
    "commitment_bad_digest": (
        "The digest to commit is not a sha256 digest, so nothing was asked "
        "or sent. Report it: Carbon computes it from the frozen candidate."
    ),
    "commitment_fee_unknown": (
        "The chain did not quote the commitment's fee, so nothing was signed "
        "or sent. Commit again in a few minutes (carbon_commit)."
    ),
    "commitment_fee_over_ceiling": (
        "The fee rose above your signer's ceiling after you confirmed, so the "
        "signature was discarded unsent. Commit again later (carbon_commit)."
    ),
    "commitment_call_mismatch": (
        "Your signer returned another call than the one prepared, so nothing "
        "was sent. Check that your signer and Carbon are the same version, "
        "then commit again (carbon_commit)."
    ),
    "commitment_signature_invalid": (
        "The signature did not verify for your hotkey, so nothing was sent. "
        "Check that your signer holds your registered hotkey, then commit "
        "again (carbon_commit)."
    ),
    "commitment_in_flight": (
        "A commitment for this hotkey is already being posted. Observe until "
        "it settles (carbon_observe); it is never sent twice."
    ),
    "commitment_ambiguous": (
        "A commitment was broadcast and its outcome is not known yet. Carbon "
        "never sends it again: it reads the chain until the request's era has "
        "passed (about 26 minutes). Observe (carbon_observe), and commit "
        "again only if it did not land."
    ),
    "commitment_failed": (
        "The chain included the commitment and rejected it, so it is not on "
        "chain. Commit again later (carbon_commit); the frozen candidate is "
        "kept."
    ),
    "commitment_not_observed": (
        "The commitment was finalized but did not read back as your hotkey's "
        "commitment. Observe again in a minute (carbon_observe); commit again "
        "(carbon_commit) only if it is still not on chain."
    ),
    # The signer's own commit refusals (`carbon_miner_signer.CommitRefusal`),
    # by their closed values. None signed anything.
    "MALFORMED_REQUEST": (
        "Your signer refused the commitment request as malformed; nothing was "
        "signed or sent. Check that your signer and Carbon are the same "
        "version, then commit again (carbon_commit)."
    ),
    "COMMITMENT_NOT_PINNED": (
        "Your signer's commitment pins are incomplete, so it signs no "
        "commitment; nothing was sent. Update carbon-miner-signer to a "
        "release whose commitment record is complete, restart it, then commit "
        "again (carbon_commit)."
    ),
    "NOT_A_COMMITMENT": (
        "Your signer refused a call that is not the one commitment call it "
        "signs; nothing was signed or sent. Check that your signer and Carbon "
        "are the same version, then commit again (carbon_commit)."
    ),
    "BAD_DIGEST": (
        "Your signer refused the digest as not a sha256 digest; nothing was "
        "signed or sent. Report it: Carbon computes it from the frozen "
        "candidate."
    ),
    "WRONG_NETUID": (
        "Your signer refused a commitment for another subnet than the one it "
        "started for; nothing was signed or sent. Start it for the subnet "
        "your profile names, then commit again (carbon_commit)."
    ),
    "WRONG_NETWORK": (
        "Your signer refused a commitment for another network than the one it "
        "started for; nothing was signed or sent. Start it for the network "
        "your profile names, then commit again (carbon_commit)."
    ),
    "NONZERO_TIP": (
        "Your signer refused a commitment carrying a tip; nothing was signed "
        "or sent. Check that your signer and Carbon are the same version, "
        "then commit again (carbon_commit)."
    ),
    "IMMORTAL_ERA": (
        "Your signer refused an immortal transaction; nothing was signed or "
        "sent. Check that your signer and Carbon are the same version, then "
        "commit again (carbon_commit)."
    ),
    "ERA_TOO_LONG": (
        "Your signer refused a transaction whose era is longer than its cap; "
        "nothing was signed or sent. Check that your signer and Carbon are the "
        "same version, then commit again (carbon_commit)."
    ),
    "PAYLOAD_MISMATCH": (
        "Your signer's own rebuild of the transaction differs from what was "
        "prepared, so it signed nothing and nothing was sent. Check that your "
        "signer and Carbon are the same version, then commit again "
        "(carbon_commit)."
    ),
    "FEE_UNKNOWN": (
        "Your signer had no fee to check, so it signed nothing and nothing "
        "was sent. Commit again in a few minutes (carbon_commit)."
    ),
    "FEE_OVER_CEILING": (
        "The quoted fee is above your signer's recorded ceiling, so it signed "
        "nothing and nothing was sent. The ceiling is not changed from here; "
        "commit again later (carbon_commit)."
    ),
    "ALREADY_COMMITTED_THIS_TEMPO": (
        "Your signer already signed a commitment this tempo (at most one per "
        "tempo, about 72 minutes). Commit again once the next tempo starts "
        "(carbon_commit)."
    ),
    "STALE_CHAIN_CONTEXT": (
        "The chain moved on while your signer was asked, so it signed nothing "
        "and nothing was sent. Commit again (carbon_commit)."
    ),
    "COMMIT_IN_FLIGHT": (
        "Your signer is already asking you to confirm another commitment. "
        "Answer it in the signer's terminal, then observe (carbon_observe)."
    ),
    "NOT_CONFIRMED": (
        "The commitment was not confirmed in your signer's terminal, so "
        "nothing was signed or sent. Commit again (carbon_commit) and type the "
        "digest's last 8 characters there; an agent cannot confirm it."
    ),
    "LEDGER_UNAVAILABLE": (
        "Your signer could not read or write its own commitment ledger, so it "
        "signed nothing. Check the signer's state directory, restart it, then "
        "commit again (carbon_commit)."
    ),
    "AUTO_CONFIRM_NOT_ALLOWED": (
        "Your signer auto-confirms only allow-listed testnet 567 hotkeys, and "
        "this commitment is not one; nothing was signed or sent. Restart the "
        "signer without --auto-confirm-commitments and confirm in its "
        "terminal, then commit again (carbon_commit)."
    ),
    # Submission fee burn & retry-credit messages (`OWNER-SUBMISSION-FEE-01`, `H16`).
    "fee_required": (
        "This Challenge version requires an on-chain submission burn or an "
        "unspent retry credit. Update Carbon and ensure carbon-miner-signer "
        "is started with --enable-fee-burns, then submit again; the frozen "
        "candidate is kept."
    ),
    "fee_fields_invalid": (
        "The submission request sent invalid or conflicting fee fields; "
        "nothing was admitted or spent. Update Carbon to the current release "
        "and submit again; the frozen candidate is kept."
    ),
    "fee_extrinsic_malformed": (
        "The submission burn extrinsic identifier was malformed, so nothing "
        "was admitted or spent. Submit again so Carbon resolves a valid "
        "receipt; the frozen candidate is kept."
    ),
    "fee_not_finalized": (
        "Your submission burn transaction is not yet finalized on the "
        "validator's chain view. Wait about 24 seconds (two blocks) and "
        "submit again; your unspent burn receipt is reused automatically at "
        "no extra TAO, and the frozen candidate is kept."
    ),
    "fee_already_spent": (
        "That burn transaction was already spent on an earlier admitted "
        "submission. Submit again so Carbon prepares a fresh preflight check; "
        "the frozen candidate is kept."
    ),
    "fee_extrinsic_expired": (
        "That earlier unspent burn transaction is older than the validator's "
        "lookback window. Submit again to broadcast a fresh burn; the frozen "
        "candidate is kept."
    ),
    "fee_before_policy_min_block": (
        "That burn transaction finalized before the validator's active fee "
        "policy minimum block. Submit again to prepare a fresh burn under the "
        "current policy; the frozen candidate is kept."
    ),
    "fee_burn_not_found": (
        "The validator did not find a matching AddStakeBurn event or Gamma "
        "spend in that finalized block; your local record in "
        "~/.carbon/fee-burns (or ~/.carbon/gamma-spends) is preserved so "
        "Carbon does not pay twice. Wait a minute and submit again, or "
        "inspect your local state before retrying."
    ),
    "fee_hotkey_mismatch": (
        "That burn transaction was credited to a different hotkey than the "
        "signing hotkey, so nothing was admitted. Submit with the matching "
        "hotkey; the frozen candidate is kept."
    ),
    "fee_challenge_mismatch": (
        "That burn transaction's remark bound a different Challenge or a "
        "different validator receiver hotkey, so this door refused it. Submit "
        "to the matching validator door or prepare a burn for this Challenge; "
        "the frozen candidate is kept."
    ),
    "fee_amount_insufficient": (
        "The burn amount on that transaction is below the validator's current "
        "published submission fee. Submit again so Carbon reads the live "
        "preflight fee; the frozen candidate is kept."
    ),
    "fee_credit_invalid": (
        "The submission retry-credit identifier was malformed, so nothing was "
        "admitted or spent. Submit again so preflight selects your active "
        "credit; the frozen candidate is kept."
    ),
    "fee_credit_not_found": (
        "That submission retry credit was not found for your hotkey and "
        "Challenge on this validator. Submit again so preflight checks your "
        "available credits; the frozen candidate is kept."
    ),
    "fee_credit_already_spent": (
        "That submission retry credit was already redeemed on an earlier "
        "admission. Submit again so preflight checks your remaining credits "
        "or prepares a new burn; the frozen candidate is kept."
    ),
    "fee_policy_unavailable": (
        "The validator's submission fee configuration is temporarily "
        "unavailable on its side; nothing was spent and nothing counts "
        "against you. Submit again in a few minutes; the frozen candidate is "
        "kept."
    ),
    "fee_verifier_unavailable": (
        "The validator could not read finalized burn events from the chain "
        "just now; nothing was lost and your unspent burn stays valid. Submit "
        "again in a minute; the frozen candidate is kept."
    ),
    "fee_facts_invalid": (
        "The validator's published fee metadata did not pass client checks, "
        "so nothing was signed or spent. Update Carbon and submit again in a "
        "minute; the frozen candidate is kept."
    ),
    "fee_not_required_by_door": (
        "This validator door does not require a submission fee right now, so "
        "nothing was spent. Submit again without an explicit fee receipt; the "
        "frozen candidate is kept."
    ),
    "fee_preflight_unavailable": (
        "The validator's zero-cost preflight check was temporarily "
        "unavailable, so no burn was signed or broadcast. Wait a minute and "
        "submit again; the frozen candidate is kept."
    ),
    "fee_preflight_reply_invalid": (
        "The validator's preflight reply had an unexpected format, so Carbon "
        "refused before signing any burn. Update Carbon and submit again; the "
        "frozen candidate is kept."
    ),
    "fee_poster_required": (
        "Submitting to a paid validator door requires carbon-miner-signer "
        "started with --enable-fee-burns; nothing was spent. Start the signer "
        "with --enable-fee-burns and submit again."
    ),
    "fee_burn_in_flight": (
        "Another submission burn for this hotkey and Challenge is already in "
        "progress in ~/.carbon/fee-burns. Wait about 15 to 30 seconds for it "
        "to finalize, then submit again; Carbon never broadcasts two burns at "
        "once."
    ),
    "fee_burn_ambiguous": (
        "A submission burn was broadcast and its finalization is not confirmed "
        "yet. Carbon keeps looking for it and never signs a second burn on its "
        "own, so you will not be charged twice; wait a minute and submit again."
    ),
    "fee_burn_not_observed": (
        "Carbon has not seen the broadcast burn on chain, or cannot read its "
        "record, so ~/.carbon/fee-burns is locked against signing a second "
        "burn. Submit again in a minute. If it still answers this after about "
        "26 minutes, check your on-chain history; only if no burn is there, run "
        "the burn-record clear command with --force (docs/MINING.md) and submit again."
    ),
    "door_probe_refuses_paid_door": (
        "This validator charges a submission fee, and the door probe never "
        "spends, so the probe did not run. Nothing was sent or spent."
    ),
    "fee_burn_chain_unavailable": (
        "Carbon could not reach the Bittensor RPC endpoint to prepare or "
        "verify the submission burn; nothing was signed or spent. Check your "
        "network connection and submit again in a minute."
    ),
    "fee_burn_failed": (
        "Subtensor rejected the submission burn transaction on-chain (for "
        "example, insufficient free TAO balance on your hotkey or limit price "
        "exceeded), so no TAO was burned. Fund your hotkey with enough TAO "
        "for the submission fee plus network fee, then submit again."
    ),
    "fee_burn_bad_request": (
        "The submission burn parameters were invalid before signing, so "
        "nothing was signed or spent. Update Carbon and submit again."
    ),
    "fee_burn_tx_fee_unknown": (
        "The Bittensor RPC node did not return a network fee estimate, so "
        "Carbon refused to sign the submission burn. Submit again in a minute."
    ),
    "fee_burn_tx_fee_over_ceiling": (
        "The estimated Subtensor network fee exceeded the signer's 0.005 TAO "
        "network-fee ceiling, so nothing was signed or spent. Submit again "
        "once network congestion subsides."
    ),
    "fee_burn_call_mismatch": (
        "The call bytes reconstructed by carbon-miner-signer did not match the "
        "prepared extrinsic, so nothing was broadcast. Update Carbon and "
        "carbon-miner-signer to matching versions, then submit again."
    ),
    "fee_burn_signature_invalid": (
        "The signature returned by carbon-miner-signer did not verify against "
        "your hotkey, so nothing was broadcast. Check that carbon-miner-signer "
        "holds the expected hotkey, then submit again."
    ),
    # A signer's submission-burn refusal reaches the miner as one closed code:
    # signer_refused_ + the refusal in lower case (PR 1437; the poster and the
    # campaigns build it, names agreed with registry-a). The bare names are the
    # commitment refusals' own and keep their commitment words.
    "signer_refused_malformed_request": (
        "Your signer refused a submission burn request it could not read, so "
        "nothing was signed or spent. Update Carbon and carbon-miner-signer to "
        "the same release, then submit again."
    ),
    "signer_refused_fee_burn_disabled": (
        "Your signer has submission burns turned off, so nothing was signed or "
        "spent. Restart carbon-miner-signer with --enable-fee-burns finney (on "
        "testnet: --enable-fee-burns testnet), then submit again."
    ),
    "signer_refused_not_a_fee_burn": (
        "Your signer refused the request because it was not the submission "
        "burn transaction it signs, so nothing was signed or spent. Update "
        "Carbon and carbon-miner-signer to the same release, then submit again."
    ),
    "signer_refused_bad_challenge": (
        "Your signer refused the submission burn because the Challenge it "
        "names was malformed, so nothing was signed or spent. Update Carbon, "
        "then submit again."
    ),
    "signer_refused_bad_receiver": (
        "Your signer refused a submission burn addressed to a validator that "
        "is invalid or not on its --receiver list, so nothing was signed or "
        "spent. Check that you submit to the validator you meant; to allow this "
        "one, restart the signer with its hotkey added as another --receiver."
    ),
    "signer_refused_bad_amount": (
        "Your signer refused the submission burn because its amount or limit "
        "price was outside what the chain accepts, so nothing was signed or "
        "spent. Update Carbon, then submit again."
    ),
    "signer_refused_amount_over_max": (
        "The requested submission burn is above your signer's per-submission "
        "cap (--max-single-fee-tao, default 0.025 TAO, which is also the most "
        "it can be set to), so nothing was signed or spent. Check the fee the "
        "validator asks for before you submit again."
    ),
    "signer_refused_wrong_netuid": (
        "Your signer refused a submission burn for another subnet than the one "
        "it serves, so nothing was signed or spent. Check that Carbon and the "
        "signer use the same subnet, then submit again."
    ),
    "signer_refused_wrong_network": (
        "Your signer refused a submission burn for another network than the "
        "one named by --enable-fee-burns, so nothing was signed or spent. "
        "Restart the signer for the network you submit on, then submit again."
    ),
    "signer_refused_nonzero_tip": (
        "Your signer refused a submission burn that carried a tip, so nothing "
        "was signed or spent. Update Carbon and carbon-miner-signer to the "
        "same release, then submit again."
    ),
    "signer_refused_immortal_era": (
        "Your signer refused a submission burn with no validity window, so "
        "nothing was signed or spent. Update Carbon and carbon-miner-signer to "
        "the same release, then submit again."
    ),
    "signer_refused_era_too_long": (
        "Your signer refused a submission burn whose validity window is longer "
        "than it allows, so nothing was signed or spent. Update Carbon and "
        "carbon-miner-signer to the same release, then submit again."
    ),
    "signer_refused_payload_mismatch": (
        "The burn transaction your signer was asked to sign does not match "
        "what its version accepts, so nothing was signed or spent. Update "
        "Carbon and carbon-miner-signer to the same release, then submit again."
    ),
    "signer_refused_fee_unknown": (
        "Your signer could not check the network fee of the submission burn, "
        "so nothing was signed or spent. Submit again in a minute."
    ),
    "signer_refused_fee_over_ceiling": (
        "The network fee of the submission burn is above the ceiling your "
        "signer allows, so nothing was signed or spent. Submit again later, "
        "when the network fee is lower."
    ),
    "signer_refused_daily_budget_exceeded": (
        "Signing this submission fee payment would go over the 24-hour budget "
        "you set on carbon-miner-signer (--max-daily-fee-tao for a TAO burn, "
        "--max-daily-gamma for a Gamma spend), so nothing was signed or spent. "
        "Wait until earlier payments are more than 24 hours old, or restart the "
        "signer with a higher budget, then submit again."
    ),
    "signer_refused_stale_chain_context": (
        "Your signer's record shows a later chain position than this request, "
        "so the chain view used for it looks out of date and nothing was signed "
        "or spent. Submit again in a minute; if it repeats, check that Carbon "
        "and the signer use the same network."
    ),
    "signer_refused_fee_burn_in_flight": (
        "Your signer is already waiting on another submission burn request. "
        "Confirm or refuse it in the signer's terminal, then submit again."
    ),
    "signer_refused_not_confirmed": (
        "The submission fee payment was not confirmed in your signer's "
        "terminal, so nothing was signed or spent, and Carbon does not switch "
        "to the other fee rail on its own. Submit again and type the "
        "8-character code the signer shows (or start the signer with "
        "--max-daily-fee-tao or --max-daily-gamma for unattended runs)."
    ),
    "signer_refused_ledger_unavailable": (
        "Your signer could not read or write its record of submission fee "
        "payments (in ~/.carbon/signer), so it signed nothing and nothing was spent. "
        "Check that folder's disk space and permissions, then submit again."
    ),
    # Dual-Rail fee: the Gamma spend rail's own words.
    "gamma_spend_pending": (
        "A Gamma fee spend from your hotkey was sent, or may have been, and is "
        "not settled yet, so Carbon pays nothing new on any door until it is: "
        "paying again could pay twice. Wait about a minute and submit again; "
        "the spend is found by its own identity and reused at no extra cost. "
        "Do not delete ~/.carbon/gamma-spends."
    ),
    "gamma_spend_in_flight": (
        "Another Carbon process of yours is making this Gamma spend right now. "
        "Wait a moment and submit again; nothing new was sent by this attempt."
    ),
    "gamma_spend_ambiguous": (
        "Your Gamma spend was sent but its result could not be read, so Carbon "
        "keeps it on record and does not pay again. Wait a minute and submit "
        "again: if the spend landed it is reused, and if the chain shows it "
        "never did, Carbon says so before anything new is paid."
    ),
    "gamma_spend_not_observed": (
        "Your Gamma spend was sent but is not on the chain yet. Carbon keeps "
        "it on record and pays nothing new until the chain shows it or shows "
        "it never landed. Wait a minute and submit again."
    ),
    "gamma_spend_not_available": (
        "You asked for the Gamma fee rail (--rail gamma) but it cannot be used "
        "now: this door does not offer it, SN116 Gamma is not live on chain, "
        "your hotkey's Gamma deposit is below 2.25 Gamma, or your signer was "
        "not started with --enable-gamma-spends finney. Nothing was sent. Top "
        "up with scripts/topup_gamma.py, or submit without --rail gamma to use "
        "the TAO burn (until block 9,829,320, about 15:00 UTC on 29 Dec 2026, "
        "when the TAO burn rail ends and Gamma is the only way to pay)."
    ),
    "gamma_deposit_required": (
        "SN116 is Gamma only (the TAO burn rail ended at block 9,829,320, about "
        "15:00 UTC on 29 Dec 2026), and your hotkey's Gamma deposit is below the "
        "2.25 Gamma a submission costs. Nothing was paid or burned. Top up with "
        "scripts/topup_gamma.py (a dry run until you add --execute with your "
        "coldkey wallet), start carbon-miner-signer with --enable-gamma-spends "
        "finney, then submit again."
    ),
    "tao_burn_rail_retired": (
        "The 0.0125 TAO burn rail ended at block 9,829,320 (about 15:00 UTC on "
        "29 Dec 2026): SN116 is Gamma only. Nothing was signed or burned. Submit "
        "again without --rail tao (the default pays 2.25 Gamma), after topping up "
        "with scripts/topup_gamma.py and starting carbon-miner-signer with "
        "--enable-gamma-spends finney."
    ),
    "gamma_spend_not_finalized": (
        "Your Gamma spend is not yet finalized on the validator's chain view. "
        "Wait about 24 seconds (two blocks) and submit again; the spend is "
        "reused automatically at no extra cost, and the frozen candidate is "
        "kept."
    ),
    "gamma_spend_already_claimed": (
        "That Gamma spend already paid for an earlier admitted submission. "
        "Submit again so Carbon prepares a fresh fee check; the frozen "
        "candidate is kept."
    ),
    "gamma_spend_hotkey_mismatch": (
        "That Gamma spend was made by a different hotkey than the one signing "
        "this submission, so nothing was admitted. Submit with the hotkey that "
        "made the spend; the frozen candidate is kept."
    ),
    "gamma_spend_wrong_service": (
        "That Gamma spend went to a service other than Carbon's fee service, "
        "so it cannot pay this submission and nothing was admitted. Submit "
        "again so Carbon makes a correct spend; the frozen candidate is kept."
    ),
    "gamma_spend_amount_short": (
        "That Gamma spend is smaller than the 2.25 Gamma fee, so nothing was "
        "admitted. Submit again so Carbon makes a full spend; the frozen "
        "candidate is kept."
    ),
    "fee_id_ambiguous": (
        "The validator could not tell whether that fee receipt is a TAO burn "
        "or a Gamma spend, so it refused it and nothing was admitted. Submit "
        "again; if it repeats, tell Carbon support the receipt id."
    ),
    "gamma_spend_chain_unavailable": (
        "Carbon could not read the chain to make a Gamma spend, so nothing "
        "was signed or spent. Submit again in a minute."
    ),
    "gamma_spend_metadata_mismatch": (
        "The live chain no longer encodes the Gamma spend the way this Carbon "
        "release expects, so nothing was signed or spent. Update Carbon "
        "(git pull) and submit again; the TAO burn is used meanwhile."
    ),
    "gamma_spend_bad_request": (
        "Carbon built an invalid Gamma spend request, so nothing was signed "
        "or spent. Update Carbon and submit again."
    ),
    "gamma_spend_tx_fee_unknown": (
        "Carbon could not learn the network fee of the Gamma spend, so "
        "nothing was signed or spent. Submit again in a minute."
    ),
    "gamma_spend_tx_fee_over_ceiling": (
        "The network fee of the Gamma spend is above the zero ceiling Carbon "
        "and your signer allow, so nothing was signed or spent. Update Carbon, "
        "or submit again later."
    ),
    "gamma_spend_call_mismatch": (
        "The Gamma spend prepared on your machine differs from the one your "
        "signer approved, so nothing was sent. Update Carbon and submit again."
    ),
    "gamma_spend_signature_invalid": (
        "The signature returned for the Gamma spend did not verify for your "
        "hotkey, so nothing was sent. Check that carbon-miner-signer holds "
        "your registered miner hotkey, then submit again."
    ),
    "gamma_spend_rejected": (
        "The chain refused the Gamma spend before including it, so nothing "
        "was spent. Check your hotkey's Gamma deposit (2.25 Gamma needed), "
        "then submit again; the TAO burn is used if you do not force "
        "--rail gamma."
    ),
    "gamma_spend_failed": (
        "The Gamma spend was included on the chain but failed, so no Gamma "
        "was spent. Check your hotkey's Gamma deposit (2.25 Gamma needed), "
        "then submit again."
    ),
    "signer_refused_gamma_spend_disabled": (
        "Your signer was not started with --enable-gamma-spends finney, so it "
        "signed nothing and nothing was spent. Restart carbon-miner-signer "
        "with --enable-gamma-spends finney to pay in Gamma. Until block "
        "9,829,320 (about 15:00 UTC on 29 Dec 2026) you may leave it as is to "
        "pay the TAO burn; after that block Gamma is the only way to pay."
    ),
    "signer_refused_not_a_gamma_spend": (
        "Your signer was asked to sign something that is not the Gamma fee "
        "spend, so it signed nothing and nothing was spent. Update Carbon and "
        "carbon-miner-signer together, then submit again."
    ),
    "signer_refused_bad_service": (
        "The Gamma spend named a service other than Carbon's fee service, so "
        "your signer signed nothing and nothing was spent. Update Carbon and "
        "carbon-miner-signer together, then submit again."
    ),
    "signer_refused_gamma_spend_in_flight": (
        "Your signer is already waiting on another Gamma spend request. "
        "Confirm or refuse it in the signer's terminal, then submit again."
    ),
    "signer_refused_gamma_spend_same_block": (
        "Your signer already signed a Gamma spend in this block and signs one "
        "per block. Wait about 12 seconds and submit again."
    ),
    "backend_not_served": (
        "This validator has no worker image for your recipe's backend. That "
        "is not a verdict on the recipe, and nothing was recorded. Submit to "
        "a validator that serves the backend, or again once this one does; "
        "the frozen candidate is kept."
    ),
    # The validator's neutral door (VALIDATOR-01 VAL-D3): refused at once,
    # nothing queued, evaluated or counted against your window.
    "contract_not_served": (
        "This validator serves another construction contract than the one "
        "your candidate was compiled under. Update Carbon so its contract "
        "matches the validator's, or submit to a validator that serves yours; "
        "the frozen candidate is kept."
    ),
    "development_variant_not_served": (
        "The candidate names a development-only contract variant, which is "
        "never served to miners, and nothing was sent for evaluation. Compile "
        "it against the Challenge's published contract and submit again; the "
        "frozen candidate is kept."
    ),
    # The testnet development-ladder deployment (VALIDATOR-25). None is a
    # verdict on the recipe.
    "ladder_hotkey_not_listed": (
        "This validator is Carbon's development ladder, which serves only its "
        "listed rehearsal hotkeys, and nothing was evaluated. Point this "
        "Challenge's intake at the main validator under Set up your "
        "environment, then submit again; the frozen candidate is kept."
    ),
    "ladder_variant_not_accepted": (
        "The development ladder does not serve this level's variant, and "
        "nothing was evaluated. Choose a variant the ladder lists for its "
        "level, then submit again; the frozen candidate is kept."
    ),
    "ladder_level_not_accepted": (
        "The development ladder serves another level than the one this "
        "candidate uses, and nothing was evaluated. Submit it to the ladder "
        "deployment for its level; the frozen candidate is kept."
    ),
    "level4_not_served": (
        "This validator does not take Level 4 envelopes, and nothing was stored. "
        "Point this Challenge's intake at the development ladder that serves Level "
        "4, then submit again; the frozen candidate is kept."
    ),
    "level4_part_malformed": (
        "A Level 4 envelope part was malformed, and nothing was stored. Submit "
        "again: Carbon rebuilds the parts from the frozen envelope; the frozen "
        "candidate is kept."
    ),
    "level4_part_conflict": (
        "The validator holds other bytes for a part of this envelope, and nothing "
        "was replaced. Submit the candidate Carbon froze again; the frozen "
        "candidate is kept."
    ),
    "level4_parts_mismatch": (
        "An envelope part named another part count than its earlier parts, and "
        "nothing was stored. Submit the candidate Carbon froze again; the frozen "
        "candidate is kept."
    ),
    "level4_envelope_incomplete": (
        "Not every part of the Level 4 envelope had arrived, so nothing was "
        "evaluated or counted. Submit again: Carbon sends the missing parts first; "
        "the frozen candidate is kept."
    ),
    "level4_store_not_owner_only": (
        "The validator's Level 4 store is misconfigured, which is the validator's "
        "to fix, and nothing was stored. Try again later; the frozen candidate is "
        "kept."
    ),
    "hotkey_reserved_for_ladder": (
        "This hotkey is Carbon's development-ladder hotkey, which the main "
        "validator never scores, and nothing was evaluated. Point this "
        "Challenge's intake at the ladder under Set up your environment, then "
        "submit again; the frozen candidate is kept."
    ),
    "ladder_commitment_not_variant": (
        "The development ladder expects the variant's commitment, which binds "
        "the variant digest and the whole strategy, and nothing was evaluated. "
        "Carbon commits that form for you; commit again, then submit again; "
        "the frozen candidate is kept."
    ),
    "ladder_level_4_not_open": (
        "Level 4 is not open on the development ladder yet, and nothing was "
        "evaluated. The frozen candidate is kept."
    ),
    "contract_digest_malformed": (
        "The validator could not read the contract digest Carbon sent. Check "
        "that the intake address serves this Carbon version, then submit "
        "again; the frozen candidate is kept."
    ),
    "challenge_mismatch": (
        "The validator says the candidate names another Challenge than the "
        "contract it was sent under. Check the campaign's Challenge and the "
        "intake address, then submit again; the frozen candidate is kept."
    ),
    "malformed_submission": (
        "The validator could not read the submission's identity fields. Check "
        "that the intake address serves this Carbon version, then submit "
        "again; the frozen candidate is kept."
    ),
    "oversized_submission": (
        "The candidate's recipe is larger than this validator accepts. "
        "Nothing was evaluated; the frozen candidate is kept."
    ),
    "strategy_not_utf8": (
        "The validator could not read the recipe as UTF-8 text. Nothing was "
        "evaluated; the frozen candidate is kept. Report it: Carbon writes "
        "its recipes as UTF-8."
    ),
    "strategy_bom": (
        "The validator refused a recipe that starts with a byte-order mark. "
        "Nothing was evaluated; the frozen candidate is kept. Report it: "
        "Carbon never writes one."
    ),
    "strategy_nesting_too_deep": (
        "The candidate's recipe nests more deeply than this validator "
        "accepts. Nothing was evaluated; the frozen candidate is kept."
    ),
    "strategy_not_json": (
        "The validator could not read the recipe as JSON. Nothing was "
        "evaluated; the frozen candidate is kept. Report it: Carbon writes "
        "its recipes as JSON."
    ),
    "strategy_not_object": (
        "The validator refused a recipe that is not a JSON object. Nothing "
        "was evaluated; the frozen candidate is kept."
    ),
    "non_finite_value": (
        "The candidate's recipe holds NaN, Infinity or a number too large to "
        "be finite, which validators refuse. Nothing was evaluated; the "
        "frozen candidate is kept."
    ),
    "duplicate_key": (
        "The candidate's recipe repeats a key in one object, which validators "
        "refuse. Nothing was evaluated; the frozen candidate is kept."
    ),
    "integer_out_of_range": (
        "The candidate's recipe holds an integer outside the signed 64-bit "
        "range, which validators refuse. Nothing was evaluated; the frozen "
        "candidate is kept."
    ),
    "TRANSPORT_IDENTITY": (
        "The validator does not find your hotkey (or its own) registered on "
        "this subnet. Check your registration (carbon_onboarding_status), "
        "then submit again; the frozen candidate is kept."
    ),
    "TRANSPORT_STALE": (
        "The validator turned this request away before admitting it, even "
        "after Carbon sent it again a few times. This is on the validator's "
        "side, not your machine's clock. Submit again shortly; the request "
        "is rebuilt and signed afresh, and the frozen candidate is kept."
    ),
    "TRANSPORT_REPLAY": (
        "The validator had already received this exact request. Submit "
        "again; a new request is built and signed, and the frozen candidate "
        "is kept."
    ),
    "TRANSPORT_CONFLICT": (
        "The validator already has a request with this id from your hotkey, "
        "and this one differs from it, so it was not taken. Nothing was "
        "admitted or charged. Start a new submit; your earlier one stands."
    ),
    "TRANSPORT_CONTEXT": (
        "The validator serves another network, subnet or Challenge than the "
        "request names. Check this Challenge's validator intake address under "
        "Set up your environment, then submit again; the frozen candidate is "
        "kept."
    ),
    "TRANSPORT_MALFORMED": (
        "The validator did not read the request as a Carbon request. Check "
        "that the intake address serves this Carbon version, then submit "
        "again; the frozen candidate is kept."
    ),
    "TRANSPORT_RATE": (
        "Too many requests reached the validator from your hotkey at once. "
        "Wait a moment, then submit again; the frozen candidate is kept."
    ),
    "TRANSPORT_CAPACITY": (
        "The validator's receipt journal is full; that is on its side. Submit "
        "again later; the frozen candidate is kept."
    ),
    "TRANSPORT_STORE": (
        "The validator could not record the request; that is on its side. "
        "Nothing was admitted or charged. Submit again; the frozen candidate "
        "is kept."
    ),
    "AUTH_BAD_SIGNATURE": (
        "The validator could not verify the signature for your hotkey. Check "
        "that carbon-miner-signer runs for your registered hotkey, then "
        "submit again; the frozen candidate is kept."
    ),
    "AUTH_WRONG_RECEIVER": (
        "The request was signed for another validator than the one answering "
        "at the intake address. Check the address, then submit again; the "
        "frozen candidate is kept."
    ),
    "AUTH_STALE": (
        "The signature was more than 10 seconds old when the validator "
        "checked it. Check this machine's clock and that your signer answers "
        "promptly, then submit again; the frozen candidate is kept."
    ),
    "AUTH_REPLAY": (
        "The validator had already seen this signature. Submit again; the "
        "request is signed afresh, and the frozen candidate is kept."
    ),
    "AUTH_MALFORMED": (
        "The validator found the signature headers missing or malformed. "
        "Check that carbon-miner-signer is the signer running and that "
        "nothing between you and the intake changes requests, then submit "
        "again; the frozen candidate is kept."
    ),
    "AUTH_UNAVAILABLE": (
        "The validator cannot verify signatures right now; that is on its "
        "side. Submit again later; the frozen candidate is kept."
    ),
    # Attaching to a campaign (`standard_cli.attached`): which check failed.
    "runner_profile_unusable": (
        "Your runner profile could not be read, or it does not validate. "
        "Check the --configuration path, or write it again under Set up your "
        "environment."
    ),
    # carbon-mcp with --configuration naming no file (an update set the
    # profile aside): it serves setup instead (gate round 2b).
    "runner_profile_missing": (
        "No runner profile is at that path: an update sets it aside when its "
        "compute check no longer matches this install. Re-check compute "
        "(carbon_setup_recheck {confirm: true}, or Compute in the Control "
        "Center's setup), then review; the profile is written again."
    ),
    "campaign_not_found": (
        "No campaign of this profile has that id. List your campaigns "
        "(carbon_observe, or the Control Center) and name one by its "
        "32-character id."
    ),
    "campaign_manifest_differs": (
        "This campaign's frozen record was not launched under this profile, "
        "or differs from its own ledger. Nothing was changed. Attach with the "
        "profile that launched it."
    ),
    "campaign_revision_differs": (
        "This campaign was frozen under another Carbon revision than your "
        "profile accepts. Attach from the checkout and profile it was launched "
        "with, or launch a new campaign."
    ),
    "runtime_unavailable": (
        "This host cannot run the campaign's accepted worker images right "
        "now: Docker is not running, or an image is missing. Start Docker, or "
        "re-run the installer, then try again."
    ),
    "campaign_runtime_differs": (
        "This campaign was frozen with a runtime this host no longer "
        "composes. Launch a new campaign; this one stays readable."
    ),
    "remote_setup_unavailable": (
        "Your remote GPU setup does not match this campaign, or cannot be "
        "used. Check it under Set up your environment, Compute, then try again."
    ),
    "session_unavailable": (
        "This campaign has no prepared authenticated session yet. Resume the "
        "campaign once so it is prepared, then attach."
    ),
    "campaign_owner_changed": (
        "Your signer authenticates as another miner than the one this "
        "campaign was launched under. Attach with the hotkey and signer that "
        "launched it, or launch a new campaign; this one stays readable."
    ),
    "registration_check_failed": (
        "Your hotkey's registration could not be confirmed on the subnet. "
        "Check it is registered (carbon_onboarding status) and the chain is "
        "reachable, then try again."
    ),
    "miner_differs_from_campaign": (
        "The hotkey in your runner profile is not the one this campaign was "
        "launched with. Use that hotkey's profile, or launch a new campaign."
    ),
    "task_left_running": (
        "A research task was left RUNNING by an earlier session. Attach with "
        "--cleanup-only (carbon-mcp --configuration PROFILE --campaign ID "
        "--cleanup-only) to observe and cancel it, then reconcile the "
        "campaign (halt with action=reconcile)."
    ),
    "carbon_mcp_failed": (
        "Carbon MCP stopped unexpectedly. Start it again; if it keeps failing, "
        "open the Control Center to check your setup."
    ),
    "carbon_mcp_interrupted": "Interrupted. Start Carbon MCP again when you are ready.",
    # The operations table's own refusals at either door (`operations.perform`
    # and the bodies it admits). Until W1 the MCP door read a second table and
    # gave most codes here a generic step; `operations.REFUSAL_FIELDS` now
    # names only the field to correct.
    "closed_request_required": (
        "Send exactly the operation's arguments: every required field and "
        "only declared ones (its arguments schema lists them)."
    ),
    "research_profile_mismatch": (
        "Omit profile, or send the profile_id of the runner profile this "
        "server or Control Center was started with."
    ),
    "challenge_required": (
        "Send challenge and challenge_version as the Challenge list gives "
        "them (carbon_challenges_v1__list)."
    ),
    "challenge_unknown": (
        "Choose a Challenge from the Challenge list (carbon_challenges_v1__list)."
    ),
    "challenge_deferred": (
        "This Challenge is not open yet. Choose another from the Challenge "
        "list (carbon_challenges_v1__list)."
    ),
    "challenge_not_implemented": (
        "This Challenge is reserved, not implemented. Choose another from the "
        "Challenge list (carbon_challenges_v1__list)."
    ),
    "challenge_version_unsupported": (
        "Send the version the Challenge list gives for that Challenge "
        "(carbon_challenges_v1__list)."
    ),
    "challenge_has_no_toolbox": (
        "This Challenge has no toolbox to show. Choose a Challenge from the "
        "Challenge list (carbon_challenges_v1__list)."
    ),
    "gpu_scope_is_for_another_challenge": (
        "Your GPU practice was set up through a Challenge's own GPU path, "
        "which serves only that Challenge (one set up for any catalog "
        "Challenge serves every catalog Challenge). Launch that one, or set "
        "up compute again for this one (carbon_setup_compute)."
    ),
    "invalid_agent": (
        "Send graphite (Graphite, Carbon's research agent) or none (you or "
        "your own agent select); carbon-graphite and own-agent are accepted "
        "too."
    ),
    "invalid_idempotency_key": (
        "Send 16-80 letters, digits, - or _. On launch over MCP you may omit "
        "it and the server generates one."
    ),
    "research_launch_replay_conflict": (
        "This key already launched a different request. If your setup changed "
        "since (a profile rewrite changes what a launch carries), launch with a "
        "new key; otherwise send that request unchanged to replay it."
    ),
    "operation_replay_conflict": (
        "This key already names a different request. Send that request "
        "unchanged to replay it, or use a new key."
    ),
    "invalid_budget": (
        "Send only ceilings, elapsed_seconds or final_reserve, within their "
        "bounds (carbon_options lists them)."
    ),
    "research_review_changed": (
        "Your setup changed since the review you sent. Review again "
        "(carbon_setup_review) and send the review digest it gives."
    ),
    "invalid_feedback_mode": (
        "Send one of the feedback modes carbon_options lists, or omit it for FULL."
    ),
    "feedback_mode_not_offered_by_challenge": (
        "Send a feedback mode this Challenge offers (its description lists "
        "them), or omit it for FULL."
    ),
    "model_provider_required": (
        "Name the provider for this model or these settings (carbon_options "
        "lists them)."
    ),
    "unknown_model_provider": "Send a provider carbon_options lists.",
    "model_selection_refused": (
        "Send a model and settings within the provider's bounds "
        "(carbon_options lists them)."
    ),
    # The code keeps its historical name; the agent that calls a model for
    # a new launch is Graphite (OWNER-GRAPHITE-MINER-01).
    "model_selection_needs_the_autonomous_agent": (
        "A model is only for an agent that calls one: send agent=graphite, or "
        "omit the model fields."
    ),
    "model_provider_endpoint_not_configured": (
        "Configure this provider's endpoint under Set up your environment "
        "(carbon_setup_inference) first."
    ),
    "retired_grant_campaign": (
        "This campaign takes no new work. Observe or stop it, and launch a new one."
    ),
    "research_run_unavailable": (
        "Use the id your launch returned for one of your own campaigns."
    ),
    "campaign_journal_not_ready": (
        "The campaign is still being prepared. Call wait on it (it returns once "
        "preparation is done), then try again."
    ),
    "strategy_json_invalid": "Send the recipe as a JSON object.",
    "strategy_object_required": "Send the recipe as a JSON object.",
    "design_malformed": (
        "The recipe is not a design Carbon can check: send schema_version, "
        "challenge_id, backbone and parameters, with parameters an object."
    ),
    "design_refused": (
        "A choice in this recipe is refused for submission. Run check_design "
        "on it to see which, and change that choice."
    ),
    "design_excluded": (
        "A choice in this recipe is excluded from submission. Run "
        "check_design on it to see which, and choose another."
    ),
    "design_not_yet_rebuildable": (
        "The validator cannot rebuild a choice in this recipe yet. Run "
        "check_design on it to see which, and choose one it rebuilds."
    ),
    "design_needs_owner_decision": (
        "A choice in this recipe awaits an owner decision before it can be "
        "submitted. Run check_design on it to see which, and choose another "
        "for now."
    ),
    # The Challenge's compute budget (LAUNCHPAD-COMPUTE-BUDGET-STATUS-01). A
    # door's refusal carries its own step with the numbers; these are the
    # catalog's for the same codes.
    "over_compute_budget": (
        "This recipe's calculated cost is over the Challenge's compute "
        "budget. Make it cheaper (fewer steps, members or parameters), "
        "practise it, and freeze that recipe instead; carbon_budget_status "
        "shows the cost and the ceiling."
    ),
    "cost_unmeasurable": (
        "This recipe's cost cannot be calculated in the Challenge's budget "
        "unit, and a cost that cannot be checked is refused. Choose a recipe "
        "carbon_budget_status shows as Within budget."
    ),
    "compute_budget_malformed": (
        "This Challenge's compute budget declaration is malformed, a "
        "repository defect: nothing can be frozen or submitted under it until "
        "Carbon fixes it. Your practice results are kept."
    ),
    "strategy_names_another_challenge": (
        "Send a strategy whose challenge_id is the challenge you name."
    ),
    "bounded_hypothesis_required": (
        "Send hypothesis (and expected_effect, if given) as 1 to 2048 "
        "characters of text."
    ),
    "bounded_reason_required": "Send reason as 1 to 4096 characters of text.",
    "used_feedback_boolean_required": "Send used_feedback as true or false.",
    "invalid_research_control": "Send stop, pause or reconcile.",
    "note_kind_unknown": "Send hypothesis, plan, observation or reply.",
    "bounded_note_required": "Send 1 to 2000 characters of plain text.",
    "note_not_retained": (
        "The note could not be kept in the campaign's journal; nothing was "
        "written. Observe the campaign, then try again."
    ),
    "reply_to_unknown_message": (
        "Reply to a sequence the miner's messages listed (carbon_messages)."
    ),
    "reply_to_only_for_replies": "Send reply_to only with note_kind=reply.",
    "cursor_out_of_bounds": (
        "Send after as 0 or more: the last next_cursor, or 0 to read from the start."
    ),
    "limit_out_of_bounds": "Send 1 to 100, or omit it for 50.",
    "unknown_experiment": (
        "Send a practice run id from the campaign view's experiments, or omit "
        "it for the latest."
    ),
    "unknown_practice_case": (
        "Send a public PRACTICE case id from the campaign view's "
        "per_case.case_ids, or omit it for the first."
    ),
    "research_task_id_required": (
        "Send rtsk_ and 64 hex digits, from the run's start_research_task result."
    ),
    "run_output_unavailable": (
        "Send a finished run of this campaign; the run may still be going "
        "(get_research_result shows it)."
    ),
    "not_a_workspace_run": (
        "run_output reads run_python and run_julia runs; the campaign view "
        "shows practice trials (carbon_campaign_view)."
    ),
    # An MCP session's research attachment (`mcp_operations.Attachment`).
    "already_attached": (
        "This session already holds a campaign. Detach it "
        "(carbon_detach_campaign) first."
    ),
    "attachment_busy": (
        "Another attach or detach of this session is under way. Try again "
        "when it returns."
    ),
    "research_calls_in_flight": (
        "Research calls of this session are still running. Detach when they return."
    ),
    "attach_unavailable": (
        "The campaign must be one of yours, unfinished and not held by "
        "another operation or session, with your hotkey registered and your "
        "signer running. Observe it (carbon_observe) to see its state."
    ),
    # Graphite, the miner edition (OWNER-GRAPHITE-MINER-01): its launch, its
    # run, and the miner's library and plans.
    "autonomous_agent_replaced": (
        "Graphite replaced Carbon's autonomous agent for new launches. Launch "
        "with agent=graphite (carbon-graphite in setup) and choose RESEARCH, "
        "BUILD or FULL; campaigns launched earlier still run and replay as "
        "they were."
    ),
    "graphite_edition_unknown": (
        "This launch or campaign names a Graphite edition this Carbon does not "
        "have, so nothing was called. For a new launch, send graphite_edition "
        "as one carbon_options lists (graphite.editions), or omit it for v1. "
        "For a campaign, update Carbon (re-run the installer), then resume; "
        "or launch a new campaign."
    ),
    "graphite_not_offered_for_challenge": (
        "Graphite runs only on a Challenge with a registered research "
        "campaign. Choose such a Challenge (carbon_options lists where "
        "Graphite is offered), or launch with agent=none."
    ),
    "graphite_fields_need_the_graphite_agent": (
        "graphite_mode, graphite_edition, research_share, plan, hunt and "
        "limits are Graphite's: send agent=graphite, or leave them out."
    ),
    "graphite_mode_invalid": "Send graphite_mode as RESEARCH, BUILD or FULL, or omit it for FULL.",
    "graphite_field_not_used_by_mode": (
        "That field is not used by this graphite_mode: research_share is for "
        "FULL, plan for BUILD, and a hunt runs only in RESEARCH and FULL. "
        "Leave it out, or change the mode."
    ),
    "graphite_launch_invalid": (
        "This campaign's Graphite launch fields are not the ones this Carbon "
        "reads, so nothing was called. Update Carbon (re-run the installer) "
        "and launch again; the campaign itself cannot be repaired."
    ),
    "curation_not_found": (
        "The pins and bans this campaign was launched with are no longer in "
        "your library, so nothing was called. Launch again: the new campaign "
        "takes your pins and bans as they are now."
    ),
    "research_share_invalid": "Send research_share as a number from 0 to 1, or omit it for 0.10.",
    "graphite_limits_invalid": (
        "Send limits with only calls_per_epoch, trials_per_epoch and "
        "planner_calls, each a whole number from 1 to 100000, or omit them: "
        "your campaign ceilings still bind."
    ),
    "graphite_ceilings_required": (
        "Graphite calls a paid model, so its budget must cap both "
        "provider_attempts (model calls) and provider_nanodollars (model "
        "spend) as whole numbers. Launch again with budget.ceilings setting "
        "both; nothing was called. A campaign launched without them cannot "
        "run, so resuming it does not help. Each call holds up to its most "
        "possible cost until it is booked, and starts only while that much "
        "spend is left: set provider_nanodollars to more than one call's hold "
        "(Graphite's options show per_call_reservation_nanodollars and what "
        "the ceiling buys)."
    ),
    "hunt_query_invalid": (
        "Send hunt as {queries?, max_records?}: up to 8 queries of 1 to 6 "
        "terms each (letters, digits and -, starting with a letter or digit; "
        "not and, or or not), and max_records from 1 to 5000. Raw arXiv "
        "query syntax is not accepted."
    ),
    "research_share_too_small": (
        "Your research share cannot pay for one model call: each call reserves "
        "its most possible cost (the model's whole output and its whole input "
        "window unless you cap max_output_tokens or max_input_tokens in "
        "model_settings) before it is sent, so this research would send "
        "nothing. Raise your provider_nanodollars or provider_attempts "
        "ceiling, raise research_share, cap the model's output or input "
        "window, or launch BUILD."
    ),
    # LA-F8 (LAUNCHPAD-FINDINGS-F8-F9): the input window, before a launch
    # (the options' `input_window` advisory) and after a stop at it.
    "graphite_input_window_too_small": (
        "Graphite reads whole discovery documents, several in one turn, and "
        "Carbon admits a request only while it stays under max_input_tokens "
        "minus 4,096, counting one token for every byte added since the "
        "provider's last count. A Graphite launch that sets no "
        "max_input_tokens gets its model's published context less its output "
        "cap; where Carbon records no context, the historical 65,536, at "
        "which Graphite's first reading turns pass that bound. This applies "
        "when your window - that default, or the max_input_tokens you set - "
        "is 65,536 or less. Set model_settings.max_input_tokens higher, up to "
        "your model's published context less max_output_tokens (input_window "
        "lists both), or choose a model with a published context, before you "
        "launch. Each call is reserved at that window, so a larger one holds "
        "more of your provider_nanodollars ceiling per call, and a FULL "
        "launch's research share must hold one whole call."
    ),
    "compaction_failed": (
        "The agent stopped because it could not write a valid summary of its "
        "history to stay inside your model's input window; no history was "
        "silently dropped. Launch a new campaign with "
        "model_settings.max_input_tokens set higher, up to your model's "
        "published context less max_output_tokens (input_window lists both), "
        "or with a model that follows the summary instruction."
    ),
    "context_ceiling": (
        "The agent stopped because its next request could pass your model's "
        "input window as Carbon bounds it; no history was silently dropped. "
        "Launch a new campaign with model_settings.max_input_tokens set "
        "higher, up to your model's published context less max_output_tokens "
        "(input_window lists both). Each call is reserved at that window, so "
        "check your provider_nanodollars ceiling too."
    ),
    "too_many_pins": (
        "You pinned more cards than one plan can consider (64), and the "
        "Planner must consider each pin. Unpin some (carbon_library_unpin), "
        "or launch BUILD with a plan from your library, then launch again."
    ),
    # The typed stop S4 proposes to S1/S3 for a session the miner's own
    # ceiling ends (money, attempts, trials or time): Graphite's limits.
    "miner_ceiling_reached": (
        "The agent reached a ceiling you set - money, attempts, trials or "
        "time - so it stopped there; nothing past it was reserved or sent. "
        "Launch a new campaign with a larger ceiling to go further."
    ),
    # A practice the campaign's own time limit refused before it ran (gate2b:
    # it read as FAILED_INFRA, and the agent as a backend down).
    "time_limit_reached": (
        "The practice needed more time than the campaign's time limit had "
        "left, so it did not start; it is your own limit, not a failure, and "
        "nothing past it was reserved. Launch a new campaign with a larger "
        "budget.elapsed_seconds (or none), or leave more of the time for "
        "practice."
    ),
    "research_share_reached": (
        "The research stages used the share of your budget you set, so they "
        "stopped there and the build went on. Launch again with a larger "
        "research_share to research longer."
    ),
    # A FULL campaign, or a BUILD with no chosen plan, whose Planner's
    # replies were cut at the output cap (`driver.plan_cut_at_output_cap`):
    # its build is not run on no plan.
    "graphite_plan_output_cap": (
        "The Planner's replies were cut at the output cap before it wrote a "
        "plan, so the build was not run without one. Launch a new campaign "
        "with max output tokens (model_settings.max_output_tokens, the "
        "wizard's max output) set higher, up to your model's own maximum if "
        "you know it. Resuming this campaign does not help: it keeps the cap "
        "it was launched with."
    ),
    "plan_not_found": (
        "No plan in your library has that digest. List your plans "
        "(carbon_plan_list) and send one of their digests, or omit plan to "
        "have the Planner write one."
    ),
    "plan_invalid": (
        "The plan cites a card that is unknown or banned, leaves out a "
        "pinned card, or is for another Challenge. Read it (carbon_plan_get), "
        "correct it and save it (carbon_plan_edit), change your pins and "
        "bans, or launch it on its own Challenge."
    ),
    "plan_document_required": (
        "Send plan_document as a JSON object, as carbon_plan_get returns a plan."
    ),
    "literature_pack_missing": (
        "The shared card pack this Carbon ships is missing or differs from "
        "its pinned digest. Re-run the installer with --update, then launch "
        "or resume."
    ),
    "literature_fetch_failed": (
        "arXiv could not be reached, so the hunt ended where it was; that is "
        "not a verdict on any paper. The Planner went on with the cards you "
        "have. Hunt again in a later campaign."
    ),
    "library_unavailable": (
        "Your Graphite library could not be opened. Finish Set up your "
        "environment so your runner profile is written, then try again."
    ),
    "library_query_invalid": (
        "Send query as 1 to 200 characters of text, and challenge as the "
        "Challenge list gives it (carbon_challenges_v1__list)."
    ),
    "card_limit_out_of_bounds": "Send card_limit from 1 to 50, or omit it for 10.",
    "toolbox_include_invalid": (
        "Send include as catalog, families, or catalog,families for those lists in full, "
        "or omit it for the compact answer."
    ),
    "card_not_found": (
        "No card in the shared pack or your library has that id. Search for "
        "it (carbon_library_search) and send an id it returns."
    ),
    "card_banned": (
        "You banned this card, so it is not served or pinned. Lift the ban "
        "(carbon_library_unban) first if you want it back."
    ),
    "import_invalid": (
        "Send title as 1 to 300 characters and text as 1 to 20000 characters "
        "of plain text. PDF import is not offered yet: paste the text."
    ),
    # Construction levels (LAUNCHPAD-LEVELS-01 S2, S3). Each is refused
    # before anything is signed or sent.
    "level_not_registered": (
        "No current registered development variant serves that level (or "
        "arm) of this Challenge, or the one your campaign froze is no longer "
        "current. Read carbon_ladder for the levels and arms that have one; "
        "nothing was signed or sent."
    ),
    "level_not_served_by_target": (
        "Your target validator's intake does not list this level's variant "
        "in its served_contracts, so nothing was signed or sent. A level "
        "above 0 is DEVELOPMENT: submit it only to the development-ladder "
        "deployment that lists it. The frozen candidate is kept."
    ),
    "level_compile_not_served_by_target": (
        "Your target validator's intake does not list this level's variant "
        "digest in its served_contracts, so the level's compile was not run "
        "and nothing was practised or frozen. Point this Challenge's intake "
        "at the development-ladder deployment that serves the level (Set up "
        "your environment), then try again."
    ),
    "construction_level_invalid": (
        "Send construction_level as a whole number from 0 to 5, or omit it "
        "for Level 0. arm needs a construction_level."
    ),
    "construction_level_arm_invalid": (
        "Send arm as one of the arm names carbon_ladder lists for the level, "
        "or omit it for the level's own variant."
    ),
    "construction_variant_invalid": (
        "For the DEVELOPMENT Graphite standalone graph-v3 test, send the exact "
        "registered battery variant digest with agent graphite. Omit arm and "
        "any conflicting level hint. Omit construction_variant_digest to use "
        "the registered combined construction default."
    ),
    "construction_level_needs_own_selection": (
        "A campaign at a construction level is driven by you or your own MCP "
        "agent: launch it with agent none."
    ),
    "construction_level_not_offered_for_challenge": (
        "This Challenge's campaign does not compile at construction levels "
        "yet. Launch at Level 0 (omit construction_level)."
    ),
    "level_compile_unavailable": (
        "The level's compile could not run on this machine, and nothing was "
        "practised, frozen or sent. Check the Launchpad's Python environment "
        "(setup's checks) and try again."
    ),
    "level_strategy_refused": (
        "The recipe does not compile at the campaign's level: a widened value "
        "is outside the level's bounds, or the rest is refused by the base "
        "contract. Read carbon_ladder for the level's surfaces and bounds, "
        "fix the recipe and try again."
    ),
    "level4_directory_required": (
        "A Level 4 freeze needs level4_directory: the directory "
        "python -m carbon.level4.tooling lower wrote on this machine."
    ),
    "level4_directory_needs_level4": (
        "level4_directory is only for a campaign launched at construction "
        "level 4; omit it."
    ),
    "level4_size_bound_not_set": (
        "The Level 4 variant sets no document size bound yet (HUMAN_INPUT), "
        "so no Level 4 submission can be verified or frozen. The owners set "
        "it; nothing was frozen."
    ),
    "level4_submission_refused": (
        "The lowered Level 4 submission was refused when verified: a "
        "document, its name, the manifest or the allowlist pin. Lower it "
        "again with python -m carbon.level4.tooling lower and freeze again."
    ),
    "level4_submission_not_in_strategy": (
        "The strategy's Level 4 field must be the submission digest the "
        "lowering printed. Put it there and freeze again."
    ),
    "level4_interface_mismatch": (
        "The lowered submission was made for another interface than this "
        "recipe's. Lower it again with --interface set to the recipe's "
        "interface digest and freeze again."
    ),
    "level4_batch_mismatch": (
        "The lowered forward graph declares another batch than the recipe "
        "trains at. Lower it again with --batch set to the recipe's batch "
        "and freeze again."
    ),
    "level4_allowlist_mismatch": (
        "This checkout's Level 4 allowlist is not the one the level's variant "
        "pins. Update the Launchpad to the release that pins it."
    ),
    "level4_envelope_transport_unavailable": (
        "This Challenge's validator intake does not take Level 4 envelope "
        "parts, so nothing was signed or sent. Point the intake at the "
        "development ladder that serves Level 4 under Set up your environment, "
        "then submit again; the frozen candidate and its envelope are kept."
    ),
}
#: A code's step for one operation, where it differs from the code's own
#: (LAUNCHPAD-PRACTICE-RETRY-01): an interrupted practice is sent again in
#: one call; a freeze, submit or any other operation keeps the code's step.
#: Read by `refusal`, so a `last_refusal` and the catalog agree.
OPERATION_NEXT_ACTIONS = {
    ("operation_interrupted", "practice"): (
        "The practice stopped before it finished, most likely because the "
        "process running it exited. Send it again exactly as it was in one "
        "call: resume with retry_interrupted=true (carbon_resume {campaign, "
        "retry_interrupted: true}), or Retry practice in the Control Center. "
        "Reconcile first if the campaign asks for reconciliation."
    ),
}
#: The plain tail every code without its own entry gets (M1 E2E E9: "Read
#: the code" was not a next step a newcomer could take).
FALLBACK_ACTION = (
    "Your campaign and any frozen candidate are kept. Check the campaign's "
    "state (observe) and your setup, change what this names, then try again."
)


def next_action(code):
    """The next step for `code`: its `NEXT_ACTIONS` entry, or the code said
    in words followed by the fallback."""
    if code in NEXT_ACTIONS:
        return NEXT_ACTIONS[code]
    if type(code) is str and _CODE.fullmatch(code):
        return "Refused: " + code.replace("_", " ") + ". " + FALLBACK_ACTION
    return FALLBACK_ACTION


def provider_interruption_code(exc):
    """`model_provider_<outcome>` for a model-provider call that ended a run
    (`research_agent.ProviderCallFailed`, its typed outcome), else None; never
    the message (M1 E2E U24: the page said only campaign_interrupted)."""
    outcome = getattr(getattr(exc, "outcome", None), "value", None)
    if type(outcome) is not str or type(exc).__name__ != "ProviderCallFailed":
        return None
    code = "model_provider_" + outcome
    return code if code in NEXT_ACTIONS else None


#: A chain read's failure codes (`carbon.chain.models.FailureCode`) that are
#: infrastructure - the endpoint refused, dropped or timed out - and so a
#: retryable stop, never a refusal of the miner's work.
CHAIN_INFRA_FAILURES = frozenset(
    {
        "PROVIDER_RATE_LIMITED",
        "PROVIDER_UNAVAILABLE",
        "TRANSPORT_TIMEOUT",
        "TRANSPORT_FAILURE",
    }
)
#: Interruption codes that are infrastructure: their `last_refusal` says so
#: (`failed_infra`, `retryable`).
INFRA_CODES = frozenset({"chain_read_failed_infra"})


def chain_interruption_code(exc):
    """`chain_read_failed_infra` for a run or operation ended by a chain read
    that failed for infrastructure reasons - the `ChainFailure` itself, or
    one it caused - else None (12h S4: it was recorded as
    UNSUPPORTED_CAPABILITY)."""
    from carbon.chain.models import ChainFailure

    seen = 0
    while exc is not None and seen < 8:
        if isinstance(exc, ChainFailure):
            code = getattr(exc.code, "value", None)
            return "chain_read_failed_infra" if code in CHAIN_INFRA_FAILURES else None
        exc = exc.__cause__ or exc.__context__
        seen += 1
    return None


def exception_code(exc):
    """A typed failure's closed code (its `code`, or that code's `value`), or
    None. Never the message: a `Rejected`, an `OperationRefused`, a
    `SignerFailure` and the attach refusals carry one; a bare ValueError does
    not."""
    code = getattr(exc, "code", None)
    code = getattr(code, "value", code)
    return code if type(code) is str and _CODE.fullmatch(code) else None


#: The refusal catalog's schema (`catalog`).
CATALOG_SCHEMA = "carbon.launchpad.refusal-catalog.v1"


def catalog():
    """The closed table, as a door serves it (`GET /api/v1/refusals`), so a
    page renders the next action for any code it meets - a synchronous
    refusal's `{error}`, or a campaign's `last_refusal` - from this one
    source. A code the table does not name takes `fallback`."""
    return {
        "schema": CATALOG_SCHEMA,
        "next_actions": dict(NEXT_ACTIONS),
        # A code's step for one operation, where it differs: {code:
        # {operation: step}} (LAUNCHPAD-PRACTICE-RETRY-01).
        "operation_next_actions": {
            code: {operation: step}
            for (code, operation), step in OPERATION_NEXT_ACTIONS.items()
        },
        "fallback": FALLBACK_ACTION,
    }


def refusal(code, *, operation=None, kind="refused", at=None):
    """A `last_refusal` entry: closed code, next action, when, and which
    operation. An unrecognisable code is kept as `operation_refused` rather
    than echoed, so nothing free-form reaches the record."""
    if type(code) is not str or not _CODE.fullmatch(code):
        code = "operation_refused" if kind == "refused" else "campaign_interrupted"
    return {
        "code": code,
        "next_action": OPERATION_NEXT_ACTIONS.get((code, operation))
        or next_action(code),
        "at": round(time.time() if at is None else at, 3),
        "operation": operation if operation in OPERATIONS else None,
        "kind": kind if kind in ("refused", "interrupted", "paused") else "refused",
        # An infrastructure stop says so, and that trying again is the fix.
        **({"failed_infra": True, "retryable": True} if code in INFRA_CODES else {}),
    }


def read_refusal(stored):
    """A stored `last_refusal`, rechecked, or None. A record that does not
    parse into the closed shape is withheld rather than shown."""
    if stored is None:
        return None
    try:
        value = json.loads(stored)
        if type(value) is not dict or type(value.get("code")) is not str:
            return None
        entry = refusal(
            value["code"],
            operation=value.get("operation"),
            kind=value.get("kind", "refused"),
            at=float(value["at"]),
        )
    except (ValueError, TypeError, KeyError):
        return None
    return entry if entry["code"] == value["code"] else None


def recovery_actions(state, in_flight=None, *, resumable=True, retry_practice=False):
    """What gets a campaign moving again from `state`, as operations a door
    can call: `[{"action", "operation"}]`, empty when nothing is needed.

    `retry_practice`: the campaign's last practice was interrupted and its
    request is recorded (`RunnerAdapter.interrupted_practice`), so the first
    action is to send it again exactly as it was - resume with
    retry_interrupted=true (LAUNCHPAD-PRACTICE-RETRY-01). False leaves the
    actions exactly as before.

    `resumable` is False for a campaign nothing resumes - one launched under
    the retired grant, or on a retired Challenge - whose resume is always
    refused: it is offered only what can succeed (stop, reconcile).

    Reconcile is offered for INTERRUPTED and PAUSE_REQUESTED too, after
    resume, as the lead's W3 contract states (review repair): it never
    resends anything. On an INTERRUPTED campaign it checks again what is
    held and settles it as it stands. A PAUSE_REQUESTED whose holder has
    gone without settling it (its process died, and no supervisor has
    recovered it yet) is settled PAUSED; while a holder lives, Reconcile
    answers `campaign_busy` and changes nothing."""
    if retry_practice and resumable:
        return [
            {"action": "retry_interrupted", "operation": "resume"},
            *recovery_actions(state, in_flight, resumable=resumable),
        ]
    resume = [{"action": "resume", "operation": "resume"}] if resumable else []
    reconcile = {"action": "reconcile", "operation": "halt"}
    stop = {"action": "stop", "operation": "halt"}
    if state == "RECONCILIATION_REQUIRED":
        return [reconcile, stop]
    if state in ("INTERRUPTED", "PAUSE_REQUESTED"):
        return [*resume, reconcile, stop]
    if state == "PAUSED":
        return [*resume, stop]
    if state == "QUEUED" and in_flight is None:
        # Admitted and nothing carrying it out: resume dispatches it again.
        return [*resume, stop]
    return []


# ---- The queue, in the runner's own database.


def ensure_schema(db):
    """The queue table and the campaign columns this module reads. Additive:
    an older database gains them in place and loses nothing."""
    db.execute(
        "CREATE TABLE IF NOT EXISTS launchpad_dispatch (seq INTEGER PRIMARY KEY AUTOINCREMENT, principal TEXT NOT NULL, campaign TEXT NOT NULL, operation TEXT NOT NULL, params BLOB NOT NULL, config_digest TEXT NOT NULL, state TEXT NOT NULL, outcome TEXT, supervisor TEXT, created REAL NOT NULL, claimed REAL, finished REAL)"
    )
    columns = {r[1] for r in db.execute("PRAGMA table_info(launchpad_campaigns)")}
    # What a launch chose, so a supervisor in another process (or after a
    # restart) can carry it out exactly; and the campaign's last refusal.
    for column in ("launch_request", "last_refusal"):
        if column not in columns:
            db.execute(f"ALTER TABLE launchpad_campaigns ADD COLUMN {column} BLOB")
    # The interrupted practice a dispatch sends again (its first item's
    # `seq`), so the retries of one practice are counted and capped
    # (LAUNCHPAD-PRACTICE-RETRY-01). NULL for every other item.
    if "retry_of" not in {
        r[1] for r in db.execute("PRAGMA table_info(launchpad_dispatch)")
    }:
        db.execute("ALTER TABLE launchpad_dispatch ADD COLUMN retry_of INTEGER")


def enqueue(
    db,
    *,
    principal,
    campaign,
    operation,
    params,
    config_digest,
    state,
    supervisor=None,
    retry_of=None,
):
    """Record one admitted dispatch; returns its sequence number. A QUEUED
    item waits for a supervisor; a RUNNING one was started at once by
    `supervisor`, the process that records it. `retry_of` names the
    interrupted practice this one sends again (its first item's `seq`)."""
    if operation not in OPERATIONS or state not in (QUEUED, RUNNING):
        raise ValueError("closed dispatch required")
    if (state == RUNNING) != (supervisor is not None):
        raise ValueError("a running dispatch names its supervisor")
    if retry_of is not None and (operation != "practice" or type(retry_of) is not int):
        raise ValueError("only a practice is sent again")
    return db.execute(
        "INSERT INTO launchpad_dispatch (principal,campaign,operation,params,config_digest,state,supervisor,created,claimed,retry_of) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            principal,
            campaign,
            operation,
            json.dumps(params, sort_keys=True, separators=(",", ":")),
            config_digest,
            state,
            supervisor,
            time.time(),
            time.time() if state == RUNNING else None,
            retry_of,
        ),
    ).lastrowid


def claim(db, *, principal, supervisor):
    """Claim every queued item of `principal`, oldest first, for
    `supervisor`. Each item is claimed exactly once."""
    db.execute("BEGIN IMMEDIATE")
    rows = db.execute(
        "SELECT * FROM launchpad_dispatch WHERE principal=? AND state=? ORDER BY seq",
        (principal, QUEUED),
    ).fetchall()
    for row in rows:
        db.execute(
            "UPDATE launchpad_dispatch SET state=?,supervisor=?,claimed=? WHERE seq=? AND state=?",
            (RUNNING, supervisor, time.time(), row["seq"], QUEUED),
        )
    return [dict(r) for r in rows]


def finish(db, seq, outcome):
    db.execute(
        "UPDATE launchpad_dispatch SET state=?,outcome=?,finished=? WHERE seq=? AND state!=?",
        (DONE, outcome, time.time(), seq, DONE),
    )


def withdraw(db, seq):
    """Withdraw a QUEUED item no supervisor has claimed. True when withdrawn;
    False when one claimed it first (it is then that supervisor's)."""
    return (
        db.execute(
            "UPDATE launchpad_dispatch SET state=?,outcome=?,finished=? WHERE seq=? AND state=?",
            (DONE, "withdrawn", time.time(), seq, QUEUED),
        ).rowcount
        == 1
    )


def interrupted_runs(db, *, principal, campaign):
    """How many of the campaign's runs a dead supervisor left unfinished."""
    return db.execute(
        "SELECT COUNT(*) FROM launchpad_dispatch WHERE principal=? AND campaign=? AND operation='run' AND outcome='interrupted'",
        (principal, campaign),
    ).fetchone()[0]


def latest(db, *, principal, campaign):
    """The newest item ever admitted for `campaign`, done or not, or None."""
    row = db.execute(
        "SELECT * FROM launchpad_dispatch WHERE principal=? AND campaign=? ORDER BY seq DESC LIMIT 1",
        (principal, campaign),
    ).fetchone()
    return dict(row) if row is not None else None


def practice_retries(db, *, principal, original):
    """How many times the practice first admitted as item `original` was
    sent again, on its own or by its miner (LAUNCHPAD-PRACTICE-RETRY-01)."""
    return db.execute(
        "SELECT COUNT(*) FROM launchpad_dispatch WHERE principal=? AND retry_of=?",
        (principal, original),
    ).fetchone()[0]


def active(db, *, principal, campaign):
    """The newest item admitted for `campaign` and not yet done, or None."""
    row = db.execute(
        "SELECT * FROM launchpad_dispatch WHERE principal=? AND campaign=? AND state!=? ORDER BY seq DESC LIMIT 1",
        (principal, campaign, DONE),
    ).fetchone()
    return dict(row) if row is not None else None


def queued(db, *, principal):
    return (
        db.execute(
            "SELECT 1 FROM launchpad_dispatch WHERE principal=? AND state=? LIMIT 1",
            (principal, QUEUED),
        ).fetchone()
        is not None
    )


def orphaned(db, *, principal, supervisor):
    """RUNNING items another supervisor claimed. Seen by the lock holder,
    their supervisor is gone: they are interrupted, never replayed."""
    rows = db.execute(
        "SELECT * FROM launchpad_dispatch WHERE principal=? AND state=? AND (supervisor IS NULL OR supervisor!=?)",
        (principal, RUNNING, supervisor),
    ).fetchall()
    for row in rows:
        finish(db, row["seq"], "interrupted")
    return [dict(r) for r in rows]


# ---- The lock: one supervisor per runner database and principal.


def lock_directory(database, principal):
    """Where the supervisor lock for `principal`'s campaigns in `database`
    lives: beside the database, one directory per principal."""
    from carbon.development_session.profile import canonical, digest

    return Path(database).parent / (
        ".supervisor-" + digest(canonical([str(principal)]))[7:23]
    )


def presence_directory(database, principal):
    """Where a running Control Center's presence lock lives: beside the
    supervisor lock. Held for the Control Center's whole life, so a detached
    supervisor knows to hand over to it."""
    return lock_directory(database, principal) / "control-center"


class SupervisorLock:
    """The supervisor's OS lock, held for as long as this process supervises."""

    def __init__(self, directory):
        self.directory = Path(directory)
        self.stack = None

    @property
    def held(self):
        return self.stack is not None

    def try_acquire(self, wait=0.0):
        """Take the lock, trying for up to `wait` seconds. True when held."""
        from scripts.dev.miner_launchpad.controller import owner_lock

        if self.stack is not None:
            return True
        deadline = time.monotonic() + wait
        while True:
            stack = contextlib.ExitStack()
            try:
                stack.enter_context(owner_lock(self.directory))
            except RuntimeError:
                stack.close()
                if time.monotonic() >= deadline:
                    return False
                time.sleep(0.05)
                continue
            self.stack = stack
            return True

    def release(self):
        stack, self.stack = self.stack, None
        if stack is not None:
            stack.close()


def supervisor_alive(directory):
    """Whether some process holds the supervisor lock now. Probes by taking
    it for an instant; a supervisor that meets the probe retries."""
    from scripts.dev.miner_launchpad.controller import owner_lock

    try:
        with owner_lock(Path(directory)):
            return False
    except RuntimeError:
        return True


def repository_root():
    return Path(__file__).resolve().parents[3]


def spawn_detached(configuration):
    """Start a detached supervisor for the runner profile at `configuration`.

    A new session, so it outlives the client that started it; its own
    standard streams, so a client's stdio protocol is never written to. What
    it does is recorded in the campaigns themselves (their ledger, journal,
    interruptions and `last_refusal`), never in an output stream.
    """
    import subprocess

    root = repository_root()
    environment = dict(os.environ)
    environment["PYTHONPATH"] = os.pathsep.join(
        [str(root), *filter(None, [environment.get("PYTHONPATH")])]
    )
    options = {}
    if os.name == "nt":
        options["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
    else:
        options["start_new_session"] = True
    # A fixed module of this checkout and the profile path; no shell.
    subprocess.Popen(
        [
            sys.executable,
            "-m",
            "scripts.dev.miner_launchpad.supervisor",
            "--configuration",
            str(Path(configuration)),
        ],
        cwd=root,
        env=environment,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        **options,
    )


class Supervisor:
    """The loop in whichever process supervises a host's campaigns.

    `tick` is one pass: take the lock if it is free (recovering what a dead
    supervisor left, once per acquisition), then start every queued item.
    The Control Center runs `start` (a daemon thread, until closed); a
    detached supervisor runs `run_until_idle`.

    The handover: a Control Center's `tick` also holds its presence lock; a
    detached supervisor's `tick` that finds it held starts nothing more and
    hands over (`RunnerAdapter.hand_over`), releasing the lock once nothing of
    its own is working. The Control Center's next `tick` takes the lock,
    recovers, and resumes what was paused for it (`RunnerAdapter.take_over`).
    """

    def __init__(
        self,
        host,
        *,
        poll=POLL_SECONDS,
        idle_exit=IDLE_EXIT_SECONDS,
        acquire_wait=ACQUIRE_SECONDS,
    ):
        self.host = host
        self.lock = SupervisorLock(lock_directory(host.database, host.principal))
        self.presence_directory = presence_directory(host.database, host.principal)
        #: The Control Center's presence (SUPERVISOR only), held while it runs.
        self.presence = (
            SupervisorLock(self.presence_directory) if host.role == SUPERVISOR else None
        )
        self.poll, self.idle_exit, self.acquire_wait = poll, idle_exit, acquire_wait
        self.wakeup = threading.Event()
        self.stopping = threading.Event()
        self.thread = None
        self.tick_lock = threading.Lock()
        #: DETACHED: a Control Center is running and this supervisor is
        #: handing over to it; `handed_over` once it released the lock to it.
        self.handing_over = False
        self.handed_over = False

    @property
    def held(self):
        return self.lock.held

    def control_center_running(self):
        """Whether a Control Center for this runner holds its presence lock.
        Probed by taking it for an instant; a Control Center that meets the
        probe takes it on its next pass."""
        return supervisor_alive(self.presence_directory)

    def acquire(self, wait=0.0):
        """Hold the lock; on taking it, recover what an earlier holder left.

        A detached supervisor that takes it with no Control Center running
        leaves what was paused to hand over to one paused, and says why
        (D4)."""
        if self.lock.held:
            return True
        if not self.lock.try_acquire(wait):
            return False
        # A failed recovery never takes the lock down; the campaign it could
        # not settle is settled by the next one, or by its miner.
        with contextlib.suppress(Exception):
            self.host.recover(redispatch=True)
        if self.presence is None:
            with contextlib.suppress(Exception):
                if not self.control_center_running():
                    self.host.release_handover_pauses()
        return True

    def tick(self, wait=0.0):
        """Start every queued item, if this process holds (or takes) the lock.

        A detached supervisor that finds a Control Center running starts
        nothing: it hands over, and answers False. A Control Center holding
        the lock resumes, on each pass, what was paused to hand over to it
        once the process that paused it is gone (`RunnerAdapter.take_over`)."""
        with self.tick_lock:
            if self.presence is not None:
                with contextlib.suppress(Exception):
                    self.presence.try_acquire()
            elif self.host.role == DETACHED:
                if self.control_center_running():
                    if self.lock.held:
                        self.handing_over = True
                        if self.host.hand_over():
                            self.lock.release()
                            self.handed_over = True
                    return False
                if self.handing_over:
                    # The Control Center closed before it took over: what was
                    # paused for it stays paused, as closing it pauses (D4).
                    self.handing_over = False
                    with contextlib.suppress(Exception):
                        self.host.release_handover_pauses()
            if not self.acquire(wait):
                return False
            if self.presence is not None:
                with contextlib.suppress(Exception):
                    self.host.take_over()
            with self.host.db() as db:
                items = claim(
                    db, principal=self.host.principal, supervisor=self.host.token
                )
            for item in items:
                self.host.start_item(item)
            return True

    def wake(self):
        self.wakeup.set()

    def start(self):
        """Supervise on a daemon thread until `stop` (the Control Center)."""
        if self.thread is not None:
            return

        def loop():
            while not self.stopping.is_set():
                # A bad pass never ends supervision.
                with contextlib.suppress(Exception):
                    self.tick()
                self.wakeup.wait(self.poll)
                self.wakeup.clear()

        self.thread = threading.Thread(
            target=loop, name="carbon-campaign-supervisor", daemon=True
        )
        self.thread.start()

    def idle(self):
        """No queued item and no campaign thread here still working.

        A run parked at its campaign's checkpoint while the campaign is
        paused (`RunnerAdapter.busy_threads`) does not count: it waits for a
        resume that a new run carries out anywhere, so exiting loses nothing.
        Before this, one paused autonomous campaign kept a detached
        supervisor alive for as long as it stayed paused."""
        with self.host.db() as db:
            waiting = queued(db, principal=self.host.principal)
        return not waiting and not self.host.busy_threads()

    def run_until_idle(self, clock=time.monotonic):
        """A detached supervisor's life: take the lock, work, and exit once
        idle for `idle_exit` seconds, or once it has handed over to a
        Control Center. Returns False when it never held the lock (another
        supervisor, or a running Control Center, carries the work out)."""
        if not self.tick(self.acquire_wait):
            return self.handed_over
        idle_since = None
        while not self.stopping.is_set():
            with contextlib.suppress(Exception):
                self.tick()
            if self.handed_over:
                return True
            if self.handing_over or not self.idle():
                idle_since = None
            else:
                idle_since = clock() if idle_since is None else idle_since
                if clock() - idle_since >= self.idle_exit and self._retire():
                    return True
            self.wakeup.wait(self.poll)
            self.wakeup.clear()
        return True

    def _retire(self):
        """Release the lock, then look once more: work queued in between is
        taken back (or left to whoever took the lock, or to a Control Center
        now running). True when retired."""
        self.lock.release()
        with contextlib.suppress(Exception):
            if (
                not self.idle()
                and not self.control_center_running()
                and self.acquire(self.acquire_wait)
            ):
                return False
        return True

    def stop(self):
        self.stopping.set()
        self.wake()
        if self.thread is not None and self.thread is not threading.current_thread():
            self.thread.join(timeout=5)

    def release(self):
        """Release the lock, then the presence: a detached supervisor that
        sees the presence go hands nothing over any more."""
        self.lock.release()
        if self.presence is not None:
            self.presence.release()


def main(argv=None):
    """`python -m scripts.dev.miner_launchpad.supervisor --configuration P`:
    supervise the campaigns of the runner profile P until idle."""
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("--configuration", type=Path, required=True)
    parser.add_argument(
        "--idle-exit-seconds",
        type=float,
        default=IDLE_EXIT_SECONDS,
        help="How long to stay with nothing to do before exiting (0.1-3600).",
    )
    args = parser.parse_args(argv)
    if not 0.1 <= args.idle_exit_seconds <= 3600:
        parser.error("--idle-exit-seconds is between 0.1 and 3600")
    from scripts.dev.miner_launchpad.runner import RunnerAdapter

    try:
        host = RunnerAdapter.for_profile(args.configuration, role=DETACHED)
    except Exception:  # noqa: BLE001 - an unusable profile supervises nothing
        return 2
    host.supervisor.idle_exit = args.idle_exit_seconds
    stopping = host.supervisor.stopping

    def stop(*_):
        stopping.set()
        host.supervisor.wake()

    for name in ("SIGTERM", "SIGINT", "SIGHUP"):
        if hasattr(signal, name):
            with contextlib.suppress(ValueError, OSError):
                signal.signal(getattr(signal, name), stop)
    try:
        host.supervisor.run_until_idle()
    finally:
        host.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
