"""The public, read-only submission burn aggregate document: ``GET /carbon/v1/fees/<challenge_id>``.

Exposes ONLY closed aggregate counts of finalized paid on-chain burns for this door's Challenge — never any hotkey,
coldkey, extrinsic id, task id, recipe, score, or per-submission timing:

- ``schema``: ``"carbon.fees.public.v1"``;
- ``netuid``: subnet integer (``1..65535``);
- ``challenge_id``, ``challenge_version``: this door's Challenge identity;
- ``all_time`` and ``exam``: closed buckets ``{paid_burns, unique_miners, tao_burned_rao, alpha_burned_rao}`` of
  non-negative integers (with ``unique_miners <= paid_burns`` and ``exam[k] <= all_time[k]``);
- ``latest_burn_block``: highest finalized block carrying an observed burn for this Challenge, or ``null`` when
  ``all_time.paid_burns == 0``;
- ``as_of``: UTC ISO-8601 timestamp (seconds precision, ``YYYY-MM-DDTHH:MM:SSZ``).

A door that serves no burn aggregate answers 404; a reader that fails or produces any value outside the closed shape
answers 503, never a partial document. Pure: the receiver supplies a ``view`` whose ``snapshot()`` returns raw totals.
"""

from __future__ import annotations

import datetime
import json
import re

SCHEMA = "carbon.fees.public.v1"
PATH = "/carbon/v1/fees/"
MAX_BYTES = 4096

FIELDS = frozenset(
    {
        "schema",
        "netuid",
        "challenge_id",
        "challenge_version",
        "all_time",
        "exam",
        "latest_burn_block",
        "as_of",
    }
)
BUCKET_FIELDS = frozenset(
    {
        "paid_burns",
        "unique_miners",
        "tao_burned_rao",
        "alpha_burned_rao",
    }
)

MAX_COUNT = 10**9
MAX_RAO = 9_007_199_254_740_991  # Number.MAX_SAFE_INTEGER for exact JS parity
MAX_BLOCK = 10**12
_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}\Z", re.ASCII)
_VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}\Z", re.ASCII)
_UTC = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z\Z", re.ASCII)


def _is_int(value: object) -> bool:
    return type(value) is int


def _utc(now: datetime.datetime | str | None) -> str:
    if now is None:
        now = datetime.datetime.now(datetime.timezone.utc)
    if isinstance(now, datetime.datetime):
        stamp = now.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    elif type(now) is str:
        stamp = now
    else:
        raise ValueError("fees_public_invalid_time")
    if _UTC.fullmatch(stamp) is None:
        raise ValueError("fees_public_invalid_time")
    return stamp


def _check_bucket(raw: object) -> dict[str, int]:
    if type(raw) is not dict or set(raw) != BUCKET_FIELDS:
        raise ValueError("fees_public_invalid_bucket")
    paid = raw["paid_burns"]
    miners = raw["unique_miners"]
    tao_rao = raw["tao_burned_rao"]
    alpha_rao = raw["alpha_burned_rao"]
    if (
        not _is_int(paid)
        or not _is_int(miners)
        or not _is_int(tao_rao)
        or not _is_int(alpha_rao)
        or paid < 0
        or paid > MAX_COUNT
        or miners < 0
        or miners > paid
        or tao_rao < 0
        or tao_rao > MAX_RAO
        or alpha_rao < 0
        or alpha_rao > MAX_RAO
    ):
        raise ValueError("fees_public_invalid_bucket_values")
    if paid == 0 and (tao_rao != 0 or alpha_rao != 0):
        raise ValueError("fees_public_zero_burns_nonzero_rao")
    return {
        "paid_burns": paid,
        "unique_miners": miners,
        "tao_burned_rao": tao_rao,
        "alpha_burned_rao": alpha_rao,
    }


def document(
    snapshot: object,
    challenge: object,
    now: datetime.datetime | str | None = None,
) -> dict[str, object]:
    """Validate ``snapshot`` and build the closed ``carbon.fees.public.v1`` document for ``challenge``."""
    if type(snapshot) is not dict:
        raise ValueError("fees_public_invalid_snapshot")
    expected = {"netuid", "all_time", "exam", "latest_burn_block"}
    optional = {"as_of"}
    if not expected <= set(snapshot) <= expected | optional:
        raise ValueError("fees_public_invalid_snapshot_fields")

    cid = getattr(challenge, "challenge_id", None)
    cver = getattr(challenge, "version", None)
    if (
        type(cid) is not str
        or _ID.fullmatch(cid) is None
        or type(cver) is not str
        or _VERSION.fullmatch(cver) is None
    ):
        raise ValueError("fees_public_invalid_challenge")

    netuid = snapshot["netuid"]
    if not _is_int(netuid) or not (1 <= netuid <= 65535):
        raise ValueError("fees_public_invalid_netuid")

    all_time = _check_bucket(snapshot["all_time"])
    exam = _check_bucket(snapshot["exam"])
    for key in BUCKET_FIELDS:
        if exam[key] > all_time[key]:
            raise ValueError("fees_public_exam_exceeds_all_time")

    latest = snapshot["latest_burn_block"]
    if all_time["paid_burns"] == 0:
        if latest is not None:
            raise ValueError("fees_public_unexpected_latest_block")
    else:
        if not _is_int(latest) or not (1 <= latest <= MAX_BLOCK):
            raise ValueError("fees_public_invalid_latest_block")

    stamp = _utc(snapshot["as_of"] if "as_of" in snapshot and now is None else now)
    out: dict[str, object] = {
        "schema": SCHEMA,
        "netuid": netuid,
        "challenge_id": cid,
        "challenge_version": cver,
        "all_time": all_time,
        "exam": exam,
        "latest_burn_block": latest,
        "as_of": stamp,
    }
    if set(out) != FIELDS:
        raise ValueError("fees_public_field_mismatch")
    encoded = json.dumps(out, separators=(",", ":"), ensure_ascii=True)
    if len(encoded.encode("ascii")) > MAX_BYTES:
        raise ValueError("fees_public_too_large")
    return out


def serve(
    view: object,
    challenge: object,
    now: datetime.datetime | str | None = None,
) -> tuple[int, dict[str, object]]:
    """Answer ``(status, body)`` for ``GET /carbon/v1/fees/<challenge_id>``; never raises."""
    if view is None:
        return 404, {"error": "fees_not_served"}
    try:
        snap_fn = getattr(view, "snapshot", None)
        raw = snap_fn() if callable(snap_fn) else view() if callable(view) else None
        if raw == "NOT_SERVED":
            return 404, {"error": "fees_not_served"}
        if raw is None:
            return 503, {"error": "fees_unavailable"}
        return 200, document(raw, challenge, now=now)
    except Exception:  # noqa: BLE001 - fail closed without leaking internal details
        return 503, {"error": "fees_unavailable"}
