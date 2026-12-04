"""The fee indexer reads a poll's blocks over ONE connection (e2a, 29 Nov 2026: registry-a 15750, door-code agreed).

During catch-up the door opened one fresh connection per block, up to a batch a poll, and polls failed against the
public endpoint while a 2-block read in a fresh process worked. Claims: a poll reads its batch with one range call and
never a per-block connect when the range works; a failing range falls back to the old per-block path (never worse);
a failure keeps the exception TYPE in a closed code, never its message. Synthetic chain only.
"""

from __future__ import annotations

import pytest

from carbon.chain.fee_burns import (
    ChainFeeBurnReader,
    FeeBurnUnavailable,
    FinalizedBurnIndexer,
)
from carbon.challenge_validator.submission_fee import FeeLedger
from tests.cpu.test_chain_fee_burns import BHASH, CONTEXT, GENESIS, _burn_events

HEAD = 140


def _ledger(tmp_path):
    return FeeLedger(
        tmp_path / "fees.sqlite3", expected_netuid=116, expected_genesis_hash=GENESIS
    )


def _reader(calls, *, range_works=True, connect_limit=2):
    """A chain where each block read is a fresh connection that fails after ``connect_limit`` in one poll, and a range
    read is one connection that works (or fails, ``range_works`` False)."""
    blocks = {120: _burn_events(idx=1)}

    async def fetch_head(_ctx):
        return HEAD

    async def fetch_block(_ctx, block):
        calls.append(("block", block))
        if sum(1 for kind, _b in calls if kind == "block") > connect_limit:
            raise ConnectionResetError("too many connections")
        return HEAD, BHASH, blocks.get(block, [])

    async def fetch_range(_ctx, start, end):
        calls.append(("range", (start, end)))
        if not range_works:
            raise TimeoutError("range")
        return HEAD, {b: (BHASH, blocks.get(b, [])) for b in range(start, end + 1)}

    return ChainFeeBurnReader(
        CONTEXT, fetch_block=fetch_block, fetch_head=fetch_head, fetch_range=fetch_range
    )


def _indexer(reader, ledger, logs):
    indexer = FinalizedBurnIndexer(
        reader,
        ledger,
        max_lookback_blocks=100,
        max_batch_blocks=32,
        log_fn=lambda event, **fields: logs.append((event, fields)),
    )
    ledger.advance_indexer_cursor(100)
    return indexer


def test_a_catch_up_poll_reads_its_batch_over_one_connection(tmp_path):
    calls, logs = [], []
    ledger = _ledger(tmp_path)
    indexer = _indexer(_reader(calls), ledger, logs)
    assert indexer.poll_once() == 32
    assert calls == [("range", (101, 132))]  # one connection, no per-block connect
    assert ledger.indexer_cursor() == 132
    assert all(ledger.is_block_indexed(b) for b in range(101, 133))
    assert indexer.poll_once() == 8  # the rest up to the head, again one range
    assert calls[-1] == ("range", (133, 140))
    assert ledger.is_block_indexed(120)
    assert indexer.consecutive_failures == 0


def test_a_failing_range_falls_back_to_the_per_block_path(tmp_path):
    calls, logs = [], []
    ledger = _ledger(tmp_path)
    reader = _reader(calls, range_works=False, connect_limit=100)
    indexer = _indexer(reader, ledger, logs)
    assert indexer.poll_once() == 32
    assert [kind for kind, _b in calls].count("block") == 32
    fallback = {"error": "fee_range_events_failed:TimeoutError"}
    assert ("fee_indexer_range_fallback", fallback) in logs


def test_a_failure_keeps_the_exception_type_never_its_text(tmp_path):
    calls, logs = [], []
    reader = _reader(calls, range_works=False, connect_limit=0)
    with pytest.raises(FeeBurnUnavailable) as failed:
        reader.read_block(101)
    assert str(failed.value) == "fee_block_events_failed:ConnectionResetError"
    assert "too many" not in str(failed.value)
    with pytest.raises(FeeBurnUnavailable) as ranged:
        reader.read_blocks_range(101, 105)
    assert str(ranged.value) == "fee_range_events_failed:TimeoutError"
    # the old path's cause, as on e2a: per-block connects past the limit fail the poll and the next tick retries
    ledger = _ledger(tmp_path)
    indexer = _indexer(_reader([], range_works=False, connect_limit=2), ledger, logs)
    with pytest.raises(FeeBurnUnavailable):
        indexer.poll_once()
    # the per-block path's progress is kept (blocks 101 and 102 read), and the next tick retries from 103
    assert ledger.indexer_cursor() == 102
    assert ledger.is_block_indexed(102) and not ledger.is_block_indexed(103)
