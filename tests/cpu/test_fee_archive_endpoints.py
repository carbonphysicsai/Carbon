"""The fee indexer's archive endpoints (fee review finding 7, infra 16615, door-code 16618).

Claims:
- the operator's keyed archive endpoints come from a root-only file named by path, never from `receiver.json` text;
  any doubt about the file refuses with a closed code that holds none of its text;
- a door's list is the registered (or configured) archives, then the keyed ones, in order, none twice; an empty list
  on finney refuses (a mainnet fee door always reads past pruning);
- every fee read's RPC client uses that list, in order, as its primary fallback AND its archive set;
- an indexer stalled for more than 256 blocks catches up over its next polls with no failure;
- a log line names an endpoint by host only (a keyed URL's path or query may hold the provider key).
Synthetic chain and files only; no network.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

from carbon.chain import fee_burns
from carbon.chain.fee_burns import (
    DEFAULT_ARCHIVE_ENDPOINTS,
    ChainFeeBurnReader,
    FinalizedBurnIndexer,
    archive_endpoints_from_file,
    door_archive_endpoints,
    endpoint_host,
)
from carbon.challenge_validator.submission_fee import FeeLedger
from tests.cpu.test_chain_fee_burns import BHASH, CONTEXT, GENESIS

KEYED = "wss://archive.provider.example/ws?apikey=SECRET-KEY-0001"
SECOND = "wss://second.provider.example:443"

posix_only = pytest.mark.skipif(
    not hasattr(os, "geteuid"), reason="file owner and mode checks are POSIX"
)


def _file(tmp_path, text, mode=0o600):
    path = tmp_path / "fee-archive-endpoints"
    path.write_text(text, encoding="ascii")
    os.chmod(path, mode)
    return path


@posix_only
def test_the_keyed_file_gives_its_endpoints_in_order(tmp_path):
    path = _file(tmp_path, f"# operator keyed archives\n{KEYED}\n\n{SECOND}\n")
    assert archive_endpoints_from_file(path) == (KEYED, SECOND)


@posix_only
@pytest.mark.parametrize(
    "text, mode",
    [
        (f"{KEYED}\n", 0o640),  # group may read the key
        (f"{KEYED}\n", 0o604),  # others may read the key
        ("ws://plain.provider.example:9944\n", 0o600),  # never unencrypted
        ("https://archive.provider.example\n", 0o600),
        (f"{KEYED} {SECOND}\n", 0o600),  # whitespace inside an entry
        (f"{KEYED}\n{KEYED}\n", 0o600),  # repeated
        ("# nothing but a comment\n", 0o600),  # no endpoint at all
        ("".join(f"wss://a{n}.example:443\n" for n in range(9)), 0o600),  # too many
    ],
)
def test_a_doubtful_file_refuses_and_never_echoes_its_text(tmp_path, text, mode):
    path = _file(tmp_path, text, mode)
    with pytest.raises(ValueError) as refused:
        archive_endpoints_from_file(path)
    assert str(refused.value) == "fee_archive_endpoints_file_invalid"
    assert "SECRET" not in str(refused.value) and "provider" not in str(refused.value)


@posix_only
def test_a_symlink_a_relative_path_a_large_or_non_ascii_file_refuses(tmp_path):
    real = _file(tmp_path, f"{KEYED}\n")
    link = tmp_path / "link"
    link.symlink_to(real)
    big = tmp_path / "big"
    big.write_bytes(b"wss://a.example:443\n" + b"#" * fee_burns.ARCHIVE_FILE_MAX_BYTES)
    os.chmod(big, 0o600)
    odd = tmp_path / "odd"
    odd.write_bytes("wss://ä.example:443\n".encode())
    os.chmod(odd, 0o600)
    for path in (link, "relative/fee-archive-endpoints", big, odd, tmp_path / "absent"):
        with pytest.raises(ValueError, match="fee_archive_endpoints_file_invalid"):
            archive_endpoints_from_file(path)


@posix_only
def test_a_door_list_is_the_registered_archives_then_the_keyed_ones(tmp_path):
    path = _file(tmp_path, f"{KEYED}\n{DEFAULT_ARCHIVE_ENDPOINTS['finney'][0]}\n")
    # registered first, then each keyed one not already listed
    assert door_archive_endpoints("finney", None, path) == (
        *DEFAULT_ARCHIVE_ENDPOINTS["finney"],
        KEYED,
    )
    # a configured list replaces the registered one; the file still appends
    assert door_archive_endpoints("finney", [SECOND], path) == (
        SECOND,
        KEYED,
        DEFAULT_ARCHIVE_ENDPOINTS["finney"][0],
    )
    # no file: as before
    assert (
        door_archive_endpoints("finney", None, None)
        == DEFAULT_ARCHIVE_ENDPOINTS["finney"]
    )
    # an explicit empty list on finney refuses; a keyed file makes it non-empty again
    with pytest.raises(ValueError, match="fee_archive_endpoints_empty_on_finney"):
        door_archive_endpoints("finney", [], None)
    assert door_archive_endpoints("finney", [], path)[0] == KEYED
    # testnet may run with none (unchanged)
    assert door_archive_endpoints("testnet", [], None) == ()


def test_every_fee_read_falls_back_to_the_archive_list_in_order():
    made = []

    def rpc(endpoint, **kwargs):
        made.append((endpoint, kwargs))
        return SimpleNamespace()

    bt = SimpleNamespace(RpcSubstrate=rpc)
    fee_burns._substrate(bt, CONTEXT, [KEYED, SECOND])
    fee_burns._substrate(bt, CONTEXT, None)
    (first, keyed), (_second, registered) = made
    assert first == CONTEXT.endpoint
    assert keyed["fallback_endpoints"] == [KEYED, SECOND]
    assert keyed["archive_endpoints"] == [KEYED, SECOND]
    assert keyed["retry_forever"] is False
    assert registered["fallback_endpoints"] == list(DEFAULT_ARCHIVE_ENDPOINTS["finney"])


def test_an_indexer_stalled_past_256_blocks_catches_up(tmp_path):
    """The e2a shape (a stall longer than a public node's pruning window): the cursor is 300 blocks behind the head;
    each poll reads its batch from the reader (whose RPC falls back to the archive list) up to the
    head."""
    head = 400
    ranges = []

    async def fetch_head(_ctx):
        return head

    async def fetch_block(_ctx, block):
        return head, BHASH, []

    async def fetch_range(_ctx, start, end):
        ranges.append((start, end))
        return head, {b: (BHASH, []) for b in range(start, end + 1)}

    reader = ChainFeeBurnReader(
        CONTEXT, fetch_block=fetch_block, fetch_head=fetch_head, fetch_range=fetch_range
    )
    ledger = FeeLedger(
        tmp_path / "fees.sqlite3", expected_netuid=116, expected_genesis_hash=GENESIS
    )
    indexer = FinalizedBurnIndexer(
        reader, ledger, max_lookback_blocks=1000, max_batch_blocks=32, log_fn=None
    )
    ledger.advance_indexer_cursor(head - 300)
    polls = 0
    while ledger.indexer_cursor() < head:
        assert indexer.poll_once() > 0
        polls += 1
        assert polls <= 10
    assert polls == 10  # 300 blocks in batches of 32
    assert ranges[0] == (101, 132) and ranges[-1] == (389, 400)
    assert all(ledger.is_block_indexed(b) for b in range(101, head + 1))
    assert indexer.consecutive_failures == 0


def test_a_log_names_an_endpoint_by_host_only():
    assert endpoint_host(KEYED) == "archive.provider.example"
    assert "SECRET" not in endpoint_host(KEYED)
    assert endpoint_host("not a url") == "unparsed"


def test_redaction_cuts_every_endpoint_url_to_its_host():
    text = f"ConnectionClosed: cannot reach {KEYED} (then '{SECOND}/x?token=T0K')"
    redacted = fee_burns.redact_endpoints(text)
    assert "SECRET" not in redacted and "T0K" not in redacted
    assert "apikey" not in redacted
    assert "wss://archive.provider.example" in redacted
    assert "wss://second.provider.example" in redacted
    assert fee_burns.redact_endpoints("no url here") == "no url here"


def test_an_error_quoting_a_keyed_url_never_reaches_the_journal(tmp_path):
    """review-c 17090: an SDK or socket error that quotes the dialled URL is logged and kept only as its host."""
    logs = []
    reader = ChainFeeBurnReader(CONTEXT, archive_endpoints=[KEYED])
    ledger = FeeLedger(
        tmp_path / "fees.sqlite3", expected_netuid=116, expected_genesis_hash=GENESIS
    )
    indexer = FinalizedBurnIndexer(
        reader,
        ledger,
        poll_interval_s=0.0,
        log_fn=lambda event, **fields: logs.append((event, fields)),
    )

    def failing_poll(**_kwargs):
        indexer._stop.set()  # one tick only
        raise ConnectionError(f"server rejected WebSocket connection: {KEYED}")

    indexer.poll_once = failing_poll
    indexer._loop()
    assert logs and logs[0][0] == "fee_indexer_poll_error"
    assert "SECRET" not in repr(logs)
    assert "SECRET" not in indexer.last_error
    assert "archive.provider.example" in indexer.last_error
    # the range fallback line goes through the same redaction
    indexer._emit_log("fee_indexer_range_fallback", error=f"x {KEYED}")
    assert "SECRET" not in repr(logs[-1])


def test_a_key_with_a_comma_bracket_or_brace_leaves_no_tail():
    """review-c 17139 (a): the URL token runs to whitespace or a quote only."""
    for key in ("K3Y,TAIL", "K3Y)TAIL", "K3Y]TAIL", "K3Y}TAIL"):
        text = f"error: wss://archive.provider.example/ws?apikey={key} rest"
        redacted = fee_burns.redact_endpoints(text)
        assert "TAIL" not in redacted and "K3Y" not in redacted
        assert redacted == "error: wss://archive.provider.example rest"


# -- the fee reader's primary endpoint on the host's own node (owner FEE-READER-PRIMARY-OWN-NODE-ARCHIVE-FALLBACK) --

OWN_NODE = "ws://127.0.0.1:9944"


def test_an_own_node_primary_is_dialled_first_for_head_reads():
    context = fee_burns.fee_reader_context(CONTEXT, OWN_NODE)
    # only the endpoint moves: the network, genesis (checked at every connect) and netuid stay the door's
    assert context.endpoint == OWN_NODE
    assert (context.network, context.genesis_hash, context.netuid) == (
        CONTEXT.network,
        CONTEXT.genesis_hash,
        CONTEXT.netuid,
    )
    dialled = []

    async def fetch_head(ctx):
        dialled.append(ctx.endpoint)
        return 7

    reader = ChainFeeBurnReader(context, fetch_head=fetch_head)
    assert reader.finalized_head() == 7
    assert dialled == [OWN_NODE]


def test_the_archive_stays_the_fallback_for_state_the_own_node_has_pruned():
    """The own node keeps ~256 blocks of state; a lookback past that (the default 21,600 blocks) reads the archive
    list, which the RPC client gets as both its fallback and its archive set behind the own node.
    """
    made = []

    def rpc(endpoint, **kwargs):
        made.append((endpoint, kwargs))
        return SimpleNamespace()

    archive = door_archive_endpoints("finney", None, None)
    context = fee_burns.fee_reader_context(CONTEXT, OWN_NODE)
    fee_burns._substrate(SimpleNamespace(RpcSubstrate=rpc), context, archive)
    ((first, kwargs),) = made
    assert first == OWN_NODE
    assert kwargs["fallback_endpoints"] == list(DEFAULT_ARCHIVE_ENDPOINTS["finney"])
    assert kwargs["archive_endpoints"] == list(DEFAULT_ARCHIVE_ENDPOINTS["finney"])
    assert OWN_NODE not in kwargs["archive_endpoints"]
    assert fee_burns.DEFAULT_MAX_LOOKBACK_BLOCKS == 21_600


@pytest.mark.parametrize(
    "value",
    [
        "wss://entrypoint-finney.opentensor.ai:443",
        "ws://10.0.0.5:9944",
        "ws://127.0.0.1",
        "http://127.0.0.1:9944",
        9944,
        "",
    ],
)
def test_a_primary_that_is_not_the_hosts_own_node_is_refused(
    tmp_path, monkeypatch, value
):
    with pytest.raises(ValueError, match="fee_primary_endpoint_not_own_node"):
        fee_burns.fee_reader_context(CONTEXT, value)
    from carbon.challenge_validator import direct_receiver
    from tests.cpu.test_direct_receiver import _config

    cfg = {**_config(tmp_path), "submission_fee_primary_endpoint": value}
    monkeypatch.setattr(direct_receiver, "private_json", lambda _: cfg)
    with pytest.raises(ValueError, match="own node"):
        direct_receiver.load_config(tmp_path / "config.json")


def test_no_primary_field_changes_nothing(tmp_path, monkeypatch):
    assert fee_burns.fee_reader_context(CONTEXT, None) is CONTEXT
    from carbon.challenge_validator import direct_receiver
    from tests.cpu.test_direct_receiver import _config

    cfg = _config(tmp_path)
    monkeypatch.setattr(direct_receiver, "private_json", lambda _: cfg)
    assert "submission_fee_primary_endpoint" not in direct_receiver.load_config(
        tmp_path / "config.json"
    )
    # an own-node value is accepted as is
    cfg = {**_config(tmp_path), "submission_fee_primary_endpoint": OWN_NODE}
    monkeypatch.setattr(direct_receiver, "private_json", lambda _: cfg)
    loaded = direct_receiver.load_config(tmp_path / "config.json")
    assert loaded["submission_fee_primary_endpoint"] == OWN_NODE


def test_the_door_hands_the_fee_reader_the_primary_context():
    """The receiver builds the fee reader from `fee_reader_context(network.context, <the field>)`, never from the
    bare network context, and logs the primary by host only."""
    import inspect
    import re

    from carbon.challenge_validator import direct_receiver

    source = inspect.getsource(direct_receiver)
    assert re.search(
        r'fee_reader_context\(\s*network\.context,\s*cfg\.get\("submission_fee_primary_endpoint"\)',
        source,
    )
    assert re.search(r"ChainFeeBurnReader\(\s*_fee_context,", source)
    assert "primary_host=endpoint_host(_fee_context.endpoint)" in source
