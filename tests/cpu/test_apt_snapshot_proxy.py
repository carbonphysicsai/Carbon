"""The worker-image build's apt snapshot proxy (scripts/dev/apt_snapshot_proxy.py) and what it must leave alone."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SNAP = "20261116T000000Z"


def _proxy():
    spec = importlib.util.spec_from_file_location(
        "apt_snapshot_proxy", ROOT / "scripts/dev/apt_snapshot_proxy.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_base_images_archive_urls_map_to_the_dated_snapshot():
    url = _proxy().snapshot_url
    root = "https://snapshot.ubuntu.com/ubuntu/" + SNAP + "/"
    assert url(
        "http://archive.ubuntu.com/ubuntu/dists/noble-updates/InRelease", SNAP
    ) == (root + "dists/noble-updates/InRelease")
    # apt percent-encodes `~` and `+` in package file names; they pass through unchanged
    pool = "pool/main/l/llvm-toolchain-20/libllvm20_20.1.2-0ubuntu1%7e24.04.3_amd64.deb"
    assert url("http://security.ubuntu.com/ubuntu/" + pool, SNAP) == root + pool


def test_anything_but_the_ubuntu_archive_is_refused():
    url = _proxy().snapshot_url
    for refused in (
        "http://pypi.org/simple/numpy/",
        "https://archive.ubuntu.com/ubuntu/dists/noble/InRelease",
        "http://archive.ubuntu.com/debian/dists/noble/InRelease",
        "http://archive.ubuntu.com:8080/ubuntu/dists/noble/InRelease",
        "http://archive.ubuntu.com/ubuntu/dists/noble/InRelease?x=1",
        "http://archive.ubuntu.com/ubuntu/../etc/passwd",
        "http://archive.ubuntu.com.evil.example/ubuntu/dists/noble/InRelease",
    ):
        assert url(refused, SNAP) is None, refused


def test_a_malformed_snapshot_is_refused_before_listening():
    run = subprocess.run(
        [
            sys.executable,
            "-I",
            str(ROOT / "scripts/dev/apt_snapshot_proxy.py"),
            "2026-11-16",
        ],
        capture_output=True,
        check=False,
        text=True,
        timeout=30,
    )
    assert run.returncode == 2 and run.stdout == ""


def test_the_proxy_is_not_a_worker_build_input():
    """It and the build script stay outside the worker image identity; the lock, install script and Dockerfile stay in."""
    inputs = (
        (ROOT / "carbon/reconstruction/worker/build_inputs.txt")
        .read_text(encoding="utf-8")
        .splitlines()
    )
    assert "scripts/dev/apt_snapshot_proxy.py" not in inputs
    assert "scripts/dev/c03_worker_image.sh" not in inputs
    for kept in (
        ".devcontainer/worker-native-mesh.lock",
        ".devcontainer/install-worker-native-mesh.sh",
        ".devcontainer/Dockerfile.reconstruction-worker",
    ):
        assert kept in inputs


def test_gateway_mode_answers_only_this_machines_own_clients():
    local = _proxy().local_client
    for allowed in (
        "127.0.0.1",
        "172.17.0.2",
        "192.168.65.3",
        "10.0.2.100",
        "::1",
        "::ffff:172.17.0.2",
        "fe80::1",
    ):
        assert local(allowed), allowed
    for refused in (
        "8.8.8.8",
        "1.1.1.1",
        "2001:4860:4860::8888",
        "::ffff:8.8.8.8",
        "not-an-ip",
    ):
        assert not local(refused), refused


class _Clock:
    def __init__(self):
        self.now = 0.0
        self.slept = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


def _http_error(code):
    return urllib.error.HTTPError("http://x/", code, "busy", {}, None)


def _opener(plays):
    calls = []

    def opener(request, timeout):
        calls.append(timeout)
        play = plays[len(calls) - 1]
        if isinstance(play, BaseException):
            raise play
        return play

    return opener, calls


def _request():
    import urllib.request

    return urllib.request.Request("https://snapshot.ubuntu.com/ubuntu/" + SNAP + "/x")


def test_a_busy_or_down_snapshot_is_retried_with_backoff_until_it_answers():
    """4 Dec 2026: snapshot.ubuntu.com answered 500/502/503 for single packages, and one failed file failed the build."""
    proxy = _proxy()
    clock = _Clock()
    busy = [_http_error(503), _http_error(500), TimeoutError("read"), _http_error(502)]
    opener, calls = _opener([*busy, "OK"])
    got = proxy.fetch(_request(), opener=opener, sleep=clock.sleep, clock=clock)
    assert got == "OK" and len(calls) == 5
    assert clock.slept == [2, 4, 8, 16]
    assert set(calls) == {proxy.TRY_TIMEOUT}


def test_the_retries_stop_within_the_cap_and_the_last_failure_is_raised():
    proxy = _proxy()
    clock = _Clock()
    opener, calls = _opener([_http_error(503)] * 10)
    with pytest.raises(urllib.error.HTTPError) as caught:
        proxy.fetch(_request(), opener=opener, sleep=clock.sleep, clock=clock)
    assert getattr(caught.value, "code", None) == 503
    # no retry starts that could end past the cap (its wait plus one whole try)
    assert clock.now + proxy.TRY_TIMEOUT <= proxy.RETRY_WAIT_CAP
    assert proxy.RETRY_WAIT_CAP < 120  # under apt's own wait for an answer
    assert len(calls) == len(clock.slept) + 1


def test_a_missing_file_or_a_refusal_is_not_retried():
    proxy = _proxy()
    for code in (404, 403, 400):
        clock = _Clock()
        opener, calls = _opener([_http_error(code), "OK"])
        with pytest.raises(urllib.error.HTTPError) as caught:
            proxy.fetch(_request(), opener=opener, sleep=clock.sleep, clock=clock)
        assert caught.value.code == code and len(calls) == 1 and clock.slept == []


def test_apt_is_told_the_snapshot_service_is_unavailable_after_the_retries():
    """The reason apt prints is what the installer reads to name Ubuntu's outage (`install_miner.sh`)."""
    proxy = _proxy()
    script = (ROOT / "scripts/install_miner.sh").read_text(encoding="utf-8")
    assert proxy.UNAVAILABLE_REASON == "snapshot.ubuntu.com unavailable"
    assert r"SNAPSHOT_FAILURE_PATTERN='snapshot\.ubuntu\.com unavailable'" in script


def test_only_an_answered_busy_or_down_status_is_called_ubuntus_outage():
    """review-c (4 Dec 2026): the proxy runs on the miner's machine, so a request that got no answer at all (DNS, a
    firewall, the miner's own link, a timeout) proves nothing about Ubuntu; it keeps the installer's network words.
    """
    import re
    import urllib.error

    proxy = _proxy()
    script = (ROOT / "scripts/install_miner.sh").read_text(encoding="utf-8")
    pattern = re.search(r"SNAPSHOT_FAILURE_PATTERN='([^']*)'", script).group(1)
    for code in (500, 502, 503, 504):
        status, reason = proxy.failure_answer(_http_error(code))
        assert status == code and re.search(pattern, reason, re.IGNORECASE)
    for no_answer in (
        urllib.error.URLError("[Errno -3] Temporary failure in name resolution"),
        TimeoutError("timed out"),
        ConnectionRefusedError(111, "Connection refused"),
        OSError(101, "Network is unreachable"),
    ):
        status, reason = proxy.failure_answer(no_answer)
        assert status == 502 and reason == proxy.UNREACHABLE_REASON
        assert not re.search(pattern, reason, re.IGNORECASE)
    assert proxy.failure_answer(_http_error(404)) == (404, "busy")
