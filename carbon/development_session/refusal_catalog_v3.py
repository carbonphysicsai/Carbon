"""Authoritative SN116 Carbon-JAX v3 / v3.2 Refusal & Gate Failure Action Catalog.

Standard-library only (safe to import in door HTTP receivers, Control Center,
`direct_submission.py`, `submit_v3_mainnet.py`, and `carbon.jax_exam_v3.cli`).

Every entry provides:
  - layer: pipeline stage where the code occurs
  - fault: MINER_FIX_REQUIRED | TRANSIENT_SAFE_TO_RETRY | VALIDATOR_INFRA_NOT_CHARGED | INFORMATIONAL
  - quota_impact: whether daily exam allowance or submission fee is consumed
  - what_failed: plain-English diagnosis of the exact check that triggered
  - how_to_fix: concrete, actionable CLI or JAX code fix
"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class RefusalGuideEntry:
    code: str
    layer: str
    fault: str
    quota_impact: str
    what_failed: str
    how_to_fix: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


def _e(
    code: str,
    layer: str,
    fault: str,
    quota_impact: str,
    what_failed: str,
    how_to_fix: str,
) -> tuple[str, RefusalGuideEntry]:
    return (
        code,
        RefusalGuideEntry(
            code=code,
            layer=layer,
            fault=fault,
            quota_impact=quota_impact,
            what_failed=what_failed,
            how_to_fix=how_to_fix,
        ),
    )


_NO_CHARGE = "0 exam tries consumed; no fee lost (unspent burn/credit stays reusable)."
_COUNTED = "Counts as 1 official graded exam attempt."
_INFRA = (
    "0 exam tries consumed; validator fault (never charged, auto-retried or credited)."
)

# Smooth replacements for all 25 Smooth-Jaxpr disallowed primitives
_DISALLOWED_OP_FIXES: dict[str, tuple[str, str]] = {
    "clamp": (
        "Graph uses piecewise clamping (`jnp.clip`, `jnp.maximum`, or `jnp.minimum`), which breaks C^1 differentiability.",
        "Replace `jnp.maximum(x, lo)` with `lo + jax.nn.softplus(beta * (x - lo)) / beta`, and two-sided `jnp.clip(x, lo, hi)` with `lo + 0.5 * (hi - lo) * (1.0 + jnp.tanh((x - mid) / half_span))`.",
    ),
    "clamp_integer": (
        "Graph clamps integer indices dynamically inside the traced JAX function.",
        "Keep array indexing static (Python integer slices) and blend discrete tables smoothly with `jax.nn.softmax` weights.",
    ),
    "cmp_select_n": (
        "Graph branches with `jnp.where`, `jax.lax.select`, or piecewise `relu`/`leaky_relu`.",
        "Replace `jnp.where(x > c, a, b)` with smooth gating `w = jax.nn.sigmoid(k * (x - c)); w * a + (1.0 - w) * b`, and replace `jax.nn.relu` with `jax.nn.silu` or `jax.nn.softplus`.",
    ),
    "cmp_select": (
        "Graph branches with `jnp.where` or `jax.lax.select`.",
        "Replace `jnp.where(x > c, a, b)` with `w = jax.nn.sigmoid(k * (x - c)); w * a + (1.0 - w) * b`.",
    ),
    "cmp_cond": (
        "Graph uses `jax.lax.cond` or `jax.lax.switch` data-dependent control flow.",
        "Compute both smooth branches and blend continuously via `jax.nn.sigmoid` or `jax.nn.softmax`.",
    ),
    "cmp_cast": (
        "Graph casts a boolean comparison (`(x > 0).astype(jnp.float64)`) into a step function.",
        "Replace hard indicator step `(x > c).astype(...)` with `jax.nn.sigmoid(k * (x - c))`.",
    ),
    "convert_element_type": (
        "Graph casts continuous floating-point intermediates to integers/booleans or mismatched precision.",
        "Keep all arrays in the exam's native floating dtype (`float64` on Cold-Plate/Actuator/Motor/RB 2.3, `float32` on RB 2.2); read discrete inputs from `x_disc` (`ComponentSpec`) or smooth `softmax` basis weights.",
    ),
    "bitcast_convert_type": (
        "Graph performs a low-level bitcast on tensor values.",
        "Remove bitcasts and use standard smooth floating-point arithmetic (`jnp.tanh`, `jax.nn.silu`, `jax.nn.softplus`).",
    ),
    "round": (
        "Graph calls `jnp.round` / `jnp.rint` (zero gradient almost everywhere, discontinuous jumps).",
        "For discrete parameters (e.g. topology/alloy index), replace rounding with smooth radial weights `w = jax.nn.softmax(-6.0 * (x - grid)**2)`.",
    ),
    "floor": (
        "Graph calls `jnp.floor` or integer floor-division `//` on traced floats (discontinuous step).",
        "Remove `jnp.floor` / `//` on traced floats; use smooth Fourier features `jnp.sin`/`jnp.cos` for periodic wrapping instead of modulo/floor.",
    ),
    "ceil": (
        "Graph calls `jnp.ceil` on traced floats (discontinuous step).",
        "Replace `jnp.ceil` with smooth continuous scaling or `jax.nn.softplus`.",
    ),
    "trunc": (
        "Graph calls `jnp.trunc` / `jnp.fix` on traced floats.",
        "Remove truncation and keep continuous floating-point representations.",
    ),
    "sign": (
        "Graph calls `jnp.sign(x)` (discontinuous jump at `x = 0` with zero gradient elsewhere).",
        "Replace `jnp.sign(x)` with smooth `jnp.tanh(k * x)` or `x / jnp.sqrt(x * x + 1e-8)`.",
    ),
    "argmax": (
        "Graph calls `jnp.argmax` (piecewise-constant index selection).",
        "Replace `jnp.argmax(scores)` with `w = jax.nn.softmax(beta * scores)` and weighted inner product `w @ values`.",
    ),
    "argmin": (
        "Graph calls `jnp.argmin` (piecewise-constant index selection).",
        "Replace `jnp.argmin(costs)` with `w = jax.nn.softmax(-beta * costs)` and `w @ values`, or smooth min `-jax.scipy.special.logsumexp(-beta * costs) / beta`.",
    ),
    "argsort": (
        "Graph calls `jnp.argsort` inside the forward/step pass.",
        "Remove sorting ops; enforce ordered outputs (like modal frequencies `f1 < f2 < f3 < f4`) structurally via cumulative `jax.nn.softplus` increments `f1 + jnp.cumsum(jax.nn.softplus(df))`.",
    ),
    "sort": (
        "Graph calls `jnp.sort` inside the forward/step pass (non-smooth at ties).",
        "Enforce ordering structurally using positive `jax.nn.softplus` increments (`y_next = y_prev + jax.nn.softplus(delta)`) instead of sorting.",
    ),
    "top_k": (
        "Graph calls `jax.lax.top_k` (piecewise k-max selection).",
        "Replace `top_k` with smooth `logsumexp` pooling or `jax.nn.softmax` attention.",
    ),
    "searchsorted": (
        "Graph calls `jnp.searchsorted` / `jnp.interp` piecewise table lookup.",
        "Replace piecewise table interpolation with a smooth basis expansion (RBFs, Chebyshev polynomials, MLP, or rational Padé layer) parameterized in `params['physics']`.",
    ),
    "and": (
        "Graph uses boolean/bitwise `and` on traced values.",
        "Replace logical `a & b` gating with smooth product `jax.nn.sigmoid(...) * jax.nn.sigmoid(...)`.",
    ),
    "or": (
        "Graph uses boolean/bitwise `or` on traced values.",
        "Replace logical `a | b` gating with smooth `1.0 - (1.0 - g1) * (1.0 - g2)`.",
    ),
    "xor": (
        "Graph uses boolean/bitwise `xor` on traced values.",
        "Replace boolean logic with smooth continuous feature interactions.",
    ),
    "shift_left": (
        "Graph uses integer bit-shift `<<` on traced arrays.",
        "Use floating-point power-of-two multiplication instead of bit shifts.",
    ),
    "shift_right_arithmetic": (
        "Graph uses arithmetic right bit-shift `>>` on traced arrays.",
        "Use floating-point scaling instead of integer bit shifts.",
    ),
    "shift_right_logical": (
        "Graph uses logical right bit-shift on traced arrays.",
        "Use floating-point scaling instead of integer bit shifts.",
    ),
}

CATALOG: dict[str, RefusalGuideEntry] = dict(
    [
        # =====================================================================
        # 1. CLIENT SETUP, DOOR DISCOVERY & VERSION LIFECYCLE
        # =====================================================================
        _e(
            "challenge_not_implemented",
            "intake_and_setup",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Your local Carbon miner client predates this Challenge version (`_REGISTERED_POOL` marks it `RESERVED`).",
            "Update your client from `main`: run `./scripts/install_miner.sh --update --network finney` (Control Center) or `git pull origin main` (CLI).",
        ),
        _e(
            "campaign_interface_unserved",
            "intake_and_setup",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Your local Carbon client does not yet have the updated registry / unit labels for this v3 version.",
            "Pull the latest `main` release (`./scripts/install_miner.sh --update --network finney` or `git pull origin main`) and re-run setup/submit.",
        ),
        _e(
            "version_closed",
            "intake_and_setup",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "This Challenge version is closed to new submissions (HTTP 410) because a newer version of the Challenge is now live.",
            "Check `SN116_CARBON_JAX_V3_UPGRADE.md` or `scripts/dev/miner_launchpad/published_endpoints.json` for the active version (e.g. `1.1` or `1.12`) and export/submit against the active version.",
        ),
        _e(
            "construction_contract_not_served",
            "intake_and_setup",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "The `contract_digest` in your exported `recipe.json` does not match the `served_contracts` on the target validator door.",
            "Pull latest `main`, re-export your envelope with `python3 -B scripts/dev/export_submission_envelope_v3.py --challenge <ID> --version <VER> --kit <KIT> --out-dir <DIR>`, and ensure `--door` matches that exact Challenge version.",
        ),
        _e(
            "construction_intake_challenge_mismatch",
            "intake_and_setup",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "You sent a recipe for one Challenge/version to a validator door serving a different Challenge/version.",
            "Let `scripts/submit_v3_mainnet.py` resolve the door automatically from `published_endpoints.json` (omit `--door`), or verify `--door` matches `--challenge` and `--version`.",
        ),
        _e(
            "construction_intake_chain_mismatch",
            "intake_and_setup",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Network/subnet mismatch between your client (`testnet` vs `finney`) and the validator door (`finney`, `netuid 116`).",
            "Set `CARBON_CHAIN_NETWORK=finney` (and pass `--network finney` to `submit_v3_mainnet.py` and `finney` to `carbon-miner-signer`).",
        ),
        _e(
            "intake_receiver_mismatch",
            "intake_and_setup",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "The `--receiver` SS58 hotkey passed by your client does not match the hotkey reported by the door's `/carbon/v1/construction/intake`.",
            "Omit `--receiver` so `submit_v3_mainnet.py` reads the pinned receiver hotkey from `published_endpoints.json`, or pull latest `main`.",
        ),
        _e(
            "construction_intake_contract_mismatch",
            "intake_and_setup",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Door public discovery metadata schema/tools differed from what your client expected.",
            "Update your client (`git pull origin main`) and verify you are pointing at the base HTTPS door URL (e.g. `https://rb-2-2.carbonphysics.ai`, without trailing path).",
        ),
        _e(
            "construction_intake_url_invalid",
            "intake_and_setup",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "The door URL is malformed or uses plaintext HTTP on a non-loopback host.",
            "Use the official `https://*.carbonphysics.ai` URL from `published_endpoints.json`.",
        ),
        _e(
            "construction_intake_wrong_schema",
            "intake_and_setup",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "The endpoint did not return a `carbon.construction.intake-public.v1` JSON document.",
            "Check that the door URL has no extra path suffix and that Cloudflare/network proxy is reachable (`curl -fsSL <DOOR>/carbon/v1/construction/intake`).",
        ),
        _e(
            "door_updating",
            "intake_and_setup",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "The validator door is briefly draining in-flight builds for a hotfix/version update (HTTP 503 `updating`).",
            "Wait `retry_after_s` (~1–3 minutes) and re-run your submit command; nothing was charged or recorded.",
        ),
        _e(
            "intake_busy",
            "intake_and_setup",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "The door hit its concurrent HTTP connection cap before reading your request (HTTP 503).",
            "`submit_v3_mainnet.py` retries automatically with backoff; if it persists, wait 30–60 seconds and re-submit.",
        ),
        _e(
            "capacity",
            "intake_and_setup",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "The door's active in-flight build queue is temporarily at capacity (HTTP 503).",
            "Wait 30–60 seconds for warm A6000 builds (`~5–10 s` each) to drain and retry.",
        ),
        _e(
            "rate",
            "intake_and_setup",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "Pre-admission HTTP 429 rate-limit triggered by rapid polling or parallel chunk requests.",
            "Avoid running multiple parallel submitters from the same IP/hotkey; the client automatically backs off and retries.",
        ),
        _e(
            "TRANSPORT_STALE",
            "intake_and_setup",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "Concurrent signed requests arrived out of nonce/timestamp order.",
            "Safe to retry immediately (avoid running two processes signing with the same hotkey simultaneously).",
        ),
        _e(
            "construction_request_deadline",
            "intake_and_setup",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "HTTP admission or retry loop exceeded the local client timeout before admission completed.",
            "Check network connectivity to the door and re-run `submit_v3_mainnet.py` (any finalized unspent fee burn is automatically reused).",
        ),
        _e(
            "direct_provider_owner_set_aside",
            "intake_and_setup",
            "VALIDATOR_INFRA_NOT_CHARGED",
            _INFRA,
            "Validator door code changed across an earlier upgrade before your hotkey's campaign state was migrated.",
            "Under Carbon-JAX v3.1 (`v3_pack_and_contract_pinned`), validator doors auto-carry all v3 miner ledgers across code deploys. Retry after the door upgrade completes or ping ops in Discord if locked.",
        ),
        # =====================================================================
        # 2. GRAPH STAGING, QUOTAS & DUPLICATE CHECKS
        # =====================================================================
        _e(
            "construction_source_reference_mismatch",
            "staging_and_quota",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Staged Level-4 graph manifest or chunk SHA-256 did not match `recipe.json` (often caused by stale local workspace state or an outdated pre-hotfix door).",
            "Keep your persistent `--state-dir` (`~/.carbon/v3-submit` or `~/.carbon/launchpad`) so `staged-graphs.json` retains your prior manifest digest for compare-and-swap replacement. If you wiped `--state-dir` or switched machines, pass `--expected-manifest-digest sha256:...` (the SHA-256 of your previously staged `submission/manifest.json`) to `scripts/submit_v3_mainnet.py`.",
        ),
        _e(
            "REFERENCE_MISMATCH",
            "staging_and_quota",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Uploaded Level-4 graph chunk digest or manifest JSON did not match the declared SHA-256.",
            "Re-export your kit envelope cleanly via `export_submission_envelope_v3.py` and re-run `submit_v3_mainnet.py` keeping your persistent `--state-dir`.",
        ),
        _e(
            "REFERENCE_NOT_FOUND",
            "staging_and_quota",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Recipe submission referenced a `submission_digest` whose Level-4 graph documents were not staged on this door yet.",
            "Use `scripts/submit_v3_mainnet.py --kit <KIT_DIR>` which stages all Level-4 graph documents (`[1/3]`) automatically before calling `construction_submit` (`[2/3]`).",
        ),
        _e(
            "construction_recipe_graph_workspace_missing",
            "staging_and_quota",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Your hotkey's workspace on this door does not hold the Level-4 graph your recipe names yet: its manifest, or a document the manifest names, is missing (usual on the first submit of a new graph to a door).",
            "Nothing to do with `scripts/submit_v3_mainnet.py`: when its first check meets this code it stages the graph (free) and checks again, and only then reaches the fee step. `--preflight-only` stages nothing, so a new graph shows this code there: run without it, or stage first with the Control Center's stage button.",
        ),
        _e(
            "construction_recipe_graph_digest_mismatch",
            "staging_and_quota",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Your hotkey's workspace on this door holds a different (older) graph than the one your recipe names, or `source-envelope.json` and `recipe.json['source']['submission_digest']` disagree.",
            "`scripts/submit_v3_mainnet.py` replaces an older staged graph by compare-and-swap and checks again by itself: keep your `--state-dir` (or pass `--expected-manifest-digest sha256:...`) so it can name the older manifest. If the local files disagree, re-export both together via `scripts/dev/export_submission_envelope_v3.py` (or pass `--kit` directly to `submit_v3_mainnet.py`).",
        ),
        _e(
            "level4_submission_refused",
            "staging_and_quota",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Staged Level-4 graph manifest or document names failed schema validation (`forward` / `init_state` / `step`).",
            "Do not hand-edit `source-envelope.json` or `submission/*.json`; export them via `carbon.jax_exam_v3.cli build-and-verify-kit` or `export_submission_envelope_v3.py`.",
        ),
        _e(
            "same_recipe_already_submitted",
            "staging_and_quota",
            "INFORMATIONAL",
            _NO_CHARGE,
            "This exact `recipe_digest` (identical graph + hyperparameters) was already graded for your hotkey on the current exam pack.",
            "No fee was charged and your previous outcome was returned. Modify your architecture or `CONFIG` in `recipe_v3.py` before re-submitting.",
        ),
        _e(
            "hotkey_submission_waiting",
            "staging_and_quota",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "Your hotkey already has an active submission building or grading on this door.",
            "Wait for your in-flight submission to finish (`~10–30 s` on warm A6000 lanes) before sending the next submission.",
        ),
        _e(
            "coldkey_submission_waiting",
            "staging_and_quota",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "Another hotkey under the same coldkey/allowance group currently has a submission in flight on this door.",
            "Wait for the active submission from your coldkey group to finish before submitting the next candidate.",
        ),
        _e(
            "epoch_limit_reached",
            "staging_and_quota",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "Per-epoch counted grade cap triggered (disabled on v3.1.1 doors where `enforce_epoch_limit: false` allows continuous iteration up to 100/day with 1 in-flight submission).",
            "Wait until `retry.next_utc` / `retry.next_block` if active on a door, or update against active v3.1.1 doors (`100/day`, no 72-min epoch wait).",
        ),
        _e(
            "exam_daily_allowance_reached",
            "staging_and_quota",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "Your allowance group used all 100 daily slots (counted official exam grades + candidate-side failed builds) for the current 24-hour rolling window on this Challenge.",
            "Use `python3 -B -m carbon.jax_exam_v3.cli preflight` locally while iterating, and submit again at `retry.next_utc` / `retry.next_block`.",
        ),
        _e(
            "allowance_group_unmapped",
            "staging_and_quota",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "Newly registered hotkey/coldkey has not yet appeared in the validator's on-chain metagraph/funder snapshot.",
            "Ensure your hotkey is registered on SN116 (`netuid 116`, `finney`) and wait ~1–2 metagraph sync cycles (~5–10 min), then retry.",
        ),
        _e(
            "allowance_group_unresolved",
            "staging_and_quota",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "Validator could not yet resolve your hotkey's coldkey allowance group from the current chain block.",
            "Confirm your `--hotkey` is registered on `finney` `netuid 116` and retry in a few minutes.",
        ),
        _e(
            "submission_terms_not_accepted",
            "staging_and_quota",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Local machine has not recorded acceptance of `carbon-submission-terms-v1`.",
            "Accept submission terms once in Control Center (`./scripts/install_miner.sh --network finney`) or via `carbon.development_session.submission_terms`.",
        ),
        # =====================================================================
        # 3. SUBMISSION FEES & EXTERNAL SIGNER (`carbon-miner-signer`)
        # =====================================================================
        _e(
            "fee_poster_required",
            "fee_and_signer",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "The door requires an SN116 submission fee burn, and no `ExternalSigner` (`carbon-miner-signer`) or unspent burn extrinsic was available.",
            "Start `carbon-miner-signer --wallet <WALLET> --hotkey <HOTKEY> --enable-fee-burns finney` in Terminal 1 before running `submit_v3_mainnet.py`.",
        ),
        _e(
            "fee_required",
            "fee_and_signer",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Submission request omitted `fee_extrinsic` / `fee_credit_id` on a fee-armed mainnet door.",
            "Submit via `scripts/submit_v3_mainnet.py` or Control Center with `carbon-miner-signer --enable-fee-burns finney` running (it performs 0-TAO preflight first, then attaches the fee automatically).",
        ),
        _e(
            "fee_already_spent",
            "fee_and_signer",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "The supplied `fee_extrinsic` was already consumed by an earlier admitted submission.",
            "Re-run `submit_v3_mainnet.py` so `construction_preflight` automatically applies an available retry credit or obtains a fresh burn.",
        ),
        _e(
            "fee_payment_reused",
            "fee_and_signer",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "That fee extrinsic or credit ID has already been redeemed for a prior submission.",
            "Run `submit_v3_mainnet.py` without hardcoding an old extrinsic so it runs `construction_preflight` and posts a fresh fee only if needed.",
        ),
        _e(
            "fee_credit_already_spent",
            "fee_and_signer",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "The specified `fee_credit_id` was already redeemed.",
            "Re-run `submit_v3_mainnet.py`; `construction_preflight` automatically checks for any remaining `CREDIT_AVAILABLE` or `unspent_extrinsics`.",
        ),
        _e(
            "fee_credit_not_found",
            "fee_and_signer",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "The specified `fee_credit_id` does not exist for your hotkey on this door.",
            "Do not pass a manual credit ID across different Challenge doors; let `construction_preflight` auto-discover valid credits for that door.",
        ),
        _e(
            "fee_amount_insufficient",
            "fee_and_signer",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "The on-chain alpha/TAO burn amount in the extrinsic is smaller than the door's `fee.amount_rao`.",
            "Ensure your wallet holds enough balance for the door's `amount_rao` (`curl -fsSL <DOOR>/carbon/v1/construction/intake` -> `fee.amount_rao`) plus transaction fee.",
        ),
        _e(
            "fee_burn_tx_fee_over_ceiling",
            "fee_and_signer",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Chain transaction fee exceeded your signer's configured `--limit-price-rao` ceiling.",
            "Wait for normal Finney block congestion or raise `--limit-price-rao` on `carbon-miner-signer`.",
        ),
        _e(
            "fee_burn_not_found",
            "fee_and_signer",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "The validator's finalized-block fee indexer has not yet observed that extrinsic ID.",
            "Wait 1–2 finalized Finney blocks (~15–25 seconds) and re-run `submit_v3_mainnet.py`; your unspent burn will be picked up automatically without burning twice.",
        ),
        _e(
            "fee_not_finalized",
            "fee_and_signer",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "Your fee burn block is included on Finney but not yet finalized.",
            "Wait ~12–24 seconds for Grandpa finalization and retry `submit_v3_mainnet.py` (it reuses your unspent extrinsic automatically).",
        ),
        _e(
            "gamma_spend_pending",
            "fee_and_signer",
            "TRANSIENT_SAFE_TO_RETRY",
            "This attempt costs nothing new: no payment was sent and 0 exam tries consumed. Your EARLIER Gamma spend is not lost: once it settles, your next run finds it and uses it for this submit.",
            "A Gamma fee spend from your hotkey was sent, or may have been, and is not settled yet (or its local record in `~/.carbon/gamma-spends` cannot be read), so the client pays nothing new on any door until it is: the spend counts at every door of the service, so paying again could pay twice.",
            "Wait about a minute and re-run the same `submit_v3_mainnet.py` command: the earlier spend is found by its own identity and used for this submit at no extra cost, so nothing is paid twice. Do not delete `~/.carbon/gamma-spends`, and do not pay a TAO burn for the same submit by hand.",
        ),
        _e(
            "gamma_spend_not_available",
            "fee_and_signer",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "You asked for the Gamma fee rail (`--rail gamma`) but it cannot be used now: this door does not offer or accept it, SN116 Gamma is not live on chain, your hotkey's Gamma deposit is below 2.25 Gamma, or your signer was not started with `--enable-gamma-spends finney`. Nothing was sent.",
            "Top up with `scripts/topup_gamma.py`, or start `carbon-miner-signer` with `--enable-gamma-spends finney`, then re-run; or re-run without `--rail gamma` (the default `auto` pays the 0.0125 TAO burn instead, until block 9,829,320: about 15:00 UTC, 10:00 AM EST, on 29 Dec 2026, when the TAO burn rail ends and Gamma is the only way to pay).",
        ),
        _e(
            "gamma_deposit_required",
            "fee_and_signer",
            "MINER_FIX_REQUIRED",
            "0 exam tries consumed; nothing was paid or burned.",
            "SN116 is Gamma only: the TAO burn rail ended at block 9,829,320 (about 15:00 UTC, 10:00 AM EST, on 29 Dec 2026). A submission costs 2.25 Gamma from your hotkey's Gamma deposit, and your deposit is below that. The door (or your client, before it sent anything) refused before any payment, so no TAO was burned and no Gamma was spent.",
            "Top up your hotkey: `python3 scripts/topup_gamma.py --hotkey-address <your hotkey address> --from-tao <TAO> --min-gamma-out <GAMMA>` is a dry run that sends nothing; add `--execute` with your coldkey `--wallet` to send (22.5 Gamma covers 10 submissions). Start `carbon-miner-signer --wallet <WALLET> --hotkey <HOTKEY> --enable-gamma-spends finney` (add `--max-daily-gamma <GAMMA>` for unattended runs), then re-run `submit_v3_mainnet.py`. If your client is older than this release, run `git pull origin main` first. The steps are in `docs/MINING.md`.",
        ),
        _e(
            "tao_burn_rail_retired",
            "fee_and_signer",
            "MINER_FIX_REQUIRED",
            "0 exam tries consumed; nothing was signed or burned.",
            "The 0.0125 TAO burn rail ended at block 9,829,320 (about 15:00 UTC, 10:00 AM EST, on 29 Dec 2026): SN116 is Gamma only. You asked for `--rail tao`, or the TAO burn you sent came too late to be accepted as a fee. A burn that finalized at or before that block and is still unspent stays valid, and your client uses it automatically.",
            "Re-run without `--rail tao` (the default `auto` pays 2.25 Gamma) or with `--rail gamma`. If your hotkey holds less than 2.25 Gamma, top it up with `scripts/topup_gamma.py` and start `carbon-miner-signer` with `--enable-gamma-spends finney` (see `gamma_deposit_required` above and `docs/MINING.md`). If your client is older than this release, run `git pull origin main` first.",
        ),
        _e(
            "fee_extrinsic_expired",
            "fee_and_signer",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "The burn extrinsic block is older than the door's `max_lookback_blocks` window.",
            "Re-run `submit_v3_mainnet.py` so `FeePoster` creates a current-window burn extrinsic.",
        ),
        _e(
            "fee_before_policy_min_block",
            "fee_and_signer",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "The burn extrinsic occurred before this door version's `min_block` activation height.",
            "Allow `submit_v3_mainnet.py` to post a new burn on or after `fee.min_block`.",
        ),
        _e(
            "fee_hotkey_mismatch",
            "fee_and_signer",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "The fee burn remark on-chain was signed for a different hotkey than the `--hotkey` submitting the recipe.",
            "Make sure `carbon-miner-signer --hotkey <NAME>` and `submit_v3_mainnet.py --hotkey <SS58>` refer to the exact same hotkey.",
        ),
        _e(
            "fee_challenge_mismatch",
            "fee_and_signer",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "The fee burn remark was tagged for a different `challenge_id` than this door serves.",
            "Fee burns bind to `(hotkey, receiver, netuid, challenge_id)`; use that extrinsic on its matching Challenge door or let `submit_v3_mainnet.py` burn for the current Challenge.",
        ),
        _e(
            "fee_verifier_unavailable",
            "fee_and_signer",
            "VALIDATOR_INFRA_NOT_CHARGED",
            _INFRA,
            "Validator door's Finney chain-RPC fee verifier is temporarily catching up.",
            "Wait 30–60 seconds and retry; any finalized burn you already made remains unspent and will be auto-reused.",
        ),
        # =====================================================================
        # 4. RECIPE STRUCTURE, TRAINING CONFIG & RESOURCE BUDGETS (`v3_*`)
        # =====================================================================
        _e(
            "v3_recipe_not_found",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Kit directory does not contain `recipe_v3.py` (or lowered Level-4 graph JSONs).",
            "Place your pure-JAX model in `<kit>/recipe_v3.py` (start by copying the challenge's template kit under `kits/*-template-*`).",
        ),
        _e(
            "v3_recipe_missing_entrypoint",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "`recipe_v3.py` is missing required functions for this exam kind.",
            "`ComponentSpec` (RB, Motor) requires `init(key, kit)` and `forward(params, x_cont, x_disc, kit)`. `StateSpaceSpec` (Cold-Plate, Actuator) requires `init(key, kit)`, `init_state(params, theta, obs_0, kit)`, and `step(params, z_t, u_t, theta, kit)`.",
        ),
        _e(
            "v3_recipe_load_failed",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Python raised an exception or syntax/import error while loading `recipe_v3.py`.",
            "Run `python3 -B -m carbon.jax_exam_v3.cli preflight --spec-dir kits --challenge <ID> --version <VER> --kit <KIT>` locally to see the exact traceback.",
        ),
        _e(
            "v3_recipe_malformed",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Recipe JSON or `CONFIG` object is not a valid dictionary matching `carbon.construction-recipe.v1`.",
            "Keep `CONFIG` in `recipe_v3.py` as a plain dict of JSON scalars (`steps`, `learning_rate`, `batch_size`, etc.) and re-export with `export_submission_envelope_v3.py`.",
        ),
        _e(
            "v3_kind_mismatch",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Submitted a `ComponentSpec` (`forward`) recipe to a `StateSpaceSpec` (`init_state` + `step`) exam, or vice versa.",
            "Check `exam_v3.json['kind']`: use `forward` for `component` (`RB 2.2/2.3`, `Motor 1.11/1.12/1.13`) and `init_state` + `step` for `state_space` (`Cold-Plate 1.0/1.1/1.2`, `Actuator 1.0/1.1/2.0`).",
        ),
        _e(
            "v3_params_structure_invalid",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "`init(key, kit)` did not return a two-branch dict `{'physics': {...}, 'trust': {...}}` of floating-point JAX arrays matching the exam's `dtype`.",
            "Ensure `init` returns `{'physics': {...}, 'trust': {...}}` where every leaf array has `dtype=jnp.float64` (Cold-Plate/Actuator/Motor/RB 2.3) or `jnp.float32` (RB 2.2 only) and non-empty leaves.",
        ),
        _e(
            "v3_shape_mismatch",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Function return tuple length or output tensor shapes do not match `exam_v3.json` (or `d_z` exceeds `d_z_max`).",
            "Write UNBATCHED single-case functions: `ComponentSpec.forward` -> `(y_pred[n_outputs], log_sigma[n_trust])`; `StateSpaceSpec.init_state` -> `z_0[d_z]` with `1 <= d_z <= d_z_max` (`24` on Cold-Plate 1.2/1.1, `32` on Actuator 2.0, `64` on 1.1/1.0) and `step` -> `(z_next[d_z], y_t[d_y], log_sigma_t[d_y])`.",
        ),
        _e(
            "v3_max_nodes_exceeded",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Lowered Level-4 Jaxpr equation/node count exceeds `exam_v3.json['max_nodes']` (`800` on v3.2 Cold-Plate 1.2, Actuator 2.0, RB 2.3 & Doors 5–8; `900` on Motor 1.13; `1000` on Cold-Plate 1.1 & Actuator 1.1; `1200` on Motor 1.12).",
            "Avoid unrolling deep Python loops or fine-grid finite-difference stencils inside `step`/`forward`; use vectorized matrix/einsum ops and compact latent operators (`<= 4` substeps).",
        ),
        _e(
            "v3_node_budget_exceeded",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Lowered Level-4 Jaxpr graph exceeded the exam's maximum node budget.",
            "Vectorize per-channel Python `for` loops into single `jnp.einsum` / `@` / `jnp.stack` tensor operations to cut Jaxpr node count by 5x–20x.",
        ),
        _e(
            "v3_param_budget_exceeded",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Total bytes across `params['physics']` + `params['trust']` exceeded `param_budget_bytes` (`131,072 B` = 16,384 `float64` params on Actuator/Motor, 32,768 `float32` params on RB; `262,144 B` on Cold-Plate).",
            "Reduce hidden layer widths or use low-rank factorized weights (`W = U @ V`), and check `Budgets: params=...` in `cli preflight`.",
        ),
        _e(
            "v3_float_const_budget_exceeded",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Inline constant floating-point arrays and multi-element literals exceeded `exam_v3.json['float_const_bytes_max']` (`1,024 B` on v3.2 Cold-Plate 1.2, Actuator 2.0, RB 2.3, Motor 1.13 & Doors 5–8; `8,192 B` on v3.1 RB 2.2 & Motor 1.12) charged at the exam's native float precision (`8 B`/element on `float64` exams; `4 B`/element on `float32` RB 2.2), summed across all graphs in the submission.",
            "Put trainable weights in `init(key, kit)` (`params['physics']`, where `131,072–262,144 B` is provided), read published basis tensors from `kit[...]` (`0 B`), and vectorize repeated `jax.nn.softplus`/`silu` calls so scalar subgraph literals stay minimal.",
        ),
        _e(
            "v3_disallowed_fp16_const",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "On a v3.2 hardened exam (`forbid_sub32_float_consts: true`), an inline literal, closure constant, or lowered Level-4 graph constant used sub-32-bit `float16` or `bfloat16` precision.",
            "Remove `jnp.float16` / `jnp.bfloat16` inline constants (no quantized weight smuggling); store all learnable parameters in `params['physics']` in the exam's native floating precision (`jnp.float64`).",
        ),
        _e(
            "v3_disallowed_2d_float_const",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "On a v3.2 hardened exam (`forbid_sub32_float_consts: true`), an inline floating-point constant tensor had rank `ndim >= 2` (2D+ pre-baked matrix smuggled outside `params['physics']`).",
            "Move all 2D+ matrices into trainable `params['physics']` initialized in `init(key, kit)` or read published basis matrices from `kit[...]`.",
        ),
        _e(
            "v3_oob_nonfinite",
            "smooth_jaxpr_and_trust",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "On deterministic out-of-box KKT probes (`±15%` outside `bounds`, clamped only to physical `oob_positivity_floors`), `y_pred`, `log_sigma`, or `jax.value_and_grad` emitted `NaN` or `Inf`.",
            "Guard all square roots, logarithms, fractional powers, and denominators smoothly across OOB excursions (e.g. `jnp.sqrt(x * x + 1e-8)`, `floor + jax.nn.softplus(x - floor)`, `1.0 / (floor + jax.nn.softplus(denom - floor))`).",
        ),
        _e(
            "v3_non_float_const_budget_exceeded",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Inline integer/index constant arrays baked into the Jaxpr exceeded `256 B`.",
            "Replace large integer index lookup tables with contiguous slices (`z_t[5:21]`) or dense matrix multiplications.",
        ),
        _e(
            "v3_kit_budget_exceeded",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "`kit_tensors` byte size exceeded `4,096 B`.",
            "Use the official unmodified `exam_v3.json` `kit_tensors` shipped in `kits/`.",
        ),
        _e(
            "v3_linalg_dim_exceeded",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "In-graph linear-algebra primitive (`triangular_solve`, `lu`, `qr`, `eigh`, `svd`) matrix dimension exceeded the closed bound.",
            "Keep any in-graph linear-algebra matrix dimension `<= 32x32` (`LINALG_DIM_MAX = 32`) or parameterize explicit factors in `params['physics']`.",
        ),
        _e(
            "v3_scan_length_exceeded",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "An internal `jax.lax.scan` loop length exceeded `SCAN_LENGTH_MAX = 64`.",
            "Keep sub-stepping concise (`2–4` RK4/semi-implicit steps) rather than scanning over hundreds of micro-steps.",
        ),
        _e(
            "v3_unknown_config_key",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "`CONFIG` in `recipe_v3.py` contains an unrecognized hyperparameter key.",
            "Use only supported `CONFIG` keys: `trainer`, `steps`, `learning_rate`, `polish_lbfgs_steps`, `train_fraction`, `n_members`, `optimizer`, `weight_decay`, `min_lr_ratio`, `batch_size`, `seed`.",
        ),
        _e(
            "v3_invalid_steps",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "`CONFIG['steps']` is non-integer, `<= 0`, or above the trainer's step ceiling.",
            "Set `CONFIG['steps']` to an integer in `[64, 4000]` (typically `300–1500` on warm A6000 build lanes).",
        ),
        _e(
            "v3_invalid_learning_rate",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "`CONFIG['learning_rate']` is outside the valid positive range.",
            "Set `learning_rate` in `[1e-5, 0.25]` (typically `2e-3` to `5e-3` with `adamw`).",
        ),
        _e(
            "v3_invalid_lbfgs_steps",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "`CONFIG['polish_lbfgs_steps']` is negative or exceeds the L-BFGS polish cap.",
            "Set `polish_lbfgs_steps` to an integer in `[0, 200]` (e.g. `30–60`).",
        ),
        _e(
            "v3_invalid_batch_size",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "`CONFIG['batch_size']` is `<= 0` or larger than the training split.",
            "Set `batch_size` to a positive integer `>= 1` (e.g. `64`, `128`, or full-batch `204`/`244` for 240–288 public train rows).",
        ),
        _e(
            "v3_invalid_n_members",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "`CONFIG['n_members']` ensemble count is outside `[1, 3]`.",
            "Set `n_members` to an integer in `[1, 3]` (default `1`; note `n_members * param_bytes <= param_bytes_max`).",
        ),
        _e(
            "v3_invalid_optimizer",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "`CONFIG['optimizer']` names an unsupported optimizer.",
            "Use `'adamw'`, `'adam'`, or `'lion'` in `CONFIG['optimizer']`.",
        ),
        _e(
            "v3_invalid_weight_decay",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "`CONFIG['weight_decay']` is negative or out of bounds.",
            "Set `weight_decay` in `[0.0, 0.1]` (e.g. `1e-4` to `5e-4`).",
        ),
        _e(
            "v3_invalid_min_lr_ratio",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "`CONFIG['min_lr_ratio']` cosine schedule floor is outside `(0.0, 1.0]`.",
            "Set `min_lr_ratio` between `0.001` and `1.0` (e.g. `0.01` or `0.02`).",
        ),
        _e(
            "v3_invalid_seed",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "`CONFIG['seed']` is not a valid non-negative integer.",
            "Use an integer `seed >= 0` (e.g. `0` or `42`).",
        ),
        _e(
            "v3_train_fraction_mismatch",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "`train_fraction` in `recipe.json` differs from `CONFIG['train_fraction']` or is outside `(0.0, 0.85]`.",
            "Keep `train_fraction: 0.85` consistent across `CONFIG` and re-export `recipe.json` with `export_submission_envelope_v3.py`.",
        ),
        _e(
            "v3_insufficient_calibration_rows",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "`train_fraction` left fewer than `32` held-out out-of-fold rows (`MIN_CALIBRATION_ROWS = 32`) or exceeded `0.85`.",
            "Set `CONFIG['train_fraction'] = 0.85` (leaves `36–43` calibration rows on 240–288 row datasets).",
        ),
        _e(
            "v3_zero_param_movement",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "After Phase-1 training on the validator, `params['physics']` L2 displacement `||theta_final - theta_init||_2` was `<= 1e-6` or non-finite (`NaN`/`Inf` gradient/loss divergence during training).",
            "Ensure `y_pred` depends differentiably on `params['physics']`, avoid zero-initializing both layers of a product (`W1=0, W2=0` -> saddle with zero grad!), and ensure `steps >= 100`.",
        ),
        _e(
            "v3_forward_latency_exceeded",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "The server timed the warm compiled single-case `forward` (or `step`) call and even its best run was over the exam's forward limit: `latency_cpu_ms` (`latency_budget_ms` on policy exams) in the kit's `exam_v3.json`. As of 24 Dec 2026 that is `2.5 ms` on the open exams and `5.0 ms` on `qdd-active-notch-thermal-simplex-policy` `1.1`.",
            "The server takes the median of the timed calls in each of up to 3 runs and passes the build on the first run at or under the limit. It times on its own machine, which can be slower than yours, so leave headroom below the limit. Compare `fwd_median_ms` with the limit in `python3 -B -m carbon.jax_exam_v3.cli preflight` (one local run), then reduce unrolled substeps or matrix widths.",
        ),
        _e(
            "v3_grad_latency_exceeded",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Warm compiled `jax.value_and_grad` pass exceeded the reverse-mode gradient latency ceiling.",
            "Simplify deep recurrent chains in `step` (e.g. `<= 4` RK4 substeps) so reverse-mode AD stays fast for downstream hardware co-design.",
        ),
        _e(
            "v3_jit_compile_timeout",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "XLA `jax.jit` compilation exceeded the compile wall-clock timeout (usually from Python `for` loops unrolling thousands of Jaxpr nodes).",
            "Vectorize Python loops with `jnp.einsum`/`vmap` so Jaxpr stays under `max_nodes` (`<= 1000–1200` nodes compiles in `< 2 s`).",
        ),
        _e(
            "v3_build_wall_timeout",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Total remote build + training + audit exceeded the build lane wall-clock limit.",
            "Reduce `steps` / `polish_lbfgs_steps` or graph node count so full A6000 training completes within `5–30 s`.",
        ),
        _e(
            "v3_build_memory_exceeded",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Build/training exceeded worker memory ceiling.",
            "Lower `batch_size` (e.g. `64` or `128`) and avoid forming huge intermediate `(N, T, H, H)` tensors.",
        ),
        # =====================================================================
        # 5. SMOOTH-JAXPR, C^1 DIFFERENTIABILITY & SELF-TRUST ISOLATION
        # =====================================================================
        *[
            _e(
                f"v3_disallowed_op_{op}",
                "smooth_jaxpr_and_trust",
                "MINER_FIX_REQUIRED",
                _NO_CHARGE,
                what,
                fix,
            )
            for op, (what, fix) in sorted(_DISALLOWED_OP_FIXES.items())
        ],
        _e(
            "v3_graph_op_not_allowlisted",
            "smooth_jaxpr_and_trust",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Lowered Level-4 graph contains a JAX primitive outside allowlist v8 (e.g. `custom_jvp`, host callbacks, RNG outside `init`, or exotic special functions).",
            "Build `forward` / `init_state` / `step` exclusively from standard smooth JAX math (`+`, `-`, `*`, `/`, `@`, `einsum`, `tanh`, `sigmoid`, `softplus`, `silu`, `exp`, `log`, `sqrt`, `sin`, `cos`, `concatenate`, `stack`, `reshape`).",
        ),
        _e(
            "v3_c1_taylor_failed",
            "smooth_jaxpr_and_trust",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Numerical 2nd-order Taylor remainder check (`||f(x + h*v) - f(x) - h * J(x)v|| / h^2`) detected a non-C^1 kink or extreme curvature spike.",
            "Common culprits: 1) `jnp.abs(x)` -> replace with `jnp.sqrt(x*x + 1e-8)`; 2) `jnp.sqrt(u)` near `u=0` -> add `+ 1e-8` inside `sqrt`; 3) ultra-sharp `sigmoid(1000 * x)` -> keep gate slopes moderate (`k <= 15`).",
        ),
        _e(
            "v3_grad_zero",
            "smooth_jaxpr_and_trust",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "One or more continuous input columns (`x_cont`, `theta`, `obs_0`, or `u_t`) had identically zero Jacobian sensitivity (`zero_grad_coords != []`).",
            "Run `cli preflight` to see `zero_coords=[...]` and ensure every continuous design/control input column participates in `y_pred` (never slice off or ignore an input column!).",
        ),
        _e(
            "v3_grad_nonfinite",
            "smooth_jaxpr_and_trust",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Forward output or Jacobian/gradient produced `NaN` or `Inf` on legal domain probes.",
            "Guard divisions (`x / (jax.nn.softplus(d) + 1e-6)`), square roots (`jnp.sqrt(u*u + 1e-8)`), logs (`jnp.log(jax.nn.softplus(u) + 1e-6)`), and exponentials (`jnp.exp(10.0 * jnp.tanh(z / 10.0))`).",
        ),
        _e(
            "v3_nonfinite_output",
            "smooth_jaxpr_and_trust",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Training loss/parameters diverged to `NaN`/`Inf`, or the trained model emitted `NaN`/`Inf` predictions or `sigma` during evaluation.",
            "Bound recurrent state transitions (`z_next = 0.9 * z + 0.1 * jnp.tanh(...)`), guard denominators (`jax.nn.softplus(d) + 1e-6`), and clamp smooth `log_sigma` arguments via `8.0 * jnp.tanh(raw_ls / 8.0)` so OOD inputs cannot overflow.",
        ),
        _e(
            "v3_grad_probe_failed",
            "smooth_jaxpr_and_trust",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Differentiability probe failed during Jacobian / directional derivative evaluation across the input box.",
            "Test `cli preflight` locally and eliminate unguarded `0/0`, `sqrt(0)`, `x**p` (`0 < p < 1` at `x=0`), or exploding recurrent states over the 50-step rollout.",
        ),
        _e(
            "v3_trust_leaks_to_physics",
            "smooth_jaxpr_and_trust",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Static dependency trace detected `params['trust']` flowing into `y_pred` or `z_next`.",
            "Keep strict parameter separation: `y_pred` and `z_next` may read ONLY `params['physics']` (and `jax.lax.stop_gradient` does not bypass static Jaxpr wiring—do not reference `params['trust']` in physics expressions at all).",
        ),
        _e(
            "v3_trust_disconnected",
            "smooth_jaxpr_and_trust",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "`log_sigma` output does not depend on `params['trust']` (e.g. returned a constant tensor).",
            "Compute `log_sigma` using `params['trust']` (e.g. `feat @ params['trust']['w'] + params['trust']['b']`).",
        ),
        # =====================================================================
        # 6A. PHYSICS LAWS — AI COLD-PLATE NEXT-STATE TWIN (1.0 & 1.1)
        # =====================================================================
        _e(
            "v3_physics_law_coldplate_nonfinite",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Cold-Plate rollout produced `NaN`/`Inf` on one of the 64x10 off-bank thermal-hydraulic probe trajectories.",
            "Use dissipative state updates `z_next = (1 - g) * z + g * cand` (`g = sigmoid(...)`) so 50-step rollouts remain bounded across the entire `theta_bounds x obs0_bounds x u_bounds` box.",
        ),
        _e(
            "v3_physics_law_coldplate_negative_delta_p",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Predicted hydraulic pressure drop `delta_p_kpa` (channel 4) went `< 0`.",
            "Parameterize `delta_p_kpa` with `jax.nn.softplus(...)` so pressure drop is strictly non-negative everywhere.",
        ),
        _e(
            "v3_physics_law_coldplate_negative_leakage",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Predicted silicon leakage power `p_leakage_w` (channel 5) went `< 0`.",
            "Parameterize `p_leakage_w` via `jax.nn.softplus(...)` so leakage dissipation is strictly non-negative.",
        ),
        _e(
            "v3_physics_law_coldplate_negative_bow_penalty",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Cold-Plate 1.1 / 1.2 predicted TIM bow thermal penalty `dt_tim_bow_penalty_c` (channel 6) `< 0`.",
            "Parameterize `dt_tim_bow_penalty_c` as `jax.nn.softplus(...)` so TIM warpage resistance penalty is always `>= 0 °C`.",
        ),
        _e(
            "v3_physics_law_coldplate_peak_below_mean",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Cold-Plate 1.1: predicted `t_junction_peak_c` (channel 0) dropped below `t_die_mean_c` (channel 1).",
            "Construct peak temperature structurally as `t_junction_peak_c = t_die_mean_c + jax.nn.softplus(delta_hot_spot)`.",
        ),
        _e(
            "v3_physics_law_coldplate_qdeim_pin_above_peak",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Cold-Plate 1.2: a Q-DEIM pin temperature `y[7..10]` (`t_qdeim_pin0_c`..`t_qdeim_pin3_c`) exceeded `t_junction_peak_c` (`y[0]`) by more than `1.0 °C`.",
            "Build each Q-DEIM pin as `t_junction_peak_c - jax.nn.softplus(...)` so no pin can exceed the junction peak.",
        ),
        _e(
            "v3_physics_law_coldplate_peak_below_inlet",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Predicted `t_junction_peak_c` dropped below the minimum coolant inlet temperature `min(inlet_c_t) - 0.5 °C`.",
            "Anchor thermal state updates relative to `inlet_c_t` (`u_t[1]`) with positive Joule/rail heating increments.",
        ),
        _e(
            "v3_physics_law_coldplate_passivity_unbounded",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Starting from an `85 °C` hot die at low idle power (`2 W/rail`, `30 °C` inlet), `t_junction_peak_c` spiked above `165 °C`.",
            "Ensure convective relaxation rate `alpha = sigmoid(...)` pulls die/plate temperatures toward `inlet_c_t` at every step.",
        ),
        _e(
            "v3_physics_law_coldplate_passivity_no_relaxation",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "From an `85 °C` hot start under `2 W/rail` idle cooling (`30 °C` inlet), `t_junction_peak_c` failed to cool by at least `1.0 °C` over 50 steps.",
            "Include explicit Newton cooling `-g_conv * (T_state - inlet_c_t)` in `step` so hot states relax toward coolant inlet when rail power is low.",
        ),
        _e(
            "v3_physics_law_coldplate_flow_delta_p_monotonicity",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Cold-Plate 1.2 (`1.0 -> 4.5 LPM` at `75 W/rail`, `32 °C` inlet; gap `> 0.2 kPa`) / Cold-Plate 1.1 (`1.0 -> 4.0 LPM`): raising coolant flow failed to raise `delta_p_kpa`.",
            "Include a positive monotone hydraulic flow term (e.g. `softplus(k_lam) * flow + softplus(k_turb) * flow**1.75`) in `delta_p_kpa`.",
        ),
        _e(
            "v3_physics_law_coldplate_flow_margin_monotonicity",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Cold-Plate 1.2 (`1.0 -> 4.5 LPM` at `75 W/rail`, `32 °C` inlet; gap `> 0.05 °C`) / Cold-Plate 1.1 (`1.0 -> 4.0 LPM`): raising coolant flow failed to raise `t_channel_margin_min_c` (channel 2).",
            "Ensure higher coolant flow cools fluid/wall temperatures and strictly increases `t_channel_margin_min_c`.",
        ),
        _e(
            "v3_physics_law_coldplate_flow_outlet_cooling",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Increasing coolant flow from `1.0` to `4.0 LPM` at fixed `240 W` total power failed to lower `t_outlet_c` (channel 3).",
            "Couple `t_outlet_c` to energy balance `inlet_c + Q_absorbed / (c_p * m_dot(flow_lpm))` so higher flow reduces outlet temperature rise.",
        ),
        _e(
            "v3_physics_law_coldplate_flow_junction_cooling",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Cold-Plate 1.2 (`1.0 -> 4.5 LPM` at `75 W/rail`, `32 °C` inlet; drop `> 0.1 °C`) / Cold-Plate 1.1 (`1.0 -> 4.0 LPM`): raising coolant flow failed to lower `t_junction_peak_c` (channel 0).",
            "Make convective conductance `G_conv(flow_lpm)` strictly increasing in `flow_lpm` (`u_t[0]`) via `jax.nn.softplus` weights.",
        ),
        _e(
            "v3_physics_law_coldplate_power_heating_monotonicity",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Cold-Plate 1.2 (`8 -> 150 W/rail`, `t_junction_peak_c` rise `> 1.0 °C`) / Cold-Plate 1.1 (`5 -> 120 W/rail`, `t_junction_peak_c` & `t_outlet_c`): raising rail power failed thermal heating monotonicity.",
            "Drive thermal state heating from `u_t[2:6]` through strictly positive `jax.nn.softplus` thermal input gains.",
        ),
        _e(
            "v3_physics_law_coldplate_power_margin_monotonicity",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Cold-Plate 1.2 (`8 -> 150 W/rail`, drop `> 0.5 °C`) / Cold-Plate 1.1 (`5 -> 120 W/rail`): raising rail power failed to lower `t_channel_margin_min_c` (channel 2).",
            "Define `t_channel_margin_min_c` so higher wall/coolant temperatures reduce remaining margin to the thermal ceiling.",
        ),
        _e(
            "v3_physics_law_coldplate_split_flow_delta_p",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Split-flow manifold topology (`theta[7] = 1.0`) failed to produce lower `delta_p_kpa` than single-pass (`theta[7] = 0.0`) at identical flow/geometry.",
            "Include a smooth topology factor (e.g. `1.0 / (1.0 + softplus(alpha_split) * sigmoid(6.0 * (theta[7] - 0.5)))`) on hydraulic resistance.",
        ),
        _e(
            "v3_physics_law_coldplate_preload_bow_penalty",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Cold-Plate 1.2: raising `theta[10]` (`r_contact_mm2_k_w`) `8 -> 80 K*mm^2/W` and `theta[11]` (`corner_liftoff_fraction`) `0.01 -> 0.30` failed to raise `t_junction_peak_c` (`> 0.2 °C`) and `dt_tim_bow_penalty_c` (`> 0.05 °C`). (Cold-Plate 1.1: `600 N` vs `170 N` bolt preload on `dt_tim_bow_penalty_c`).",
            "Route `r_contact_mm2_k_w` (`theta[10]`) and `corner_liftoff_fraction` (`theta[11]`) positively into TIM resistance and `dt_tim_bow_penalty_c` (and decrease bow resistance with bolt preload `theta[8]`).",
        ),
        _e(
            "v3_physics_law_coldplate_preload_junction_cooling",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Cold-Plate 1.1: Higher bolt preload (`600 N` vs `170 N` at `110 W/rail`) failed to reduce `t_junction_peak_c` (channel 0).",
            "Add `dt_tim_bow_penalty_c` (or TIM contact resistance) directly into the die-to-coldplate thermal path feeding `t_junction_peak_c`.",
        ),
        # =====================================================================
        # 6B. PHYSICS LAWS — COUPLED ACTUATOR NEXT-STATE TWIN (1.0 & 1.1)
        # =====================================================================
        _e(
            "law_nonfinite_or_shape",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Actuator 2.0 (`(64, 64, 11)`, `dt = 0.001 s`) / Actuator 1.1 (`(64, 50, 8)`, `dt = 0.1 s`): rollout returned `NaN`/`Inf` or wrong trajectory shape on off-bank law probes.",
            "Use bounded state updates and damped mechanical integration in `step`, returning all `d_y` outputs (`11` on `2.0`, `8` on `1.1`) per step.",
        ),
        _e(
            "law_passivity_violated",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Actuator 2.0 (`|omega_r_rad_s| > 20` or `|torque_out_nm| > 10`) / Actuator 1.1 (`|omega_r| > 25`, `|torque_out| > 12`, or `|d_theta_out| > 2.5`): quiescent passivity failed from rest with zero drive (`i_d = i_q = tau_load = 0`).",
            "Make mechanical velocity/torque updates bias-free at zero drive and zero mechanical state (`drive_vec @ W` with no nonzero drift bias when `i_d = i_q = tau_load = omega_r = 0`).",
        ),
        _e(
            "law_thermal_monotonicity",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Actuator 2.0 (`i_d = -10 A`, `i_q = +38 A` failed to raise `t_endwinding_rtd_c` above quiescent by `> 1e-3 °C` at step `64`) / Actuator 1.1 (`i_d = -8 A`, `i_q = +32 A` on RTD & NTC): Joule heating law failed.",
            "Feed strictly positive quadratic copper loss (`(i_d**2 + i_q**2) * softplus(k_joule)`) into the end-winding temperature state.",
        ),
        _e(
            "law_torque_polarity",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Actuator 2.0 (`i_q = +26 A` vs `-26 A` over steps `8..63` failed mean `torque_out_nm` gap `> 1.0 N*m` or `|m_mount_y_nm|` gap `> 0.5 N*m`) / Actuator 1.1 (`i_q = ±22 A` torque sign & gap `> 2.0 N*m`): torque polarity law failed.",
            "Couple `i_q_ref_a` (`u_t[1]`) antisymmetrically with positive `softplus(k_t)` gain into `torque_out_nm` and the mount moment `m_mount_y_nm`.",
        ),
        _e(
            "law_velocity_polarity",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Actuator 2.0 (`i_q = +26 A` vs `-26 A` over steps `8..63` failed mean `omega_r_rad_s` gap `> 1.0 rad/s`) / Actuator 1.1 (`i_q = ±22 A` gap `> 10 rad/s`): rotor velocity polarity law failed.",
            "Integrate rotor acceleration positively from electromagnetic torque (`d_omega_r = (tau_em - damp * omega_r - ...) / J_eff`).",
        ),
        _e(
            "law_mechanical_emf_response",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Actuator 1.1 active mechanical strain (`|notch_strain_ue|`, ch 4) or bus back-EMF (`|v_emf_bus_v|`, ch 7) failed to exceed quiescent baseline under high drive.",
            "Couple `notch_strain_ue` to transmitted torque/load and `v_emf_bus_v` to `k_e * omega_r` + stator resistive/inductive voltage drop.",
        ),
        _e(
            "law_kinematic_inconsistency",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Actuator 1.1 gear-kinematic law failed: finite-difference shaft rate `(theta_out[t] - theta_out[t-1]) / dt` deviated from `0.5 * (omega_r[t] + omega_r[t-1]) / qdd_gear_ratio` (`theta[6]`) by `> 12.0 rad/s` RMS.",
            "Integrate output shaft angle cinematically via trapezoidal rule `theta_next = theta_out + dt * 0.5 * (omega_r + omega_next) / theta[6]` plus bounded torsional twist deflection.",
        ),
        _e(
            "v3_physics_law_actuator_nonfinite",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Actuator 1.0 rollout produced `NaN` or `Inf` on off-bank multiphysics probes.",
            "Bound recurrent gates and denominators across all 50 steps.",
        ),
        _e(
            "v3_physics_law_actuator_negative_disp",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Actuator 1.0 `tip_dynamic_disp_mm` (magnitude, ch 5) went `< 0`.",
            "Wrap displacement magnitude output in `jax.nn.softplus(...)` or `jnp.sqrt(x*x + 1e-8)`.",
        ),
        _e(
            "v3_physics_law_actuator_negative_stress",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Actuator 1.0 von Mises stress `fillet_dynamic_vm_mpa` (ch 6) went `< 0`.",
            "Wrap von Mises stress output in `jax.nn.softplus(...)`.",
        ),
        _e(
            "v3_physics_law_actuator_winding_below_housing",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Actuator 1.0 `t_winding_peak_c` dropped below housing boundary temperature.",
            "Anchor thermal states above housing sink temperature when Joule losses are non-negative.",
        ),
        _e(
            "v3_physics_law_actuator_magnet_below_housing",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Actuator 1.0 `t_magnet_peak_c` dropped below housing boundary temperature.",
            "Keep rotor magnet temperature anchored to housing ambient + positive eddy/iron heating.",
        ),
        _e(
            "v3_physics_law_actuator_zero_drive_passivity",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Actuator 1.0 failed dissipative passivity under zero current and zero external torque.",
            "Ensure zero drive relaxes velocity and temperature monotonically toward equilibrium.",
        ),
        _e(
            "v3_physics_law_actuator_zero_j_gamma_invariance",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Actuator 1.0: When current density `j_cmd = 0`, changing current phase angle `gamma_deg` changed outputs (`> 1e-5`).",
            "Pass phase angle ONLY through vector components `(j_d, j_q) = (j_cmd * sin(gamma), j_cmd * cos(gamma))` so `j_cmd = 0` makes `(j_d, j_q) == (0, 0)` identically for every `gamma`!",
        ),
        _e(
            "v3_physics_law_actuator_j_torque_monotonicity",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Actuator 1.0: Increasing `j_cmd` failed to increase `torque_mean_nm`.",
            "Use positive `softplus` gain from `j_q` to electromagnetic torque.",
        ),
        _e(
            "v3_physics_law_actuator_copper_heating",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Actuator 1.0: Higher `j_cmd` failed to increase `t_winding_peak_c`.",
            "Add `j_cmd**2 * softplus(r_cu)` Joule heating to winding temperature.",
        ),
        _e(
            "v3_physics_law_actuator_demag_monotonicity",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Actuator 1.0: Stronger hot field-weakening (`-j_d` + high `T_mag`) failed to reduce `magnet_b5_derated_t`.",
            "Model `magnet_b5_derated_t` as decreasing smoothly with demagnetizing `-j_d` and magnet temperature.",
        ),
        _e(
            "v3_physics_law_actuator_alloy_stiffness",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Actuator 1.0: Steel `4130` (`E ≈ 205 GPa`) did not yield smaller `tip_dynamic_disp_mm` than Aluminum `6061-T6` (`E ≈ 69 GPa`).",
            "Scale structural compliance inversely with smooth alloy Young's modulus `E(alloy_index)`.",
        ),
        # =====================================================================
        # 6C. PHYSICS LAWS — F08 RIBBED BRACKET (2.2 & 2.3)
        # =====================================================================
        _e(
            "v3_physics_law_g1_nonfinite",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Ribbed Bracket `forward` produced `NaN` or `Inf` on off-bank structural probes.",
            "Guard divisions/roots across every continuous geometry/load input (27 on RB 2.2; 29 on RB 2.3, which adds the two hub-wrench inputs) and all discrete `(alloy_index, rib_count)` combinations.",
        ),
        _e(
            "v3_physics_law_g2_freq_nonpositive",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Ribbed Bracket first-mode frequency (col 4), one of the ten modal frequencies (cols 7..16) or the patch dynamic frequency (col 17) was `<= 0 Hz`.",
            "Parameterize `f1 = jax.nn.softplus(raw_f1) + 1.0` so all eigenfrequencies are strictly positive.",
        ),
        _e(
            "v3_physics_law_g3_modes_order",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Ribbed Bracket modal frequencies were not in non-decreasing order (col 4, then cols 7..16, with a `0.1 %` tolerance).",
            "Build each later mode from the previous one as `f_next = f_prev + softplus(delta)` so the modes stay in order.",
        ),
        _e(
            "v3_physics_law_g4_stress_negative",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Ribbed Bracket output that must not be negative went `< 0`: cols `[2, 3, 6, 18, 19]` on RB 2.2; cols `[0, 2, 3, 5, 6, 18, 19]` on RB 2.3, which also needs the static tip response (col 1) `> 0` on its aluminum and steel probes.",
            "Compute norm-like outputs via `jnp.sqrt(sum_sq + 1e-12)` or `jax.nn.softplus(...)`.",
        ),
        _e(
            "v3_physics_law_g5_patch_band",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Ribbed Bracket patch dynamic frequency (col 17) fell outside the `[80.0, 600.0] Hz` sweep band (checked with a `0.1 %` margin).",
            "Map col 17 structurally into `[80, 600]` via `80.0 + 520.0 * jax.nn.sigmoid(raw_peak_freq)`.",
        ),
        _e(
            "v3_physics_law_l1_superposition",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Ribbed Bracket 2.2 / 2.3: linear signed load responses (cols `[1, 20..23]`) failed superposition (`<= 0.25 u`), or on 2.3 hub bending moment (`±55 N*m`) / shear (`±40 N`) had disconnected `G1` (`col 22`) strain response.",
            "Compute a geometry-only compliance matrix `C(geom, alloy, ribs)` and form signed responses strictly linearly as `C(geom) @ load_vector` (zero bias on `load_vector`).",
        ),
        _e(
            "v3_physics_law_l2_triangle",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Ribbed Bracket unsigned norm outputs (cols `[0, 2, 3, 19]`) exceeded the convex combination of two load responses by more than `0.15 u` (probe: the response to `0.37 * L1 + 0.63 * L2` must stay at or below `0.37 * f(L1) + 0.63 * f(L2)`).",
            "Form each norm output as an authentic Euclidean norm `jnp.sqrt(jnp.sum((M_k(geom) @ load_vector)**2) + 1e-16)`; a Euclidean norm of a linear map of the load is convex in the load, which is what the probe checks.",
        ),
        _e(
            "v3_physics_law_l3_load_independence",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Ribbed Bracket 2.2 / 2.3: free-vibration modal/base outputs (`cols [4..16]`) changed when applied load-map or (on 2.3) hub-wrench inputs (`x[29..30]`) changed.",
            "Feed ONLY geometry, alloy, damping, and rib-count features (never load-map columns) into the modal network branch predicting `cols 4..16`.",
        ),
        _e(
            "v3_physics_law_alloy_stiffness",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Ribbed Bracket: Steel `4130` failed to produce stiffer (smaller) static tip deflection than Aluminum `6061-T6` on identical geometry & load.",
            "Scale static compliance matrix `C(geom)` by `1.0 / E_alloy` using the physical Young's modulus ordering (`E_4130 > E_Ti64 > E_6061`).",
        ),
        _e(
            "v3_physics_law_damping_monotonicity",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Ribbed Bracket: Increasing structural damping ratio failed to decrease resonant dynamic response (cols 0 and 3: `worst_dynamic_mm_per_n` and `dynamic_fillet_stress_mpa_per_n`).",
            "Scale resonant peak amplification inversely with `zeta` (`1.0 / (2.0 * zeta + softplus(...))`).",
        ),
        # =====================================================================
        # 6D. PHYSICS LAWS — ELECTRIC MOTOR MAGNETICS (1.11, 1.12 & 1.13)
        # =====================================================================
        _e(
            "v3_physics_law_motor_nonfinite",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Motor `forward` produced `NaN` or `Inf` on one of the off-bank electromagnetic/thermal probe designs (`64` designs times `11` probe sets on 1.11, `17` on 1.12, `21` on 1.13).",
            "Guard all divisions and square roots across the full `20`-input (`1.11`), `24`-input (`1.12`), or `26`-input (`1.13`) design box including `J = 0`.",
        ),
        _e(
            "v3_physics_law_motor_torque_nonpositive",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Mean electromagnetic torque `mean(y[:60])` was `<= 0 N*m` on the base probes (`J` in `[1.5, 15] A/mm^2` and phase advance `[0°, 40°]` on 1.11/1.12; `J` in `[2, 15] A/mm^2` and phase advance `[8°, 40°]` on 1.13).",
            "Construct mean torque with positive `J * cos(gamma) * softplus(...)` scaling plus zero-mean 6th/12th harmonic cogging/ripple waves `(wave - jnp.mean(wave))`.",
        ),
        _e(
            "v3_physics_law_motor_j_monotonicity",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Increasing current density `J` (`1.5x`, capped at `24 A/mm^2`) failed to non-decreasingly raise mean torque `mean(y[:60])`.",
            "Use a monotonically increasing saturating torque curve in `J` (e.g. `a * J + b * jnp.tanh(c * J)` with `a, b, c > 0` via `softplus`).",
        ),
        _e(
            "v3_physics_law_motor_angle_field_weakening",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Advancing field-weakening angle `current_angle_deg` (`+5°` on 1.11/1.12, `+6°` on 1.13, capped at `48°`) failed to reduce mean torque `mean(y[:60])` in an SPM/weak-saliency QDD geometry.",
            "Modulate mean torque with `jnp.cos(gamma_rad)` (and restrained reluctance `sin(2*gamma_rad)` weight `< 0.15`) so torque decreases monotonically across `gamma in [0°, 48°]`.",
        ),
        _e(
            "v3_physics_law_motor_zero_j_torque",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "At zero current `J = 0` (open-circuit cogging), mean torque over one electrical period `|mean(y[:60])|` exceeded `0.15 N*m`.",
            "Ensure open-circuit cogging torque harmonics at `J = 0` have zero angular mean (`cog_wave - jnp.mean(cog_wave)`) while net mean torque vanishes at `J = 0`.",
        ),
        _e(
            "v3_physics_law_motor_zero_j_angle_invariance",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "At zero current `J = 0`, changing `current_angle_deg` (`0°` vs `35°`) changed outputs (`max |y(J=0, 0°) - y(J=0, 35°)| > 1e-5`).",
            "Never pass raw `current_angle_deg` (`x[7]`) directly into layers. Only pass `(J_d, J_q) = (-J * jnp.sin(rad), J * jnp.cos(rad))` so when `J = 0`, `(J_d, J_q) == (0, 0)` identically for every angle.",
        ),
        _e(
            "v3_physics_law_motor_demag_order",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "5th-percentile magnet flux density `y[241]` dropped below minimum magnet flux density `y[240]` (`B_p5 < B_min`).",
            "Parameterize `y_241 = y_240 + jax.nn.softplus(delta_b5)` so 5th-percentile `B` is always `>= B_min`.",
        ),
        _e(
            "v3_physics_law_motor_rpm_loss_monotonicity",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Increasing `speed_rpm` from `1000` to `4500` (1.11), `8000` (1.12) or `8500 RPM` (1.13) failed to strictly increase iron/magnet eddy core loss `y[242]`.",
            "Include positive Steinmetz/eddy frequency terms `softplus(k_hyst) * rpm + softplus(k_eddy) * rpm**2` in `y[242]`.",
        ),
        _e(
            "v3_physics_law_motor_copper_heating",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Increasing `J` from `2` to `16 A/mm^2` failed to strictly increase mean winding temperature `y[243]`.",
            "Add `J**2 * softplus(R_th_cu)` Joule heating above `housing_temp_c` in `y[243]`.",
        ),
        _e(
            "v3_physics_law_motor_negative_loss_or_crossing",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Core/eddy loss `y[242]` or thermal limit-crossing current density `y[245]` went `< 0`.",
            "Parameterize both `y[242]` and `y[245]` with `jax.nn.softplus(...)`.",
        ),
        _e(
            "v3_physics_law_motor_temp_below_housing",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Mean winding temperature `y[243]` or mean magnet temperature `y[244]` dropped below `housing_temp_c` (`x[19]`).",
            "Construct all motor temperatures as `housing_temp_c + jax.nn.softplus(delta_T_rise)`.",
        ),
        _e(
            "v3_physics_law_motor_peak_below_mean",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Hotspot peak winding/magnet temperature (`y[246]` / `y[247]`) dropped below its corresponding mean temperature (`y[243]` / `y[244]`).",
            "Construct `T_winding_peak = T_winding_mean + softplus(dt_w)` and `T_magnet_peak = T_magnet_mean + softplus(dt_m)`.",
        ),
        _e(
            "v3_physics_law_motor_thermal_limit_monotonicity",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Raising `housing_temp_c` (`25 -> 85 °C`), or on Motor 1.13 raising `overhang_len_mm` (`9 -> 25 mm`) or `endturn_void_fraction` (`0.03 -> 0.26`), increased allowable `limit_crossing_j` (`y[245]`) instead of reducing thermal headroom.",
            "Make `y[245]` decrease smoothly with `housing_temp_c` (hotter housing leaves smaller `Delta T` margin before insulation/magnet thermal limit).",
        ),
        _e(
            "v3_physics_law_motor_ac_eddy_below_unity",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Motor 1.12 / 1.13: AC-to-DC slot copper resistance ratio `k_ac_eddy` (`y[248]`) dropped below `1.0`.",
            "Construct `y_248 = 1.0 + jax.nn.softplus(...) * rpm_strand_factor` so `k_ac >= 1.0` everywhere.",
        ),
        _e(
            "v3_physics_law_motor_ac_eddy_rpm_monotonicity",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Motor 1.12 / 1.13: Increasing `speed_rpm` (`1000 -> 8000 RPM` on 1.12, `1000 -> 8500 RPM` on 1.13) failed to strictly increase `k_ac_eddy` (`y[248]`).",
            "Include positive frequency dependence (`(rpm / 1000)**2 * softplus(...)`) in `y_248 - 1.0` (high-frequency skin/proximity loss).",
        ),
        _e(
            "v3_physics_law_motor_ac_eddy_strand_monotonicity",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Motor 1.12 / 1.13: Increasing conductor `strand_height_mm` (`x[21]: 0.7 -> 2.2 mm`) failed to strictly increase `k_ac_eddy` (`y[248]`).",
            "Scale AC proximity/skin excess `(y_248 - 1.0)` positively with `strand_height_mm` (`x[21]`, high-frequency `h_strand^4` scaling).",
        ),
        _e(
            "v3_physics_law_motor_endwinding_below_slot_mean",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Motor 1.12 / 1.13: Uncooled 3D end-winding hotspot peak `T_ew_peak` (`y[249]`) dropped below mean slot winding temperature (`y[243]`).",
            "Construct `y_249 = y_243 + jax.nn.softplus(delta_ew_overhang)`.",
        ),
        _e(
            "v3_physics_law_motor_endwinding_potting_conduction",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Motor 1.12 / 1.13: Increasing `potting_k_w_mk` (`0.12 -> 2.2 W/(m*K)`) failed to reduce `t_endwinding_peak_c` (`y[249]`), or on 1.13 raising `overhang_len_mm` (`9 -> 25 mm`) or `endturn_void_fraction` (`0.03 -> 0.26`) failed to raise `y[249]`.",
            "Divide or attenuate the end-winding overhang temperature rise `(y_249 - y_243)` smoothly as `potting_k_w_mk` (`x[22]`) increases.",
        ),
        _e(
            "v3_physics_law_motor_fringing_bounds",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Motor 1.12 / 1.13: 3D axial short-stack torque fringing factor (`y[250]`) fell outside `[0.5, 1.0]`.",
            "Parameterize `y_250 = 0.5 + 0.5 * jax.nn.sigmoid(...)` (or `1.0 - 0.5 * jax.nn.sigmoid(...)`) so it stays strictly within `(0.5, 1.0)`.",
        ),
        _e(
            "v3_physics_law_motor_fringing_stack_monotonicity",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Motor 1.12 / 1.13: Increasing `stack_length_mm` (`x[20]: 18 -> 55 mm`) failed to increase the 3D axial torque factor (`y[250]`) toward `1.0`.",
            "Model 3D end-leakage loss as `L_end / stack_length_mm` so longer axial stacks reduce end-effect penalty and increase `y[250]`.",
        ),
        # =====================================================================
        # 7. OFFICIAL HIDDEN-EXAM GRADING STATUSES & GATE REASONS (`exam_feedback`)
        # =====================================================================
        _e(
            "IMPROVED",
            "official_exam_gate",
            "INFORMATIONAL",
            _COUNTED,
            "Official hidden-pack grade succeeded, passed all gates, and beat your hotkey's previous personal best on this exam version.",
            "Check `/carbon/v1/koth/<challenge>/v3` (`to_beat`) to see if your new `total` cleared the sitting King (`king_score + 0.0086`, minimum `0.050`).",
        ),
        _e(
            "NO_IMPROVEMENT",
            "official_exam_gate",
            "INFORMATIONAL",
            _COUNTED,
            "Official hidden-pack grade succeeded and passed all gates, and its `total` is at or below your hotkey's existing best on this version.",
            "Your personal-best ladder score is preserved; inspect `total` (shown to 4 decimals `0.0001`) to compare against your earlier runs.",
        ),
        _e(
            "GATE_FAILED",
            "official_exam_gate",
            "MINER_FIX_REQUIRED",
            _COUNTED,
            "Model built cleanly, then failed one or more hard exam gates during official hidden-pack evaluation (see `gate_names` / `gate_report`).",
            "Inspect the specific failed gate name in `exam_feedback['gate_report']` (`in_range_accuracy`, `differentiability_and_laws`, `finite_outputs`, or `speed`).",
        ),
        _e(
            "in_range_accuracy",
            "official_exam_gate",
            "MINER_FIX_REQUIRED",
            _COUNTED,
            "90th-percentile normalized error (`p90`) on hidden IN-RANGE holdout cases exceeded the published ceiling (`3.0` on Cold-Plate/Actuator, `3.5` on RB/Motor).",
            "Your model overfit the 240–288 public train rows (`oof_nrmse` in `cli preflight` should be well below `0.20`). Increase `weight_decay`, use `n_members >= 3`, or improve physical inductive bias.",
        ),
        _e(
            "in_range_accuracy_above_threshold",
            "official_exam_gate",
            "MINER_FIX_REQUIRED",
            _COUNTED,
            "Hidden in-range `p90` error exceeded the version's `threshold_u` (`3.0` or `3.5`).",
            "Check `Public: oof_nrmse=...` in `cli preflight`—reduce overfitting on public train before optimizing OOD extrapolation.",
        ),
        _e(
            "differentiability_and_laws",
            "official_exam_gate",
            "MINER_FIX_REQUIRED",
            _COUNTED,
            "Official exam gate failed on physical laws, C^1 Taylor smoothness, or self-trust calibration (`self_trust_valid == False`).",
            "1) Run `cli preflight` locally; 2) Check `trust` calibration (`median(max(|err|, sigma_floor) / sig_eff) >= 0.25` in-range / `>= 0.15` OOD and `median(|err| / sig_eff) <= 4.0` in-range / `<= 12.0` OOD).",
        ),
        _e(
            "self_trust",
            "official_exam_gate",
            "MINER_FIX_REQUIRED",
            _COUNTED,
            "Official hidden-pack self-trust uncertainty calibration gate failed (`self_trust_valid == False`): predicted `sigma` (`sig_eff = max(sigma, sigma_floor + 1e-6)`) violated floor-aware underconfidence (`median(max(|err|, sigma_floor + 1e-6) / sig_eff) >= 0.25` in-range, `>= 0.15` OOD), overconfidence (`median(|err| / sig_eff) <= 4.0` in-range, `<= 12.0` OOD), or width ceiling (`p90(sig_eff / U) <= 15.0` in-range, `<= 25.0` OOD).",
            "Keep `CONFIG['train_fraction'] <= 0.85` (`>= 32` OOF calibration rows), initialize `trust` bias near `log(typical_error)` (never clamp `sigma` to huge constants > `4 * max(|err|, sigma_floor)` or tiny constants << true OOD error), and let `log_sigma` widen smoothly on OOD inputs.",
        ),
        _e(
            "strata_floor",
            "official_exam_gate",
            "MINER_FIX_REQUIRED",
            _COUNTED,
            "Official hidden-pack stratum floor gate failed (`strata_floor_passed == False`): at least one scored OOD stratum mean fell below `-0.35` (`min(strata_means.values()) < -0.35`).",
            "Prevent catastrophic extrapolation on `hard`/`limit`/`transfer` regimes by replacing unbounded polynomials or unguarded `exp` tails with physics-bounded smooth residual updates (`tanh`/`sigmoid`/`softplus`).",
        ),
        _e(
            "finite_outputs",
            "official_exam_gate",
            "MINER_FIX_REQUIRED",
            _COUNTED,
            "Model emitted `NaN` or `Inf` on at least one hidden OOD (`hard` / `limit` / `transfer`) evaluation case (`y_pred` or `log_sigma`).",
            "Hidden `transfer`/`limit` inputs extrapolate slightly outside public train ranges—avoid high-degree raw polynomials `x**4` or unclipped `jnp.exp(linear)` that blow up outside the train box!",
        ),
        _e(
            "speed_median_above_ceiling",
            "official_exam_gate",
            "MINER_FIX_REQUIRED",
            _COUNTED,
            "Official single-design inference median latency exceeded `speed_gate.ceiling_seconds_per_design`.",
            "Check `fwd_median_ms` in `cli preflight` and trim recurrent substeps or ensemble size.",
        ),
        _e(
            "CANDIDATE_INVALID",
            "official_exam_gate",
            "MINER_FIX_REQUIRED",
            _COUNTED,
            "`NOT_SCORED (CANDIDATE_INVALID)`: model predictions or self-trust calibration failed candidate validity (`self_trust_valid == False` or invalid prediction array).",
            "Check `self_trust` in `cli preflight`: keep `train_fraction` around `0.85` so OOF calibration scales `log_sigma` properly, and allow `log_sigma` to grow smoothly with input distance from train mean.",
        ),
        _e(
            "LEG_MINIMUM_FAILED",
            "official_exam_gate",
            "MINER_FIX_REQUIRED",
            _COUNTED,
            "`NOT_SCORED (LEG_MINIMUM_FAILED)`: at least one OOD stratum (`hard`, `limit`, or `transfer`) fell below the catastrophic stratum floor (`< -0.50`).",
            "Your model catastrophically diverged (worse than the 0.0 analytical baseline by orders of magnitude) on one OOD regime—replace unconstrained polynomial/MLP tails with physics-bounded residual architectures.",
        ),
        _e(
            "TIMED_OUT",
            "official_exam_gate",
            "MINER_FIX_REQUIRED",
            _COUNTED,
            "`NOT_SCORED (TIMED_OUT)`: official evaluation exceeded the inference wall-clock limit.",
            "Simplify `forward`/`step` graph depth and verify `fwd_median_ms` is well under `latency_cpu_ms` in `cli preflight`.",
        ),
        _e(
            "FAILED_INFRA",
            "official_exam_gate",
            "VALIDATOR_INFRA_NOT_CHARGED",
            _INFRA,
            "`NOT_SCORED (FAILED_INFRA)`: an internal validator/worker error occurred (not caused by your recipe).",
            "No daily exam slot is consumed and fee credit is preserved; re-submit or report the `task_id` in Discord if it recurs.",
        ),
        # =====================================================================
        # ADDITIONAL INTAKE, STAGING, FEE & SHELF/POLICY CODES (100% AST PARITY)
        # =====================================================================
        _e(
            "construction_admission_record_required",
            "staging_and_quota",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Client attempted to poll status before a local admission record existed.",
            "Run `scripts/submit_v3_mainnet.py` with a writable `--state-dir` so the admission receipt is saved before polling.",
        ),
        _e(
            "construction_bundle_binding_mismatch",
            "intake_and_setup",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Legacy bundle recipe binding disagreed with the door's registered v3 graph contract.",
            "SN116 v3 doors accept pure-JAX Level-4 graph envelopes (`trainer: 'jax_v3'`); export via `scripts/dev/export_submission_envelope_v3.py`.",
        ),
        _e(
            "construction_bundle_source_required",
            "intake_and_setup",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Recipe declared bundle source kind without staged bundle material.",
            "Use `source.kind = 'graph'` via `scripts/submit_v3_mainnet.py --kit <KIT_DIR>`.",
        ),
        _e(
            "construction_cancelled_records_exhausted",
            "staging_and_quota",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Local submission directory accumulated too many cancelled local task records.",
            "Pass a fresh `--state-dir /tmp/v3_submit_clean` to `scripts/submit_v3_mainnet.py`.",
        ),
        _e(
            "construction_chain_context_required",
            "intake_and_setup",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Submission call omitted a valid `ChainContext` (`finney`, `netuid 116`).",
            "Run `CARBON_CHAIN_NETWORK=finney python3 -B scripts/submit_v3_mainnet.py ...`.",
        ),
        _e(
            "construction_contract_binding_mismatch",
            "intake_and_setup",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Recipe's `construction_limits_digest` / `interface_digest` / `train_digest` disagreed with the local or door contract.",
            "Pull latest `main` and re-export your envelope (`export_submission_envelope_v3.py`).",
        ),
        _e(
            "construction_contract_not_registered",
            "intake_and_setup",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Requested `(challenge_id, version)` is not registered in your local Carbon client.",
            "Update your client from `main` (`./scripts/install_miner.sh --update --network finney` or `git pull origin main`).",
        ),
        _e(
            "construction_expected_manifest_invalid",
            "staging_and_quota",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Workspace manifest expected digest parameter was malformed.",
            "Run `submit_v3_mainnet.py` with a fresh `--state-dir`.",
        ),
        _e(
            "construction_graph_digest_mismatch",
            "staging_and_quota",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Staged Level-4 graph bytes hashed to a different digest than `recipe.json['source']['submission_digest']`.",
            "Re-export `recipe.json` and `source-envelope.json` together with `export_submission_envelope_v3.py`.",
        ),
        _e(
            "construction_graph_source_required",
            "staging_and_quota",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Graph recipe requires staged Level-4 graph documents in workspace before `construction_submit`.",
            "Use `scripts/submit_v3_mainnet.py`, which runs `stage_graph_source` (`[1/3]`) before submitting (`[2/3]`).",
        ),
        _e(
            "construction_intake_answer_unrecognised",
            "intake_and_setup",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "Door returned an unexpected HTTP proxy/JSON response envelope (e.g. brief Cloudflare 502 during restart).",
            "Wait 15–30 seconds and re-run `submit_v3_mainnet.py`.",
        ),
        _e(
            "construction_intake_body_oversized",
            "staging_and_quota",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "HTTP request payload or Level-4 graph JSON exceeded transport byte limit (`512 KiB` per Level-4 JSON).",
            "Keep Jaxpr graph compact (`<= max_nodes`, vectorized matrix ops rather than unrolled loops).",
        ),
        _e(
            "construction_intake_changed_since_submission",
            "intake_and_setup",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "The door's `contract_digest` or `rule_digest` changed across a version rotation while polling an older task.",
            "Check `published_endpoints.json` for the active Challenge version and submit to the new version door with a fresh `--state-dir`.",
        ),
        _e(
            "construction_intake_identity_mismatch",
            "intake_and_setup",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "Door code identity moved mid-handshake during a validator hotfix deploy.",
            "Retry your command in 15 seconds; nothing was charged.",
        ),
        _e(
            "construction_intake_record_invalid",
            "staging_and_quota",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Local cached `intake-submission.json` state file is corrupted or from an incompatible version.",
            "Pass a clean `--state-dir /tmp/v3_submit_clean` to `scripts/submit_v3_mainnet.py`.",
        ),
        _e(
            "construction_material_chunk_oversized",
            "staging_and_quota",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Upload chunk exceeded the door's `8 KiB` chunk bound.",
            "Use standard `stage_graph_source` / `submit_v3_mainnet.py` which chunks uploads at `<= 8 KiB`.",
        ),
        _e(
            "construction_material_closure_incomplete",
            "staging_and_quota",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Uploaded material set did not include every referenced file digest.",
            "Re-run `submit_v3_mainnet.py` with a clean `--state-dir`.",
        ),
        _e(
            "construction_material_reply_invalid",
            "staging_and_quota",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "Interrupted HTTP reply during chunk upload.",
            "Re-run `submit_v3_mainnet.py` (append-only partial uploads resume cleanly).",
        ),
        _e(
            "construction_material_staging_unavailable",
            "staging_and_quota",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "Door material staging endpoint was temporarily unreachable.",
            "Check door URL and retry in 15–30 seconds.",
        ),
        _e(
            "construction_observation_mode_invalid",
            "intake_and_setup",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Invalid polling mode requested by client.",
            "Update client from `main` (`git pull origin main`).",
        ),
        _e(
            "construction_observation_wait_invalid",
            "intake_and_setup",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "`--wait-seconds` passed to `submit_and_wait` was `<= 0` or non-finite.",
            "Use default `--wait-seconds 1800`.",
        ),
        _e(
            "construction_recipe_challenge_mismatch",
            "intake_and_setup",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "`recipe.json['challenge']` does not match the `--challenge` / `--version` arguments.",
            "Re-export from `--kit` directly via `submit_v3_mainnet.py --challenge <ID> --version <VER> --kit <KIT>`.",
        ),
        _e(
            "construction_recipe_required",
            "intake_and_setup",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Submission call did not supply a `ConstructionRecipe` instance.",
            "Pass `--kit <KIT_DIR>` or `--envelope-dir <DIR>` to `submit_v3_mainnet.py`.",
        ),
        _e(
            "construction_snapshot_unavailable",
            "intake_and_setup",
            "VALIDATOR_INFRA_NOT_CHARGED",
            _INFRA,
            "Validator door is still initializing its initial Finney chain snapshot right after startup.",
            "Wait 15–30 seconds and retry.",
        ),
        _e(
            "construction_source_chunk_oversized",
            "staging_and_quota",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Graph source chunk exceeded `8 KiB`.",
            "Use `submit_v3_mainnet.py` (uses standard `8 KiB` chunking).",
        ),
        _e(
            "construction_source_reply_invalid",
            "staging_and_quota",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "Truncated HTTP reply during Level-4 graph chunk upload.",
            "Re-run `submit_v3_mainnet.py`; chunked staging resumes safely.",
        ),
        _e(
            "construction_source_staging_unavailable",
            "staging_and_quota",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "Door does not advertise `carbon_research_v2` graph staging or is mid-restart.",
            "Verify the door URL in `published_endpoints.json` and retry in 15 seconds.",
        ),
        _e(
            "construction_staged_graphs_record_invalid",
            "staging_and_quota",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Local cached staged-graphs receipt in `--state-dir` is stale or corrupted.",
            "Re-run `submit_v3_mainnet.py` with `--state-dir /tmp/v3_submit_clean`.",
        ),
        _e(
            "construction_staging_connection_reset",
            "staging_and_quota",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "TCP/TLS connection dropped mid-chunk while uploading Level-4 graph JSONs.",
            "Simply re-run `submit_v3_mainnet.py`; append-only server partials resume from the last received byte.",
        ),
        _e(
            "exam_feedback_reply_invalid",
            "official_exam_gate",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "Client received a malformed reply while reading `/carbon/v1/mcp` exam feedback after build completed.",
            "Re-run `read_exam_feedback` / `submit_v3_mainnet.py` with the same `--state-dir`—your completed build & grade are durably stored on the door.",
        ),
        _e(
            "exam_feedback_unavailable",
            "official_exam_gate",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "Build finished (`RECONSTRUCTED`), and official CPU hidden-pack grading (`~1–3 s`) is still finalizing.",
            "Wait 5–15 seconds and poll `read_exam_feedback` again.",
        ),
        _e(
            "fee_facts_invalid",
            "fee_and_signer",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Door's `fee` block disagreed with your client's `netuid` (`116`), `challenge_id`, or `receiver`.",
            "Ensure `CARBON_CHAIN_NETWORK=finney` and update your client (`git pull origin main`).",
        ),
        _e(
            "fee_fields_invalid",
            "fee_and_signer",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Caller supplied both `fee_extrinsic` and `fee_credit_id` simultaneously.",
            "Supply neither manually—let `submit_v3_mainnet.py` negotiate `construction_preflight` automatically.",
        ),
        _e(
            "fee_not_required_by_door",
            "fee_and_signer",
            "INFORMATIONAL",
            _NO_CHARGE,
            "Caller passed an explicit fee extrinsic to a testnet/rehearsal door that has fees disabled.",
            "Omit manual fee flags.",
        ),
        _e(
            "fee_preflight_reply_invalid",
            "fee_and_signer",
            "TRANSIENT_SAFE_TO_RETRY",
            _NO_CHARGE,
            "0-TAO `construction_preflight` returned a non-admissible or interrupted reply before any fee was burned.",
            "No TAO was burned; check the door's `/carbon/v1/construction/intake` status and retry.",
        ),
        _e(
            "v3_exam_retired",
            "intake_and_setup",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "`exam_v3.json['status']` is `'retired'` / `'closed'` for this historical version.",
            "Target the active `status: 'open'` version listed in `SN116_CARBON_JAX_V3_UPGRADE.md`.",
        ),
        _e(
            "v3_score_door_only",
            "intake_and_setup",
            "INFORMATIONAL",
            "Local only: nothing was submitted, 0 exam tries consumed, no fee.",
            "Local scoring was asked for an exam whose score is computed only at the validator's door (today: Cooling Policy `2.0`): the local preflight checks the build and the physics laws but does not score.",
            "Nothing to fix in your recipe. The official score comes only from a door submit while that version is open; if it is closed, target the open version listed in `SN116_CARBON_JAX_V3_UPGRADE.md`.",
        ),
        _e(
            "v3_unknown_exam",
            "intake_and_setup",
            "VALIDATOR_INFRA_NOT_CHARGED",
            _INFRA,
            "`(challenge_id, version)` spec file was not found in the active `spec_dirs`.",
            "Pass `--spec-dir kits` locally (`python3 -B -m carbon.jax_exam_v3.cli preflight --spec-dir kits ...`).",
        ),
        _e(
            "v3_train_npz_missing",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Public training dataset `train.npz` referenced by `exam_v3.json` is missing from the kit folder.",
            "Restore `kits/<challenge_slug>/train.npz` via `git checkout -- kits/`.",
        ),
        _e(
            "v3_refused",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Generic Carbon-JAX v3 contract refusal wrapper.",
            "Run `python3 -B -m carbon.jax_exam_v3.cli preflight --spec-dir kits ...` locally to view the specific underlying error code(s).",
        ),
        _e(
            "v3_invalid_u_scales",
            "validator_internal",
            "VALIDATOR_INFRA_NOT_CHARGED",
            _INFRA,
            "Validator `seal-pack` error: `u_scales` vector non-positive or wrong dimension.",
            "Validator pack-authoring check only (never triggered by miner recipes).",
        ),
        _e(
            "v3_invalid_tangent_pairs",
            "validator_internal",
            "VALIDATOR_INFRA_NOT_CHARGED",
            _INFRA,
            "Validator `seal-pack` error: paired-tangent finite-difference metadata malformed.",
            "Validator pack-authoring check only (never triggered by miner recipes).",
        ),
        _e(
            "v3_no_admitted_cells",
            "validator_internal",
            "VALIDATOR_INFRA_NOT_CHARGED",
            _INFRA,
            "Validator `seal-pack` error: zero cells cleared the `h_min` headroom bar.",
            "Validator pack-authoring check only.",
        ),
        _e(
            "v3_seal_requires_zero_panel",
            "validator_internal",
            "VALIDATOR_INFRA_NOT_CHARGED",
            _INFRA,
            "Validator `seal-pack` error: at least 2 zero-panel anchor baselines are required.",
            "Validator pack-authoring check only.",
        ),
        _e(
            "v3_invalid_d_h_max",
            "recipe_and_budgets",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "`PolicySpec` controller latent state dimension exceeded `d_h_max`.",
            "Keep `init_policy` state vector length within `1 <= d_h <= d_h_max`.",
        ),
        _e(
            "v3_invalid_delay_steps",
            "validator_internal",
            "VALIDATOR_INFRA_NOT_CHARGED",
            _INFRA,
            "Invalid `delay_steps` in `PolicySpec` exam definition.",
            "Use the official `exam_v3.json` shipped in `kits/`.",
        ),
        _e(
            "v3_policy_plant_missing",
            "validator_internal",
            "VALIDATOR_INFRA_NOT_CHARGED",
            _INFRA,
            "`PolicySpec` closed-loop plant plugin missing.",
            "Validator exam configuration check only.",
        ),
        _e(
            "v3_policy_nondeterministic",
            "smooth_jaxpr_and_trust",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "`PolicySpec` `init_policy`/`act` produced non-deterministic outputs across repeated calls.",
            "Remove any PRNG or stateful side effects from `init_policy` and `act`.",
        ),
        _e(
            "v3_policy_rollout_nonfinite",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Closed-loop `PolicySpec` rollout produced `NaN`/`Inf` control actions or plant states.",
            "Bound control outputs smoothly into `u_bounds` using `lo + 0.5 * (hi - lo) * (1.0 + jnp.tanh(...))`.",
        ),
        _e(
            "v3_physics_law_closed_loop_unstable",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Closed-loop `PolicySpec` controller destabilized the plant beyond safety limits.",
            "Add dissipative derivative/integral damping and respect actuator saturation bounds.",
        ),
        _e(
            "v3_physics_law_actuator_saturation_violation",
            "physics_law",
            "MINER_FIX_REQUIRED",
            _NO_CHARGE,
            "Control command exceeded actuator physical saturation bounds.",
            "Map raw policy outputs smoothly into `[u_lo, u_hi]` via scaled `jnp.tanh`.",
        ),
        # Future / Shelf Door Physics-Law Codes (Doors 5–8 pre-registered in build_refusal_v2)
        *[
            _e(
                shelf_code,
                "physics_law",
                "MINER_FIX_REQUIRED",
                _NO_CHARGE,
                shelf_desc,
                "Run `python3 -B -m carbon.jax_exam_v3.cli preflight --spec-dir kits ...` locally and parameterize positive/ordered physical quantities structurally via `jax.nn.softplus`.",
            )
            for shelf_code, shelf_desc in (
                (
                    "v3_physics_law_cowos_below_inlet",
                    "CoWoS cold-plate temperature dropped below coolant inlet temperature.",
                ),
                (
                    "v3_physics_law_cowos_flow_monotonicity",
                    "CoWoS pressure drop or cooling violated coolant flow monotonicity.",
                ),
                (
                    "v3_physics_law_cowos_nonfinite",
                    "CoWoS forward pass emitted non-finite outputs on law probes.",
                ),
                (
                    "v3_physics_law_cowos_peak_below_mean",
                    "CoWoS hotspot peak temperature dropped below die mean temperature.",
                ),
                (
                    "v3_physics_law_cowos_positivity",
                    "CoWoS pressure drop or thermal resistance went negative.",
                ),
                (
                    "v3_physics_law_cowos_power_and_bleed_monotonicity",
                    "CoWoS temperature violated die/HBM power heating monotonicity.",
                ),
                (
                    "v3_physics_law_cowos_tim_resistance_monotonicity",
                    "CoWoS junction temperature failed to increase with TIM resistance.",
                ),
                (
                    "v3_physics_law_decay_nonfinite",
                    "Transient decay rollout produced non-finite values.",
                ),
                (
                    "v3_physics_law_decay_not_contractive",
                    "Zero-drive transient state failed contractive energy decay.",
                ),
                (
                    "v3_physics_law_decay_not_settled",
                    "Zero-drive transient trajectory failed to settle near equilibrium.",
                ),
                (
                    "v3_physics_law_decay_unbounded",
                    "Transient rollout exceeded physical state bounds.",
                ),
                (
                    "v3_physics_law_endwinding_ac_dc_hierarchy",
                    "3D End-Winding AC resistance fell below DC resistance (`R_ac < R_dc`).",
                ),
                (
                    "v3_physics_law_endwinding_fraction_bounds",
                    "3D End-Winding loss fraction fell outside `(0, 1)`.",
                ),
                (
                    "v3_physics_law_endwinding_freq_eddy_monotonicity",
                    "3D End-Winding AC eddy loss failed frequency monotonicity.",
                ),
                (
                    "v3_physics_law_endwinding_joule_monotonicity",
                    "3D End-Winding temperature failed current-squared Joule heating monotonicity.",
                ),
                (
                    "v3_physics_law_endwinding_nonfinite",
                    "3D End-Winding forward pass emitted non-finite outputs.",
                ),
                (
                    "v3_physics_law_endwinding_potting_conduction",
                    "3D End-Winding peak temperature failed to decrease with higher potting conductivity.",
                ),
                (
                    "v3_physics_law_endwinding_thermal_hierarchy",
                    "3D End-Winding hotspot peak fell below slot mean or housing temperature.",
                ),
                (
                    "v3_physics_law_flexspline_cam_ovalization",
                    "Flexspline radial deflection/stress failed wave-generator cam ovalization monotonicity.",
                ),
                (
                    "v3_physics_law_flexspline_nonfinite",
                    "Flexspline forward pass emitted non-finite outputs.",
                ),
                (
                    "v3_physics_law_flexspline_positivity",
                    "Flexspline stiffness, stress, or buckling load went non-positive.",
                ),
                (
                    "v3_physics_law_flexspline_torque_buckling_windup",
                    "Flexspline torsional windup or buckling margin violated transmitted torque monotonicity.",
                ),
                (
                    "v3_physics_law_flexspline_wall_stiffness",
                    "Flexspline torsional stiffness failed cup wall-thickness monotonicity.",
                ),
                (
                    "v3_physics_law_warpage_hotspot_rtim_hierarchy",
                    "Package warpage hotspot temperature/R_tim violated hierarchy.",
                ),
                (
                    "v3_physics_law_warpage_liftoff_bounds",
                    "Package warpage corner liftoff fraction fell outside `[0, 1]`.",
                ),
                (
                    "v3_physics_law_warpage_nonfinite",
                    "Package warpage forward pass emitted non-finite outputs.",
                ),
                (
                    "v3_physics_law_warpage_positivity",
                    "Package warpage stress, bow magnitude, or R_tim went negative.",
                ),
                (
                    "v3_physics_law_warpage_preload_compression",
                    "Package warpage TIM liftoff failed to decrease under higher clamping preload.",
                ),
                (
                    "v3_physics_law_warpage_stress_negative",
                    "Package warpage von Mises stress went negative.",
                ),
                (
                    "v3_physics_law_warpage_thermal_excursion",
                    "Package warpage bow failed to scale with delta-T excursion.",
                ),
                (
                    "v3_physics_law_warpage_tim_degradation",
                    "Package warpage junction temperature failed to reflect TIM degradation.",
                ),
            )
        ],
    ]
)


def explain(code: str) -> RefusalGuideEntry:
    """Return an actionable `RefusalGuideEntry` for any refusal or gate code (never raises)."""
    clean = (code or "").strip()
    if ":" in clean and clean.split(":", 1)[0] in CATALOG:
        clean = clean.split(":", 1)[0]
    if " at " in clean and clean.split(" at ", 1)[0] in CATALOG:
        clean = clean.split(" at ", 1)[0]
    if clean in CATALOG:
        return CATALOG[clean]
    if clean.startswith("v3_disallowed_op_"):
        op = clean[len("v3_disallowed_op_") :]
        return RefusalGuideEntry(
            code=clean,
            layer="smooth_jaxpr_and_trust",
            fault="MINER_FIX_REQUIRED",
            quota_impact=_NO_CHARGE,
            what_failed=f"Graph uses non-smooth / discrete JAX primitive `{op}`, which is blocked by the Smooth-Jaxpr static audit.",
            how_to_fix="Replace piecewise branching, casting, rounding, or sorting with C^infinity smooth primitives (`jnp.tanh`, `jax.nn.sigmoid`, `jax.nn.softplus`, `jax.nn.silu`, `jax.nn.softmax`).",
        )
    if clean.startswith(("v3_physics_law_", "law_")):
        return RefusalGuideEntry(
            code=clean,
            layer="physics_law",
            fault="MINER_FIX_REQUIRED",
            quota_impact=_NO_CHARGE,
            what_failed=f"Model violated domain physical conservation/monotonicity invariant `{clean}` on off-bank audit probes.",
            how_to_fix="Run `python3 -B -m carbon.jax_exam_v3.cli preflight --spec-dir kits --challenge <ID> --version <VER> --kit <KIT>` locally to inspect `Laws: margins=...` and enforce positivity/monotonicity structurally with `jax.nn.softplus`.",
        )
    if clean.startswith("fee_"):
        return RefusalGuideEntry(
            code=clean,
            layer="fee_and_signer",
            fault="MINER_FIX_REQUIRED",
            quota_impact=_NO_CHARGE,
            what_failed=f"Submission fee preflight or chain-burn check returned `{clean}`.",
            how_to_fix="Ensure `carbon-miner-signer --wallet <W> --hotkey <H> --enable-fee-burns finney` is running on a funded SN116 hotkey and submit via `scripts/submit_v3_mainnet.py`.",
        )
    if clean.startswith(("construction_", "campaign_")):
        return RefusalGuideEntry(
            code=clean,
            layer="staging_and_quota",
            fault="MINER_FIX_REQUIRED",
            quota_impact=_NO_CHARGE,
            what_failed=f"Door intake or workspace staging check returned `{clean}`.",
            how_to_fix="Update to latest `main` (`git pull origin main`), re-export your envelope via `export_submission_envelope_v3.py`, and keep your persistent `--state-dir` (or pass `--expected-manifest-digest` if `--state-dir` was deleted).",
        )
    return RefusalGuideEntry(
        code=clean or "unspecified",
        layer="unknown",
        fault="MINER_FIX_REQUIRED",
        quota_impact=_NO_CHARGE,
        what_failed=f"Submission or preflight returned refusal code `{clean or 'unspecified'}`.",
        how_to_fix="Run `python3 -B -m carbon.jax_exam_v3.cli preflight` locally to reproduce and see `REFUSAL_CODES_V3.md` for full diagnostics.",
    )


def format_actionable_box(
    code: str, detail: str | None = None, retry: dict | None = None
) -> str:
    """Format a multi-line terminal banner explaining a refusal code and how to fix it."""
    entry = explain(code)
    lines = [
        f"┌── [SN116 Refusal Diagnosis] {entry.code} ──────────────────────────────",
        f"│ Stage / Fault : {entry.layer} ({entry.fault})",
        f"│ Quota & Fee   : {entry.quota_impact}",
        f"│ What Failed   : {entry.what_failed}",
    ]
    if detail:
        lines.append(f"│ Measured Detail: {detail}")
    if retry:
        msg = retry.get("message")
        nxt = retry.get("next_utc") or retry.get("retry_after_s")
        if msg:
            lines.append(f"│ Door Message  : {msg}")
        if nxt is not None:
            lines.append(
                f"│ Retry Window  : {nxt} (next_block={retry.get('next_block')})"
            )
    lines.append(f"│ How To Fix    : {entry.how_to_fix}")
    lines.append(
        "└────────────────────────────────────────────────────────────────────────"
    )
    return "\n".join(lines)


def v3_candidate_refused_codes() -> tuple[str, ...]:
    """Every `v3_*` and `law_*` candidate build/law refusal code that MUST map to `REFUSED` (never `GAP`)."""
    codes = {
        code
        for code, entry in CATALOG.items()
        if entry.fault == "MINER_FIX_REQUIRED" and code.startswith(("v3_", "law_"))
    }
    return tuple(sorted(codes))


def render_markdown_guide() -> str:
    """Render the complete public `REFUSAL_CODES_V3.md` reference document from `CATALOG`."""
    sections = [
        ("intake_and_setup", "1. Client Setup, Door Discovery & Version Lifecycle"),
        ("staging_and_quota", "2. Level-4 Graph Staging, Quotas & Duplicate Checks"),
        ("fee_and_signer", "3. Submission Fees & `carbon-miner-signer`"),
        (
            "recipe_and_budgets",
            "4. Recipe Structure, Training `CONFIG` & Resource Budgets",
        ),
        (
            "smooth_jaxpr_and_trust",
            "5. `Smooth-Jaxpr` Allowlist, $C^1$ Differentiability & Self-Trust Isolation",
        ),
        ("physics_law", "6. Per-Challenge Physical Conservation & Monotonicity Laws"),
        (
            "official_exam_gate",
            "7. Official Hidden-Exam Grading Statuses & Gate Failure Reasons",
        ),
    ]
    out: list[str] = [
        "# SN116 `Carbon-JAX v3 / v3.2` Complete Refusal & Gate Failure Action Guide",
        "",
        f"Every refusal and gate status on Subnet 116 (`finney`, `netuid 116`) maps to a deterministic, closed code (`{sum(1 for e in CATALOG.values() if e.layer != 'validator_internal')}` miner-facing refusal & status codes explained below; `{len(CATALOG)}` entries in `refusal_catalog_v3.CATALOG` including `{sum(1 for e in CATALOG.values() if e.layer == 'validator_internal')}` internal validator pack-seal checks; `304` total registered codes in `build_refusal_v2.CODES`).",
        "",
        "### Instant CLI Lookup & Local Pre-Check (Zero TAO / Zero Quota Used)",
        "```bash",
        "# Explain any refusal or gate code directly in your terminal:",
        "python3 -B -m carbon.jax_exam_v3.cli explain-refusal <CODE>",
        "",
        "# Catch Smooth-Jaxpr, budget, gradient, latency & off-bank physics-law refusals locally BEFORE paying a fee (validator trains on RTX A6000 + times on reference CPU):",
        "PYTHONDONTWRITEBYTECODE=1 python3 -B -m carbon.jax_exam_v3.cli preflight \\",
        "  --spec-dir kits --challenge <CHALLENGE_ID> --version <VERSION> --kit <KIT_DIR>",
        "```",
        "",
        "### Fee & Daily Quota Rule at a Glance",
        "| Outcome Category | Examples | Daily Exam Quota Used? | Submission Fee Impact |",
        "| :--- | :--- | :---: | :--- |",
        "| **Pre-Admission / Setup / Staging / Busy** | `version_closed`, `door_updating`, `hotkey_submission_waiting`, `construction_source_reference_mismatch` | **0 tries** | **0 TAO** (refused before fee commit; unspent burns auto-reuse) |",
        "| **Build / Smooth-Jaxpr / Budget / Physics-Law Refusal** | `v3_disallowed_op_*`, `v3_c1_taylor_failed`, `v3_max_nodes_exceeded`, `v3_physics_law_*`, `law_*` | **0 tries** (`RELEASED`) | **`0.0125 TAO` credited (`CREDIT_AVAILABLE`)** — auto-applied on your next submit to the same challenge after changing `>= 1` `CONFIG` setting or graph node |",
        "| **Validator Infrastructure Fault** | `FAILED_INFRA`, `direct_provider_owner_set_aside`, `fee_verifier_unavailable` | **0 tries** | **Not charged** (credit preserved or auto-retried) |",
        "| **Official Hidden-Exam Grade** | `IMPROVED`, `NO_IMPROVEMENT`, `GATE_FAILED`, `CANDIDATE_INVALID`, `LEG_MINIMUM_FAILED` | **1 try** | Normal counted official evaluation |",
        "",
        "---",
        "",
        "## Quick Copy-Paste Smooth-Jaxpr Replacements",
        "",
        "```python",
        "# 1. Lower bound x >= floor (replaces jnp.maximum / jax.nn.relu -> fixes v3_disallowed_op_clamp):",
        "x_pos = floor + jax.nn.softplus(beta * (x - floor)) / beta",
        "",
        "# 2. Two-sided box [lo, hi] (replaces jnp.clip -> fixes v3_disallowed_op_clamp):",
        "x_box = lo + 0.5 * (hi - lo) * (1.0 + jnp.tanh((x - 0.5 * (lo + hi)) / (0.5 * (hi - lo))))",
        "",
        "# 3. Smooth branch (replaces jnp.where(x > c, a, b) -> fixes v3_disallowed_op_cmp_select_n):",
        "w = jax.nn.sigmoid(k * (x - c))  # keep slope moderate: k in [2.0, 12.0]",
        "y = w * a + (1.0 - w) * b",
        "",
        "# 4. Smooth absolute value / Euclidean norm (replaces jnp.abs / unguarded sqrt -> fixes v3_c1_taylor_failed & v3_grad_nonfinite):",
        "abs_x = jnp.sqrt(x * x + 1e-8)",
        "",
        "# 5. Algebraic ordering y_1 <= y_2 <= y_3 (replaces jnp.sort -> fixes modal order G3, peak >= mean, B_p5 >= B_min):",
        "y_2 = y_1 + jax.nn.softplus(raw_delta_2)",
        "",
        "# 6. Exact J=0 phase-angle invariance (fixes motor_zero_j_angle_invariance & actuator_zero_j_gamma_invariance):",
        "j_d, j_q = -j_cmd * jnp.sin(angle_rad), j_cmd * jnp.cos(angle_rad)  # NEVER pass raw angle_rad directly!",
        "```",
        "",
        "---",
        "",
    ]
    for layer_key, title in sections:
        entries = [e for e in CATALOG.values() if e.layer == layer_key]
        out.append(f"## {title}")
        out.append("")
        out.append("| Code | Fault / Quota | What Failed | Actionable Fix |")
        out.append("| :--- | :--- | :--- | :--- |")
        for e in entries:
            wf = e.what_failed.replace("|", "\\|")
            hf = e.how_to_fix.replace("|", "\\|")
            fq = f"`{e.fault}`<br>{e.quota_impact}".replace("|", "\\|")
            out.append(f"| `{e.code}` | {fq} | {wf} | {hf} |")
        out.append("")
        if layer_key == "physics_law":
            out.extend(
                [
                    "### Cold-Plate `1.2` and Actuator `2.0`: version-specific checks",
                    "",
                    "On `ai-coldplate-nextstate-twin` `1.2` and `coupled-actuator-nextstate-twin` `2.0`, the active physical-law plugin checks are:",
                    "",
                    "| Code | Cold-Plate `1.2` / Actuator `2.0` check | Actionable Fix |",
                    "| :--- | :--- | :--- |",
                    "| `v3_physics_law_coldplate_qdeim_pin_above_peak` | Cold-Plate 1.2: a Q-DEIM pin temperature `y[7..10]` (`t_qdeim_pin0_c`..`t_qdeim_pin3_c`) exceeded `t_junction_peak_c` by more than `1.0 °C`. | Build each pin as `t_junction_peak_c - jax.nn.softplus(...)` so it cannot exceed the junction peak. |",
                    "| `v3_physics_law_coldplate_flow_junction_cooling`, `..._flow_delta_p_monotonicity`, `..._flow_margin_monotonicity` | Cold-Plate 1.2: raising coolant flow from `1.0` to `4.5 LPM` (at `75 W/rail`, `32 °C` inlet) failed to lower `t_junction_peak_c` by more than `0.1 °C`, raise `delta_p_kpa` by more than `0.2 kPa`, or raise `t_channel_margin_min_c` by more than `0.05 °C`. | Make flow enter the convective resistance and pressure drop with the right sign. |",
                    "| `v3_physics_law_coldplate_power_heating_monotonicity`, `..._power_margin_monotonicity` | Cold-Plate 1.2: raising rail power from `8` to `150 W/rail` failed to raise `t_junction_peak_c` by more than `1.0 °C` or lower `t_channel_margin_min_c` by more than `0.5 °C`. | Drive the thermal state from the rail-power inputs `u_t[2..5]`. |",
                    "| `v3_physics_law_coldplate_preload_bow_penalty` | Cold-Plate 1.2: raising `theta[10]` (`r_contact_mm2_k_w`) from `8` to `80 K*mm^2/W` and `theta[11]` (`corner_liftoff_fraction`) from `0.01` to `0.30` failed to raise `t_junction_peak_c` by more than `0.2 °C` and `dt_tim_bow_penalty_c` by more than `0.05 °C`. | Route `r_contact_mm2_k_w` and `corner_liftoff_fraction` into the TIM resistance and bow penalty. |",
                    "| `law_nonfinite_or_shape` | Actuator 2.0: `NaN`/`Inf`, or a rollout shape other than `(64, 64, 11)`. | Bounded state updates; return all `11` outputs per step. |",
                    r"| `law_passivity_violated` | Actuator 2.0: from rest with zero drive, `\|omega_r_rad_s\|` exceeded `20` or `\|torque_out_nm\|` exceeded `10`. | Damp the rest state; no self-excitation without input. |",
                    "| `law_thermal_monotonicity` | Actuator 2.0: `i_d = -10 A`, `i_q = +38 A` failed to raise `t_endwinding_rtd_c` above quiescent at step `64`. | Feed copper loss (`i_d^2 + i_q^2`) into the end-winding temperature state. |",
                    "| `law_velocity_polarity` | Actuator 2.0: `i_q = +26 A` vs `-26 A` failed to give a mean `omega_r_rad_s` gap above `1.0 rad/s` over steps `8..63`. | Make shaft speed follow the sign of `i_q`. |",
                    "| `law_torque_polarity` | Actuator 2.0: the same probe failed to give a mean `torque_out_nm` gap above `1.0 N*m`, or an `m_mount_y_nm` gap above `0.5 N*m` in size. | Make output torque and the mount moment follow the sign of `i_q`. |",
                    "",
                ]
            )
    return "\n".join(out)


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--write-md":
        for target in sys.argv[2:]:
            p = Path(target)
            p.write_text(render_markdown_guide(), encoding="utf-8")
            print(f"Wrote {p} ({p.stat().st_size} bytes, {len(CATALOG)} codes)")
    elif len(sys.argv) >= 2:
        code = sys.argv[1]
        print(format_actionable_box(code))
    else:
        print(
            json.dumps(
                {
                    "n_codes": len(CATALOG),
                    "v3_candidate_codes": len(v3_candidate_refused_codes()),
                }
            )
        )
