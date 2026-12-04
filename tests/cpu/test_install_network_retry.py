"""G1 (bug hunt): a network cut during an install step is retried once and, if it persists, explained in plain words.

The installer's `network_step` is run in bash against fake step commands. Nothing is downloaded or built.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = (ROOT / "scripts/install_miner.sh").read_text(encoding="utf-8")


def _function() -> str:
    start = SCRIPT.index("NETWORK_FAILURE_PATTERN=")
    end = SCRIPT.index("\n}\n", SCRIPT.index("network_step() {")) + 3
    return SCRIPT[start:end]


def _run(tmp_path, body: str, wait="0"):
    count = tmp_path / "count"
    count.write_text("0")
    script = (
        "set -euo pipefail\n"
        f"export CARBON_INSTALL_NETWORK_RETRY_WAIT={wait}\n"
        + _function()
        + f"\ncount={count.as_posix()}\n"
        # a subshell, like the external scripts the installer runs: its `exit` ends only the step
        + "step_cmd() (\n"
        + '  n=$(( $(cat "${count}") + 1 )); echo "${n}" > "${count}"\n'
        + body
        + "\n)\n"
        + 'network_step "step 4/6, building the worker image" step_cmd\n'
        + 'echo "AFTER rc=$?"\n'
    )
    done = subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True, check=False, timeout=60
    )
    return done, int(count.read_text())


BUILDKIT = (
    'echo "ERROR: failed to solve: failed to resolve reference '
    "docker.io/library/ubuntu@sha256:33ce...: failed to do request: Head https://registry-1.docker.io/v2/: "
    'dial tcp 1.2.3.4:443: i/o timeout" >&2; exit 1'
)


def test_a_success_runs_once_and_prints_nothing_extra(tmp_path):
    done, attempts = _run(tmp_path, "echo built; echo progress >&2")
    assert done.returncode == 0 and attempts == 1
    assert "AFTER rc=0" in done.stdout and "built" in done.stdout
    assert "network dropped" not in done.stderr and "progress" in done.stderr


def test_a_network_failure_that_clears_is_retried_once_and_the_install_goes_on(
    tmp_path,
):
    body = f'if [ "$n" = 1 ]; then {BUILDKIT}; fi; echo built'
    done, attempts = _run(tmp_path, body)
    assert done.returncode == 0 and attempts == 2, done.stderr
    assert "AFTER rc=0" in done.stdout
    assert (
        "Your network dropped while downloading (step 4/6, building the worker image)"
        in done.stderr
    )
    assert "Trying this step once more" in done.stderr
    assert "paused" not in done.stderr


def test_a_network_failure_that_persists_stops_with_plain_words_after_one_retry(
    tmp_path,
):
    done, attempts = _run(tmp_path, BUILDKIT)
    assert done.returncode == 2 and attempts == 2
    assert "AFTER" not in done.stdout  # the installer stopped
    assert (
        "Carbon install paused: your network dropped while downloading (step 4/6, building the worker image)."
        in done.stderr
    )
    assert (
        "Nothing is broken; run the same command again and it continues." in done.stderr
    )


@pytest.mark.parametrize(
    "line",
    [
        "Temporary failure in name resolution",
        "curl: (6) Could not resolve host: astral.sh",
        "TLS handshake timeout",
        "read tcp 10.0.0.2:5555->1.2.3.4:443: connection reset by peer",
        "context deadline exceeded",
    ],
)
def test_other_network_wordings_are_recognised(tmp_path, line):
    done, attempts = _run(tmp_path, f'echo "{line}" >&2; exit 1')
    assert (
        done.returncode == 2
        and attempts == 2
        and "run the same command again" in done.stderr
    )


@pytest.mark.parametrize(
    "line",
    [
        "ERROR: failed to copy: write /var/lib/docker/x: no space left on device",
        "failed to solve: failed to copy: no space left on device",
        "write /tmp/x: disk quota exceeded",
        "error: not enough space on the device",
    ],
)
def test_a_full_disk_is_not_a_network_failure_even_with_a_network_word_before_it(
    tmp_path, line
):
    body = f'echo "dial tcp 1.2.3.4:443: i/o timeout" >&2; echo "{line}" >&2; exit 5'
    done, attempts = _run(tmp_path, body)
    assert attempts == 1 and done.returncode == 5  # no retry, the step's own status
    assert (
        "network dropped" not in done.stderr and line in done.stderr
    )  # the original error passes through


def test_a_bare_failed_to_copy_is_not_called_a_network_failure(tmp_path):
    done, attempts = _run(
        tmp_path, 'echo "failed to copy: unexpected layer" >&2; exit 4'
    )
    assert attempts == 1 and done.returncode == 4


def test_a_failure_that_is_not_the_network_is_left_exactly_as_it_was(tmp_path):
    done, attempts = _run(
        tmp_path, 'echo "ERROR: Dockerfile parse error on line 3" >&2; exit 7'
    )
    assert (
        attempts == 1 and "AFTER" not in done.stdout
    )  # set -e stopped the script on the step's own status
    assert done.returncode == 7
    assert "Dockerfile parse error" in done.stderr and "network" not in done.stderr


def test_every_downloading_install_step_goes_through_it():
    for fragment in (
        'network_step "step 3/6, installing the locked environment" ./scripts/dev/bootstrap.sh',
        'network_step "step 4/6, pulling the released images"',
        'network_step "step 4/6, building the worker image" ./scripts/dev/c03_worker_image.sh',
        'network_step "step 4/6, building the PyTorch worker image"',
        'network_step "step 4/6, building the GPU worker image"',
        'network_step "step 4/6, building the PyTorch GPU worker image"',
        'network_step "step 4/6, building the analysis image"',
    ):
        assert fragment in SCRIPT, fragment


def test_the_wrapper_never_reads_the_background_pid_variable():
    """`$!` is unbound under `set -u` on bash builds that do not set it for a process substitution (Targon, 49 installer
    tests failed on it): the wrapper must not mention it."""
    assert "$!" not in _function() and "${!" not in _function()


def _analysis_block() -> str:
    start = SCRIPT.index("    analysis_rc=0\n")
    marker = '<<< "${analysis_document}")"\n'
    return SCRIPT[start : SCRIPT.index(marker, start) + len(marker)]


def _run_analysis(build: str):
    """The installer's analysis-image step, with `${python}` a shell function: its
    `-m carbon.development_session.research_image` call runs BUILD, and the manifest
    reader runs the real interpreter."""
    script = (
        "set -euo pipefail\n"
        "export CARBON_INSTALL_NETWORK_RETRY_WAIT=0\n"
        + _function()
        + "\nfakepy() {\n"
        + '  if [[ "$1" == -m ]]; then\n'
        + build
        + '\n  else python3 "$@"; fi\n}\n'
        + "python=fakepy\nworker_manifest=/nonexistent\nartifacts=/nonexistent\n"
        + _analysis_block()
        + 'echo "ANALYSIS=${analysis}"\n'
    )
    return subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True, check=False, timeout=60
    )


def test_a_failed_analysis_build_stops_in_plain_words_not_a_json_traceback():
    """R0 (23 Nov rehearsal, release 5211 F2): the analysis build timed out on a slow
    snapshotter and the installer, piping its empty output into the manifest reader,
    stopped on a JSONDecodeError. The step's own status and output now stand, with
    the plain words that a re-run continues."""
    done = _run_analysis('    echo "WorkerFailure: unavailable" >&2; return 1')
    assert done.returncode == 1 and "ANALYSIS=" not in done.stdout
    assert "WorkerFailure: unavailable" in done.stderr
    assert "building the analysis image did not finish" in done.stderr
    assert "running the same command again continues" in done.stderr
    assert "JSONDecodeError" not in done.stderr and "Traceback" not in done.stderr


def test_a_built_analysis_image_still_names_its_manifest():
    done = _run_analysis(
        '    echo \'{"image_id": "sha256:aa", "manifest": "/m/analysis-image.json"}\''
    )
    assert done.returncode == 0, done.stderr
    assert "ANALYSIS=/m/analysis-image.json" in done.stdout


#: What apt prints when the apt snapshot proxy gave up on a file after its own retries (scripts/dev/apt_snapshot_proxy.py
#: UNAVAILABLE_REASON in the reason phrase).
SNAPSHOT_DOWN = (
    'echo "E: Failed to fetch http://archive.ubuntu.com/ubuntu/pool/main/b/brotli/libbrotli1_1.1.0-2build2_amd64.deb'
    '  503  snapshot.ubuntu.com unavailable [IP: 127.0.0.1 41235]" >&2;'
    ' echo "E: Unable to fetch some archives" >&2; exit 100'
)


def test_a_snapshot_outage_is_named_as_ubuntus_not_the_miners_network(tmp_path):
    """4 Dec 2026: snapshot.ubuntu.com answered 500/502/503 for hours and the installer told miners their network
    dropped. The retry stays; the words name Ubuntu's outage and say official grades use Carbon's own image.
    """
    done, attempts = _run(tmp_path, SNAPSHOT_DOWN)
    assert done.returncode == 2 and attempts == 2
    assert "AFTER" not in done.stdout
    assert "network dropped" not in done.stderr
    assert (
        "Ubuntu's snapshot service (snapshot.ubuntu.com) did not answer while downloading"
        " (step 4/6, building the worker image). Trying this step once more"
        in done.stderr
    )
    assert (
        "Carbon install paused (step 4/6, building the worker image): Ubuntu's snapshot service"
        " (snapshot.ubuntu.com) is having an outage. Wait and run the same install command again."
        " Nothing on your side is wrong, and official grades always use Carbon's own image."
        in done.stderr
    )


def test_a_snapshot_outage_that_clears_goes_on(tmp_path):
    done, attempts = _run(
        tmp_path, f'if [ "$n" = 1 ]; then {SNAPSHOT_DOWN}; fi; echo built'
    )
    assert done.returncode == 0 and attempts == 2 and "AFTER rc=0" in done.stdout
    assert "paused" not in done.stderr


def test_a_snapshot_that_was_never_reached_keeps_the_network_words(tmp_path):
    """review-c (4 Dec 2026): no answer from the snapshot service may be the miner's own network, so it is never
    called Ubuntu's outage (`apt_snapshot_proxy.UNREACHABLE_REASON`)."""
    body = (
        'echo "E: Failed to fetch http://archive.ubuntu.com/ubuntu/pool/main/b/brotli/x.deb'
        '  502  snapshot.ubuntu.com not reached [IP: 127.0.0.1 41235]" >&2; exit 100'
    )
    done, attempts = _run(tmp_path, body)
    assert done.returncode == 2 and attempts == 2
    assert "snapshot service" not in done.stderr
    assert "Nothing on your side" not in done.stderr
    assert (
        "Carbon install paused: your network dropped while downloading (step 4/6, building the worker image)."
        in done.stderr
    )
