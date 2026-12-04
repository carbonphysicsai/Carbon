#!/usr/bin/env bash
# One command from a clean Linux machine to the Carbon Control Center (C-MLP-04),
# and the same command to update it (LP-PROD-E).
#
#   git clone https://github.com/carbonphysicsai/Carbon.git ~/carbon
#   ~/carbon/scripts/install_miner.sh            # add --gpu for GPU practice
#   ~/carbon/scripts/install_miner.sh --update   # later: the latest main
#   ~/carbon/scripts/install_miner.sh --release worker-images-vN
#                                                # Carbon's released images
#   CARBON_STATE_DIR=~/.carbon/s5-candidate ~/carbon/scripts/install_miner.sh \
#     --development-candidate "$(git -C ~/carbon rev-parse HEAD)" \
#     "$(git -C ~/carbon rev-parse 'HEAD^{tree}')" \
#     "$(python3 -I -B ~/carbon/carbon/reconstruction/worker/build_inputs.py digest ~/carbon)" \
#     --no-start                                # local DEVELOPMENT only
#
# What it does, in order, and nothing else:
#   1. checks this machine: Linux x86-64, git, curl, a running Docker (for
#      the service, reachable from the systemd user manager that runs it too),
#      the free disk the environment and images need, and that no Control
#      Center is running from the state directory this install changes;
#   2. brings the checkout to the requested ref (the latest main by default).
#      The checkout must be clean, because an image's identity is the exact
#      source tree, and the ordinary ref must be in Carbon's main. An explicit
#      DEVELOPMENT candidate instead verifies exact local revision/tree/archive
#      identities in its own owner state directory. When the installer itself
#      changed at an ordinary ref, the new installer carries on from here;
#   3. installs the pinned uv if missing and syncs Carbon's locked
#      environment (scripts/dev/bootstrap.sh) with the groups the documented
#      commands use: science, chain, archive and MCP;
#   4. builds the pinned worker and analysis images on this machine, and the
#      GPU worker with --gpu or whenever one was built here before (every
#      install moves the checkout, so an old GPU worker would no longer match
#      it). A worker already built here from this exact source tree, which
#      Docker still holds, is used again rather than rebuilt, so installs
#      sharing one checkout keep the same images (LA-F16).
#      A DEVELOPMENT C-03 candidate can also reuse a separately verified
#      already loaded C-03/analysis pair without reserving new CPU build space.
#      With --release
#      TAG it builds none: step 2 moves the checkout to
#      that release tag, cut from main, and this step pulls each image the
#      release's records name from ghcr.io/carbonphysicsai, by digest, and
#      checks it (scripts/dev/worker_image_release.py pull). A failed pull
#      stops the install and names the command that builds them instead
#      (OWNER-WORKER-IMAGES-V2-01);
#   5. records where those images are, owner-only, for setup to fill in, and
#      checks setup against them: a compute check made at another revision or
#      with other images is set aside and checked again where it can be, and
#      a runner profile written before is written again. It prints what
#      changed;
#   6. starts the Control Center on 127.0.0.1, in this terminal or, with
#      --service, as this state directory's own systemd user service, and
#      prints how to start, stop and follow it (LA-F15). With the service it
#      also turns on linger, or prints the sudo command that does, so the
#      service starts again after a reboot (MINER-SURVIVE-REBOOT-01).
#
# It never asks for, reads or stores a key, seed phrase or password. Your
# hotkey stays in your own wallet and `carbon-miner-signer`; registration on
# subnet 567 is a transaction you sign in your own tooling. Testnet only;
# DEVELOPMENT: nothing here is qualified, paid or on chain.
set -euo pipefail

UV_VERSION="0.12.7"
REF="${CARBON_REF:-main}"
DEFAULT_STATE_DIR="${HOME}/.carbon/development-launchpad"
STATE_DIR="${CARBON_STATE_DIR:-${DEFAULT_STATE_DIR}}"
PORT="${CARBON_PORT:-8788}"
PORT_GIVEN=$([[ -n "${CARBON_PORT:-}" ]] && echo 1 || echo 0)
GPU=0
PYTORCH=0
START=1
UPDATE=0
SERVICE=0
NETWORK=""
REMOVE_OLD_IMAGES=0
REMOVE_CATALOG_IMAGES=0
ALLOW_LOW_MEMORY=0
REF_GIVEN=0
RELEASE=""
DEVELOPMENT_REVISION=""
DEVELOPMENT_TREE=""
DEVELOPMENT_SOURCE_TREE_DIGEST=""
#: Where each release's records are published: the assets of its GitHub
#: release (.github/workflows/release-worker-images.yml). Public; no login.
RELEASE_URL="${CARBON_RELEASE_URL:-https://github.com/carbonphysicsai/Carbon/releases/download}"
#: The release records this install fetches: the worker, the analysis image
#: and the GPU worker, whose reference remote setup names even when this
#: machine does not pull it.
RELEASE_KINDS=(c03 analysis accelerator)
#: The free space an install needs, in GiB. Measured on 2026-10-03: the
#: locked environment is about 0.75 GiB, with uv's cache beside it; the
#: worker image about 1 GiB, the analysis image up to 4.4 GiB, and the GPU
#: worker about 6 GiB, each with Docker's build cache. Each figure is about
#: twice what was measured.
CHECKOUT_GIB=5
IMAGES_GIB=12
GPU_GIB=12
#: The user service of the default state directory. Every other state
#: directory has its own (LA-F15, below).
DEFAULT_SERVICE="carbon-control-center.service"
UNITS="${XDG_CONFIG_HOME:-${HOME}/.config}/systemd/user"

usage() {
  cat <<'EOF'
usage: scripts/install_miner.sh [--update] [--gpu] [--pytorch] [--ref REF | --release TAG]
                                [--no-start] [--service] [--port PORT]
                                [--network testnet|finney]
       scripts/install_miner.sh --development-candidate REVISION TREE SOURCE_DIGEST
                                [--gpu] [--pytorch] [--no-start] [--port PORT]

  --update     update an installed checkout: move it to REF (default: the
               latest main), build its images again (or use the ones already
               built from that exact source tree), check setup's compute again
               and rewrite your runner profile, then say what changed
  --gpu        also build the GPU worker of each installed backend: the JAX
               GPU worker, and with --pytorch the PyTorch GPU worker too.
               Practice on this machine's GPU needs an NVIDIA GPU and the
               NVIDIA Container Toolkit; without them the workers are built
               for your own remote GPU
  --pytorch    select the CPU Torch worker and its matching analysis image
               for JAX/PyTorch practice; repeat this option on updates.
               With --release, the release must publish torch-analysis
               (and torch-gpu with --gpu)
  --ref REF    the Carbon ref to install, a branch, tag or commit in main
               (default: main, or $CARBON_REF)
  --release TAG
               install a release of Carbon's worker images instead of
               building them: move the checkout to the release tag TAG
               (worker-images-vN, cut from main) and pull each image its
               release records name, by digest. With --update, TAG must be
               this install's revision or newer
  --development-candidate REVISION TREE SOURCE_DIGEST
               use verified cached images or build this exact clean local
               DEVELOPMENT checkout's images;
               all three identities must match the local commit, tree and
               Git archive SHA-256. Requires its own state directory and
               cannot be combined with --ref, --release or --update.
  --no-start   build everything, but do not start the Control Center
  --remove-old-images
               when space is short, remove Carbon's own images from earlier
               installs that this install no longer records without asking
               (otherwise it lists them and asks first). No other image is
               touched, and one a container still uses is kept
  --remove-catalog-images
               with --update, when space is still short after the old images,
               remove the catalog images this install names, without asking
               (otherwise it lists them and asks first, separately). The update
               builds them again over the new worker, which takes time; one a
               container still uses is kept. Never done by default or by
               --remove-old-images
  --service    run the Control Center as a systemd user service, so this
               terminal stays free: carbon-control-center for the default
               state directory, and carbon-control-center-NAME-HASH for any
               other CARBON_STATE_DIR. An install never writes, starts or
               stops another state directory's service
  --port PORT  the Control Center's local port (default 8788)
  --network NETWORK
               the Bittensor network this install mines on: testnet (subnet
               567, the default) or finney (mainnet, subnet 116). It sets
               CARBON_CHAIN_NETWORK for this install's own steps, for the
               Control Center (and, with --service, in its unit), and in the
               signer command printed at the end. An update keeps the network
               of this install's own service unit; name it to change it
  --allow-low-memory
               expert override: go on although this machine has less memory
               than Carbon needs (32 GB). The install may fail partway
EOF
}

original_args=("$@")
while [[ $# -gt 0 ]]; do
  case "$1" in
    --update) UPDATE=1 ;;
    --gpu) GPU=1 ;;
    --pytorch) PYTORCH=1 ;;
    --ref) REF="${2:?--ref needs a value}"; REF_GIVEN=1; shift ;;
    --release) RELEASE="${2:?--release needs a value}"; shift ;;
    --development-candidate)
      DEVELOPMENT_REVISION="${2:?--development-candidate needs a revision}"
      DEVELOPMENT_TREE="${3:?--development-candidate needs a tree}"
      DEVELOPMENT_SOURCE_TREE_DIGEST="${4:?--development-candidate needs a source digest}"
      shift 3 ;;
    --no-start) START=0 ;;
    --service) SERVICE=1 ;;
    --remove-old-images) REMOVE_OLD_IMAGES=1 ;;
    --remove-catalog-images) REMOVE_CATALOG_IMAGES=1 ;;
    --allow-low-memory) ALLOW_LOW_MEMORY=1 ;;
    --port) PORT="${2:?--port needs a value}"; PORT_GIVEN=1; shift ;;
    --network) NETWORK="${2:?--network needs a value}"; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
  esac
  shift
done

# Keep the existing primary/analysis fields: choose a complete matched pair.
worker_kind=c03
analysis_kind=analysis
if [[ "${PYTORCH}" == 1 ]]; then
  worker_kind=torch
  analysis_kind=torch-analysis
  # c03 too: the Torch image is built FROM it, and the derived CPU parent a jNO (JAX) catalog entry
  # builds on is that image, so a release install must hold it or answer jNO with backend_not_served.
  RELEASE_KINDS=(torch torch-analysis c03 accelerator)
fi

step() { printf '\n== %s\n' "$*"; }
fail() { printf 'Carbon install stopped: %s\n' "$*" >&2; exit 2; }

# A step that downloads (the package environment, the released images, the image builds). If it fails because the
# network or the registry dropped (BuildKit's "failed to resolve reference ... i/o timeout" and its relatives), the
# installer tries that step ONCE more, and if the network is still down it says so in plain words and stops: nothing is
# half-installed, and running the same command again continues. Any other failure is left exactly as it was (same exit
# status, same output). Only the step's stderr is watched (it is still shown live); its stdout is untouched.
NETWORK_FAILURE_PATTERN='i/o timeout|failed to resolve reference|failed to do request|failed to fetch|TLS handshake timeout|connection reset by peer|connection refused|no such host|Temporary failure in name resolution|Could not resolve host|unexpected EOF|context deadline exceeded|net/http: request canceled|dial tcp|error pulling image|Network is unreachable|Connection timed out|read: connection'
# A full disk or an exceeded quota is not the network, even when BuildKit words it as a failed copy or pull: no retry,
# and the original error passes through.
DISK_FAILURE_PATTERN='no space left on device|disk quota exceeded|quota exceeded|not enough space|insufficient space|No space left'
# Ubuntu's snapshot service down or refusing (scripts/dev/apt_snapshot_proxy.py names it in the reason apt prints, after
# its own retries): the outage is Ubuntu's, so the words say so instead of blaming the miner's network (4 Dec 2026).
SNAPSHOT_FAILURE_PATTERN='snapshot\.ubuntu\.com unavailable'
network_retry_wait="${CARBON_INSTALL_NETWORK_RETRY_WAIT:-10}"
network_step() {
  local label="$1"; shift
  local attempt rc log seen snapshot
  log="$(mktemp)"
  for attempt in 1 2; do
    : > "${log}"
    if "$@" 2> >(tee -a "${log}" >&2); then
      rc=0
    else
      rc=$?
    fi
    # Let tee finish writing the log before it is read. The background-pid variable is deliberately not used: under
    # set -u it is unbound on bash builds that do not set it for a process substitution.
    wait 2>/dev/null || true
    sleep 0.2
    if [[ "${rc}" == 0 ]]; then rm -f "${log}"; return 0; fi
    seen="$(tail -n 80 "${log}")"   # a variable, not a pipe: grep -q would SIGPIPE the tail under pipefail
    if grep -Eiq "${DISK_FAILURE_PATTERN}" <<< "${seen}" || ! grep -Eiq "${NETWORK_FAILURE_PATTERN}" <<< "${seen}"; then
      rm -f "${log}"; return "${rc}"    # not a network failure: unchanged
    fi
    snapshot=0
    if grep -Eiq "${SNAPSHOT_FAILURE_PATTERN}" <<< "${seen}"; then snapshot=1; fi
    if [[ "${attempt}" == 1 ]]; then
      if [[ "${snapshot}" == 1 ]]; then
        printf "Ubuntu's snapshot service (snapshot.ubuntu.com) did not answer while downloading (%s). Trying this step once more in %s seconds.\n" \
          "${label}" "${network_retry_wait}" >&2
      else
        printf 'Your network dropped while downloading (%s). Trying this step once more in %s seconds.\n' \
          "${label}" "${network_retry_wait}" >&2
      fi
      sleep "${network_retry_wait}"
    fi
  done
  rm -f "${log}"
  if [[ "${snapshot}" == 1 ]]; then
    printf "Carbon install paused (%s): Ubuntu's snapshot service (snapshot.ubuntu.com) is having an outage. Wait and run the same install command again. Nothing on your side is wrong, and official grades always use Carbon's own image.\n" \
      "${label}" >&2
    exit 2
  fi
  printf 'Carbon install paused: your network dropped while downloading (%s). Nothing is broken; run the same command again and it continues.\n' \
    "${label}" >&2
  exit 2
}

# One role per Docker daemon. The local image tags are derived from the source tree, so a miner install of the same
# tree as a validator install retags the validator's parent and worker images (val4090, 2026-10-29). The tags now carry
# the role (worker_tag.sh) AND a miner install refuses outright while a validator install lives on this host.
INSTALL_ROLE="${CARBON_INSTALL_ROLE:-miner}"
case "${INSTALL_ROLE}" in miner | validator) ;; *) fail "installer_role_invalid: CARBON_INSTALL_ROLE is miner or validator." ;; esac
HOST_ROLE_MARKER="${CARBON_HOST_ROLE_DIR:-${HOME}/.carbon}/validator-host.json"
if [[ "${INSTALL_ROLE}" == miner && -e "${HOST_ROLE_MARKER}" ]]; then
  fail "installer_role_conflict: this host holds a validator install (${HOST_ROLE_MARKER}). A miner install on the same Docker daemon can retag the validator's images. Use another machine for mining. Nothing was changed."
fi

repo_root="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
self="${repo_root}/scripts/install_miner.sh"
self_digest="$(sha256sum < "${self}" | cut -d' ' -f1)"
artifacts="${repo_root}/.carbon-artifacts"

# Each state directory has its own user service (LA-F15). Two installs can
# share one checkout, each with its own CARBON_STATE_DIR; with one shared
# unit, the second install rewrote the first one's service to run its own
# state directory. The default state directory keeps carbon-control-center,
# so existing installs and the docs' commands stay as they were; any other
# is named after its directory, with a hash of its full path. Made absolute
# before step 2 changes directory, so a relative CARBON_STATE_DIR names the
# same directory throughout.
STATE_DIR="$(realpath -ms -- "${STATE_DIR}")"
state_real="$(realpath -m -- "${STATE_DIR}")"
if [[ -n "${DEVELOPMENT_REVISION}" ]]; then
  [[ "${REF_GIVEN}" == 0 && "${REF}" == main && -z "${RELEASE}" && "${UPDATE}" == 0 ]] \
    || fail "--development-candidate cannot be combined with --ref, --release or --update."
  [[ "${state_real}" != "$(realpath -m -- "${DEFAULT_STATE_DIR}")" ]] \
    || fail "--development-candidate requires its own CARBON_STATE_DIR."
  case "${state_real}/" in
    "${repo_root}/"*) fail "DEVELOPMENT state must be outside the source checkout." ;;
  esac
fi
if [[ "${state_real}" == "$(realpath -m -- "${DEFAULT_STATE_DIR}")" ]]; then
  SERVICE_NAME="${DEFAULT_SERVICE}"
else
  state_label="$(printf '%s' "$(basename -- "${state_real}")" | tr -c 'A-Za-z0-9_-' '_' | cut -c1-32)"
  state_hash="$(printf '%s' "${state_real}" | sha256sum | cut -c1-12)"
  SERVICE_NAME="carbon-control-center-${state_label}-${state_hash}.service"
fi
UNIT="${UNITS}/${SERVICE_NAME}"

#: The state directory a unit file runs (its ExecStart's --state-dir), as a
#: full path, or nothing.
unit_state_dir() {
  local dir
  dir="$(sed -n 's/^ExecStart=.* --state-dir \([^ ]*\) .*$/\1/p' -- "$1" 2>/dev/null | head -n 1)"
  [[ -n "${dir}" ]] && realpath -m -- "${dir}"
}

# This install runs as a service when the miner says --service, or when its
# own unit, written by an earlier --service install, runs this very state
# directory. A unit file is written only then, and only this install's own.
own_unit=0
if [[ -f "${UNIT}" && "$(unit_state_dir "${UNIT}" || true)" == "${state_real}" ]]; then
  own_unit=1
fi
service_mode=0
if [[ "${SERVICE}" == 1 || "${own_unit}" == 1 ]]; then
  service_mode=1
fi

# The network this install mines on. An own unit that already runs mainnet keeps it on an update that names none (a missing
# option must never move a mainnet miner back to the test network); naming one changes it.
#: unit_network UNIT: the network a unit file binds (its CARBON_CHAIN_NETWORK), or nothing.
unit_network() {
  sed -n 's/^Environment=CARBON_CHAIN_NETWORK=\(.*\)$/\1/p' -- "$1" 2>/dev/null | head -n 1
}
case "${NETWORK}" in
  ""|testnet|finney) ;;
  *) usage >&2; echo "Carbon install stopped: --network is testnet or finney, not ${NETWORK}." >&2; exit 2 ;;
esac
if [[ -z "${NETWORK}" && "${own_unit}" == 1 && "$(unit_network "${UNIT}")" == finney ]]; then
  NETWORK=finney
  echo "Note: this install's service runs mainnet (finney, subnet 116); it stays on mainnet. Name --network testnet to move it back."
elif [[ -z "${NETWORK}" && "${own_unit}" == 1 && "$(unit_network "${UNIT}")" == testnet ]]; then
  NETWORK=testnet  # a unit that names testnet keeps naming it on an update
fi
network_env=""
network_args=()
if [[ -n "${NETWORK}" ]]; then
  # Read once at import by every Carbon process (carbon/chain/models.py): this install's own steps, the Control Center it
  # starts here, and (below) the unit and the signer command carry it. A named testnet is set too: a testnet stand-in
  # version is registered only where it is exactly testnet (carbon/challenge_kit/standin_rows.py).
  export CARBON_CHAIN_NETWORK="${NETWORK}"
  network_env="CARBON_CHAIN_NETWORK=${NETWORK} "
fi
[[ -z "${NETWORK}" ]] || network_args=(--network "${NETWORK}")

if [[ -n "${RELEASE}" ]]; then
  # A release names its own revision: its tag.
  [[ "${REF_GIVEN}" == 0 ]] \
    || fail "name one of --ref and --release: a release installs its own tag."
  [[ "${RELEASE}" =~ ^worker-images-v[0-9]+(\.[0-9]+)*$ ]] \
    || fail "--release ${RELEASE} is not a release of Carbon's worker images; they are tagged worker-images-vN (for example worker-images-v2). Nothing was changed."
  REF="${RELEASE}"
fi
release_dir="${artifacts}/releases/${RELEASE}"

#: fetch_release_records COMMIT: download each of ${RELEASE}'s records into
#: ${release_dir} and refuse any that is not that kind's record for that tag
#: at COMMIT. The release workflow publishes them as canonical JSON; the pull
#: (worker_image_release.py) checks every field again before it trusts one.
fetch_release_records() {
  local commit="$1" kind file field rebuild="${self} --ref ${RELEASE}"
  [[ "${PYTORCH}" == 0 ]] || rebuild+=" --pytorch"
  mkdir -p "${release_dir}"
  for kind in "${RELEASE_KINDS[@]}"; do
    file="${release_dir}/${kind}-worker-image.release.json"
    rm -f "${file}.part"
    curl --fail --silent --show-error --location --proto '=https' \
      --output "${file}.part" "${RELEASE_URL}/${RELEASE}/${kind}-worker-image.release.json" \
      || fail "could not download the ${kind} release record of ${RELEASE} from ${RELEASE_URL}/${RELEASE}/ (above): its images are not published there. Nothing was pulled or built. To build the images on this machine instead, run without --release: ${rebuild}"
    for field in "\"kind\":\"${kind}\"" "\"release_tag\":\"${RELEASE}\"" \
      "\"source_commit\":\"${commit}\""; do
      grep -qF -- "${field}" "${file}.part" \
        || fail "the ${kind} release record of ${RELEASE} is not for ${RELEASE} at ${commit:0:12} (it lacks ${field}). Nothing was pulled or built."
    done
    mv -f "${file}.part" "${file}"
  done
}

#: How the miner stops the Control Center this install would replace.
stop_hint() {
  if [[ -f "${UNIT}" ]]; then
    echo "systemctl --user stop ${SERVICE_NAME%.service}"
  else
    echo "Ctrl-C in its terminal"
  fi
}

#: The free GiB on the filesystem holding $1, or nothing when unreadable.
free_gib() {
  df -Pk -- "$1" 2>/dev/null | awk 'NR == 2 { print int($4 / 1048576) }'
}

#: Where the filesystem holding $1 is mounted, or nothing when unreadable.
mount_of() {
  df -Pk -- "$1" 2>/dev/null | awk 'NR == 2 { print $6 }'
}

#: need_space PATH GIB WHAT: refuse unless GIB are free where PATH is. When
#: df cannot say (it failed, under set -e and pipefail), it says so and goes
#: on rather than ending the install without a word.
need_space() {
  local free
  free="$(free_gib "$1" || true)"
  if [[ -z "${free}" ]]; then
    echo "Could not read the free space at $1; make sure $2 GiB are free there for $3."
    return 0
  fi
  (( free >= $2 )) \
    || fail "$3 need $2 GiB free on the filesystem holding $1, and ${free} GiB are free: $(( $2 - free )) GiB more are needed. $(space_hint)"
}
#: space_hint: what else frees room, in order. Carbon removes only its own images, and only on the miner's yes; Docker's
#: build cache and other projects' images are the miner's to judge.
space_hint() {
  local hint="Free that much, then run this again."
  if [[ "${REMOVE_OLD_IMAGES}" == 0 ]]; then
    hint+=" Carbon's own images from earlier installs: add --remove-old-images."
  fi
  if [[ "${UPDATE}" == 1 && "${REMOVE_CATALOG_IMAGES}" == 0 ]]; then
    hint+=" Catalog images the update builds again anyway: add --remove-catalog-images."
  fi
  hint+=" Carbon never removes anything else: docker system df shows what Docker keeps (its build cache and other projects' images included), and what to clear there is your call."
  echo "${hint}"
}

install_hint() {
  case "$1" in
    docker) echo "Install Docker Engine (https://docs.docker.com/engine/install/), start it, and add yourself to the docker group; then run this again." ;;
    *) echo "Install it from your OS packages (for example: sudo apt-get install $1); then run this again." ;;
  esac
}

#: The one supported setup (OWNER-LAUNCH-SUPPORTED-MACHINE-01; the same numbers as
#: carbon/development_session/supported_setup.py, held together by a test). Any other
#: machine gets a WARNING, never a stop. Practice's worker runs under a 16 GiB limit and
#: Docker must see 17 GiB (docker_runtime.doctor), so a "16 GB" machine (about 15.6 GiB)
#: cannot run it: 32 GB is the supported size.
SUPPORTED_UBUNTU="22.04 24.04"
SUPPORTED_DOCKER_MAJOR=29
SUPPORTED_DOCKER_MEMORY_GIB=17
SUPPORTED_RAM_GB=32
#: The memory the install STOPS below (OWNER ruling via the Lead, bug hunt R6): Carbon needs 32 GB. A 32 GB machine
#: reports about 31 GiB in MemTotal (the kernel keeps some), so the stop is at 28 GiB: the floor must never refuse a real
#: 32 GB machine (our own 32 GB-class VM reported about 30 GiB); it only separates it from a 24 GB (about 23 GiB) and a
#: "16 GB" machine (about 15.6 GiB), which fail partway through the image builds. Same number as
#: supported_setup.MIN_MACHINE_RAM_GIB.
SUPPORTED_MIN_RAM_GIB=28
SUPPORTED_CPUS=4
SUPPORTED_DISK_GIB=150
SUPPORTED_NVIDIA_DRIVER="580.65.06"
supported_setup_warning() {
  local os_id="" os_version="" docker_version major seen mem_bytes="" cpus="" free driver
  local differs=() unchecked=()
  if [[ -r /etc/os-release ]]; then
    os_id="$(. /etc/os-release && printf '%s' "${ID:-}")"
    os_version="$(. /etc/os-release && printf '%s' "${VERSION_ID:-}")"
  fi
  if [[ -z "${os_id}" ]]; then
    unchecked+=("operating system")
  elif [[ "${os_id}" != "ubuntu" ]] || [[ " ${SUPPORTED_UBUNTU} " != *" ${os_version} "* ]]; then
    differs+=("operating system ${os_id} ${os_version} (supported: Ubuntu 22.04 or 24.04)")
  fi
  docker_version="$(docker version --format '{{.Server.Version}}' 2>/dev/null || true)"
  major="${docker_version%%.*}"
  if [[ ! "${major}" =~ ^[0-9]+$ ]]; then
    unchecked+=("Docker version")
  elif (( major != SUPPORTED_DOCKER_MAJOR )); then
    differs+=("Docker ${docker_version} (supported: Docker ${SUPPORTED_DOCKER_MAJOR})")
  fi
  seen="$(docker info --format '{{.MemTotal}} {{.NCPU}}' 2>/dev/null || true)"
  mem_bytes="${seen%% *}"
  cpus="${seen##* }"
  if [[ "${mem_bytes}" =~ ^[0-9]+$ ]]; then
    if (( mem_bytes < SUPPORTED_DOCKER_MEMORY_GIB * 1073741824 )); then
      differs+=("memory: Docker sees $(( mem_bytes / 1073741824 )) GiB (supported: ${SUPPORTED_RAM_GB} GB of RAM; practice needs Docker to see ${SUPPORTED_DOCKER_MEMORY_GIB} GiB, its worker runs under a 16 GiB limit plus 1 GiB)")
    fi
  else
    unchecked+=("memory")
  fi
  if [[ "${cpus}" =~ ^[0-9]+$ ]]; then
    if (( cpus < SUPPORTED_CPUS )); then
      differs+=("${cpus} CPUs (supported: ${SUPPORTED_CPUS} or more; the practice worker uses ${SUPPORTED_CPUS})")
    fi
  else
    unchecked+=("CPU count")
  fi
  free="$(free_gib "${repo_root}" || true)"
  if [[ ! "${free}" =~ ^[0-9]+$ ]]; then
    unchecked+=("free disk")
  elif (( free < SUPPORTED_DISK_GIB )); then
    differs+=("${free} GiB of free disk (supported: about ${SUPPORTED_DISK_GIB} GiB free)")
  fi
  driver="$(nvidia-smi --query-gpu=driver_version --format=csv,noheader 2>/dev/null | head -n 1 || true)"
  if [[ -n "${driver}" ]] \
    && [[ "$(printf '%s\n%s\n' "${SUPPORTED_NVIDIA_DRIVER}" "${driver}" | sort -V | head -n 1)" != "${SUPPORTED_NVIDIA_DRIVER}" ]]; then
    differs+=("NVIDIA driver ${driver} (supported: ${SUPPORTED_NVIDIA_DRIVER} or newer)")
  fi
  if (( ${#differs[@]} )); then
    echo "WARNING: this is not a supported setup yet; it may work. Use the supported setup for a guaranteed run: Ubuntu 22.04 or 24.04 (x86-64), Docker ${SUPPORTED_DOCKER_MAJOR}, ${SUPPORTED_RAM_GB} GB of RAM (a 16 GB machine reports about 15.6 GiB and cannot run practice), ${SUPPORTED_CPUS} CPUs and about ${SUPPORTED_DISK_GIB} GiB of free disk; a GPU is optional (any NVIDIA GPU with driver ${SUPPORTED_NVIDIA_DRIVER} or newer)." >&2
    printf '  Differs: %s\n' "${differs[@]}" >&2
  fi
  if (( ${#unchecked[@]} )); then
    printf 'Could not check: %s.\n' "$(IFS=,; printf '%s' "${unchecked[*]}" | sed 's/,/, /g')" >&2
  fi
}

step_memory_check() {
  # MemTotal in GiB with one decimal, from /proc/meminfo (CARBON_INSTALL_MEMINFO_FILE names another file for a test).
  local kb tenths
  kb="$(awk '/^MemTotal:/ {print $2; exit}' "${CARBON_INSTALL_MEMINFO_FILE:-/proc/meminfo}" 2>/dev/null || true)"
  [[ "${kb}" =~ ^[0-9]+$ ]] || return 0   # unreadable: the supported-setup note below says it could not check
  (( kb < SUPPORTED_MIN_RAM_GIB * 1048576 )) || return 0
  tenths=$(( kb * 10 / 1048576 ))
  local words
  words="This machine has $(( tenths / 10 )).$(( tenths % 10 )) GiB of memory. Carbon needs ${SUPPORTED_RAM_GB} GB to install and practise; with less, the install fails partway. Use a machine with ${SUPPORTED_RAM_GB} GB or more."
  if [[ "${ALLOW_LOW_MEMORY}" == 1 ]]; then
    printf 'WARNING: %s Going on because you passed --allow-low-memory; it may fail.\n' "${words}" >&2
    return 0
  fi
  fail "${words} (Expert override: add --allow-low-memory; it may fail.)"
}

step "1/6 Checking this machine"
[[ "$(uname -s)" == "Linux" ]] || fail "Linux is required (Windows: use WSL2)."
[[ "$(uname -m)" == "x86_64" ]] || fail "x86-64 is required."
if [[ "$(id -u)" == "0" ]]; then
  echo "Warning: you are running this as root. Carbon is built for a normal user in the docker group: the Control Center runs as that user's service and keeps its state in that user's home. Running as root may not work; use a normal user."
fi
step_memory_check
for tool in git curl docker; do
  command -v "${tool}" >/dev/null 2>&1 || fail "${tool} is not installed. $(install_hint "${tool}")"
done
# Docker answers or says why: a permission error is the docker group (log out and in after joining it); anything
# else is a daemon that is not running. Each says its own fix.
if ! docker_error="$(docker info 2>&1 >/dev/null)"; then
  case "${docker_error}" in
    *"permission denied"*)
      fail "Docker is installed, but your user is not allowed to use it (permission denied). Add yourself to the docker group with: sudo usermod -aG docker \$USER, then log out of every session for this user and in again (on a server also: sudo systemctl restart user@$(id -u).service, or reboot), and run this again." ;;
    *)
      fail "Docker is installed but not running. Start it (for example: sudo systemctl start docker), then run this again." ;;
  esac
fi
supported_setup_warning
# The service, and every unit Carbon's runs start, run under the systemd user
# manager, not this shell (LA-F6). A docker group added after the manager
# started is in a new shell's groups but not the manager's, so Docker answers
# here while the service is refused, and the worker doctor then fails as
# "accepted numerical host unavailable". Checked before anything changes.
# A machine without the user manager is refused at step 6, as before.
if [[ "${service_mode}" == 1 ]] && command -v systemctl >/dev/null 2>&1 \
  && systemctl --user show-environment >/dev/null 2>&1; then
  command -v systemd-run >/dev/null 2>&1 \
    || fail "--service needs systemd-run (part of systemd) to check that the service can reach Docker."
  if ! systemd-run --user --wait --quiet --collect --pipe \
    "$(command -v docker)" info --format '{{.ServerVersion}}' </dev/null >/dev/null 2>&1; then
    if [[ -n "${WSL_DISTRO_NAME:-}" ]]; then
      restart="From Windows, run: wsl --terminate ${WSL_DISTRO_NAME}, then open the distro again. That stops everything running in it, Docker's containers and any Carbon campaign included."
    else
      restart="Run: sudo systemctl restart user@$(id -u).service (that stops all of your user services, a running Control Center service included; it may print a failed-job line and still restart), or log out of every session for this user and back in, or reboot."
    fi
    fail "Docker answers this shell but not your systemd user manager, which runs the Control Center service and everything it starts. Most often the manager started before you joined the docker group, so it does not have the group. Nothing was changed. Restart the manager so it picks the group up. ${restart} Then run this again."
  fi
fi
if [[ "${GPU}" == 1 ]]; then
  # Building the GPU workers needs Docker only. Without the NVIDIA driver
  # here they are built and recorded for the miner's own remote GPU, which
  # setup's remote route sends them to; this machine's GPU practice stays
  # refused by setup's own driver check (M1 E2E S4: a CPU-only controller
  # driving a rented GPU).
  if ! command -v nvidia-smi >/dev/null 2>&1; then
    echo "No NVIDIA driver here (nvidia-smi was not found): the GPU worker(s) are built for your own remote GPU and will not run on this machine. To practise on this machine's GPU, install the NVIDIA driver (https://www.nvidia.com/en-us/drivers/) and the NVIDIA Container Toolkit (https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html), then run this again with --update --gpu."
  fi
fi
if [[ "${UPDATE}" == 1 && ! -d "${STATE_DIR}" ]]; then
  fail "--update found no install at ${STATE_DIR}; run this without --update first."
fi
# The Control Center holds this lock while it runs. An install moves the
# checkout it runs from, so it waits until the miner has stopped it.
if [[ -f "${STATE_DIR}/owner.lock" ]] && command -v flock >/dev/null 2>&1 \
  && ! flock -n "${STATE_DIR}/owner.lock" true 2>/dev/null; then
  fail "a Control Center is running from ${STATE_DIR}. Stop it first ($(stop_hint)); this install moves the checkout it runs from. Then run this again."
fi
# A GPU worker built here before is rebuilt by every install (step 4): the
# JAX GPU worker, and with --pytorch the PyTorch GPU worker beside it.
gpu_space=0
if [[ "${GPU}" == 1 ]] \
  || grep -qs '"gpu_image_manifest"' "${STATE_DIR}/installed-images.json" \
  || [[ -f "${repo_root}/.carbon-artifacts/accelerator-worker-image.json" ]]; then
  gpu_space=$(( 1 + PYTORCH ))
fi
# The PyTorch GPU worker's release record, only where a GPU worker is
# wanted: a --pytorch release install without one needs no torch-gpu.
if [[ "${PYTORCH}" == 1 && "${gpu_space}" -gt 0 ]]; then
  RELEASE_KINDS+=(torch-gpu)
  # Building the PyTorch GPU worker needs Docker BuildKit: its identity is
  # stamped in steps the legacy builder skips silently (M1 12g, Docker 29
  # without buildx). Checked before any image is built; a release install
  # pulls the image instead, and a CPU-only or JAX-only install needs none.
  if [[ -z "${RELEASE}" ]] && ! docker buildx version >/dev/null 2>&1; then
    fail "building the PyTorch GPU worker needs Docker buildx, which this Docker lacks. Install Docker buildx (Ubuntu or Debian: sudo apt-get install docker-buildx-plugin, or docker-buildx with your distribution's Docker), then run the installer again."
  fi
fi
docker_root="$(docker info --format '{{.DockerRootDir}}' 2>/dev/null || true)"
#: offer_old_images: Carbon's own images from earlier installs, which this
#: install's records no longer name, listed and removed only on the miner's
#: yes, or with --remove-old-images (M1 E2E R6-1: earlier rounds' images
#: filled the disk until an update stopped here). Only Carbon's own
#: repositories are listed (scripts/dev/miner_launchpad/superseded_images.py);
#: Docker keeps any image a container still uses. A first install, with no
#: environment yet, has none.
#: offer_current_catalog: with --update, the catalog images this install still names, which the update builds again over the
#: new worker. Their own flag (--remove-catalog-images) and their own yes: removing them costs a rebuild. Only Carbon's own
#: catalog images (by their label) are listed, and Docker keeps one a container still uses. Docker's build cache and every
#: other project's images are never touched.
catalog_offered=0
offer_current_catalog() {
  local py="${repo_root}/.venv/bin/python" listing answer=""
  [[ "${UPDATE}" == 1 && "${catalog_offered}" == 0 ]] || return 0
  catalog_offered=1
  [[ -x "${py}" ]] || return 0
  listing="$(cd "${repo_root}" && PYTHONDONTWRITEBYTECODE=1 "${py}" -B -m scripts.dev.miner_launchpad.superseded_images \
    catalog-list --state-dir "${STATE_DIR}" --repo "${repo_root}" 2>/dev/null)" || return 0
  [[ -n "${listing}" ]] || return 0
  echo "Space is still short. This update builds Carbon's catalog images again over the new worker, so the ones it has now can go first:"
  echo "${listing}"
  if [[ "${REMOVE_CATALOG_IMAGES}" == 0 ]]; then
    if [[ -t 0 ]]; then
      read -r -p "Remove them now? The update builds them again afterwards (about as long as the first catalog install). No other image is touched. [y/N] " answer || answer=""
    fi
    if [[ "${answer}" != [yY]* ]]; then
      echo "Kept them. To remove them, answer y, or run this again with --remove-catalog-images."
      return 0
    fi
  fi
  (cd "${repo_root}" && PYTHONDONTWRITEBYTECODE=1 "${py}" -B -m scripts.dev.miner_launchpad.superseded_images \
    catalog-remove --state-dir "${STATE_DIR}" --repo "${repo_root}") \
    || echo "Docker kept the catalog images above that a container still uses."
}
old_images_offered=0
offer_old_images() {
  local py="${repo_root}/.venv/bin/python" listing answer=""
  # Asked once per install: a second short check re-checks, never re-asks.
  [[ "${old_images_offered}" == 0 ]] || return 0
  old_images_offered=1
  [[ -x "${py}" ]] || return 0
  # -B and PYTHONDONTWRITEBYTECODE: this runs before the development
  # candidate's ignored-source check, which refuses any __pycache__ it
  # leaves (M1 E2E R8b-1).
  listing="$(cd "${repo_root}" && PYTHONDONTWRITEBYTECODE=1 "${py}" -B -m scripts.dev.miner_launchpad.superseded_images \
    list --state-dir "${STATE_DIR}" --repo "${repo_root}" 2>/dev/null)" || return 0
  [[ -n "${listing}" ]] || return 0
  echo "Space is short. These are Carbon's own images and finished practice-job containers from earlier installs, which this install does not use (the catalog images are built again over the new worker):"
  echo "${listing}"
  if [[ "${REMOVE_OLD_IMAGES}" == 0 ]]; then
    if [[ -t 0 ]]; then
      read -r -p "Remove them? No other image or container is touched. [y/N] " answer || answer=""
    fi
    if [[ "${answer}" != [yY]* ]]; then
      echo "Kept them. To remove them, answer y, or run this again with --remove-old-images."
      return 0
    fi
  fi
  (cd "${repo_root}" && PYTHONDONTWRITEBYTECODE=1 "${py}" -B -m scripts.dev.miner_launchpad.superseded_images \
    remove --state-dir "${STATE_DIR}" --repo "${repo_root}") \
    || echo "Docker kept the images above that a container still uses."
}
#: short_of PATH GIB: whether fewer than GIB GiB are free at PATH (no when
#: the free space cannot be read).
short_of() {
  local free
  free="$(free_gib "$1" || true)"
  [[ -n "${free}" ]] && (( free < $2 ))
}
# Carbon's own old images go first, when space is short (gate round 1,
# R11-2 order): the checkout's own free-space check below ran before the
# cleanup was offered, so a disk those images filled was refused by the very
# check their removal would have passed. Offered (or, with
# --remove-old-images, done) now, then every check reads the space again.
space_short_now() {
  short_of "${repo_root}" "${CHECKOUT_GIB}" || { [[ -n "${docker_root}" && -d "${docker_root}" ]] && short_of "${docker_root}" "$(( IMAGES_GIB + gpu_space * GPU_GIB ))"; }
}
if space_short_now; then
  offer_old_images
  # Only when the old images were not enough.
  if space_short_now; then
    offer_current_catalog
  fi
fi
need_space "${repo_root}" "${CHECKOUT_GIB}" "Carbon's locked environment and its cache"
check_image_space() {
  local images_gib="$1" checkout_mount docker_mount
  if [[ -n "${docker_root}" && -d "${docker_root}" ]]; then
    checkout_mount="$(mount_of "${repo_root}" || true)"
    docker_mount="$(mount_of "${docker_root}" || true)"
    local needed="${images_gib}"
    if [[ -n "${checkout_mount}" && "${checkout_mount}" == "${docker_mount}" ]]; then
      needed="$(( CHECKOUT_GIB + images_gib ))"
    fi
    if short_of "${docker_root}" "${needed}"; then
      offer_old_images
      if short_of "${docker_root}" "${needed}"; then
        offer_current_catalog
      fi
    fi
    if [[ -n "${checkout_mount}" && "${checkout_mount}" == "${docker_mount}" ]]; then
      # One filesystem holds both (WSL's default): it needs room for both.
      need_space "${docker_root}" "$(( CHECKOUT_GIB + images_gib ))" \
        "Carbon's locked environment and images (one filesystem holds both)"
    else
      need_space "${docker_root}" "${images_gib}" "Carbon's images"
    fi
  else
    echo "Docker keeps its images outside this filesystem (${docker_root:-not reported}); make sure ${images_gib} GiB are free there."
  fi
}
# Only an explicit DEVELOPMENT candidate can use a verified, already loaded
# C-03/analysis pair to avoid reserving space for a new CPU image build. Its
# exact-source verification and pure-read pair check happen after bootstrap.
if [[ -z "${DEVELOPMENT_REVISION}" || "${PYTORCH}" == 1 ]]; then
  check_image_space "$(( IMAGES_GIB + gpu_space * GPU_GIB ))"
fi
echo "Linux x86-64, git, curl, Docker and free disk: ready."

step "2/6 Bringing Carbon to ${REF}"
git -C "${repo_root}" rev-parse --show-toplevel >/dev/null 2>&1 \
  || fail "run this script from a Carbon checkout (git clone first)."
cd "${repo_root}"
if [[ -n "${CARBON_INSTALL_AT:-}" && "${CARBON_INSTALL_AT}" == "$(git rev-parse HEAD)" ]]; then
  # Re-run by the installer of the revision step 2 moved to.
  echo "Carbon at ${CARBON_INSTALL_AT:0:12}, with that revision's installer."
else
  dirty="$(git status --porcelain=v1 --untracked-files=all)"
  if [[ -n "${dirty}" ]]; then
    # A here-string, not a pipe: with thousands of paths, printf into a head
    # that has stopped reading dies of SIGPIPE, and set -e would end the
    # install before it says what to do.
    head -n 10 <<<"${dirty}" >&2
    changed="$(wc -l <<<"${dirty}")"
    if (( changed > 10 )); then
      echo "... and $(( changed - 10 )) more." >&2
    fi
    fail "this checkout has local changes (above), and the image build needs it clean: an image's identity is the exact source tree. Set them aside with
  git -C ${repo_root} stash push --include-untracked -m 'set aside by install_miner.sh'
then run this again. git -C ${repo_root} stash pop brings them back."
  fi
  previous="$(git rev-parse HEAD)"
  if [[ -n "${DEVELOPMENT_REVISION}" ]]; then
    target="${previous}"
    [[ "${target}" == "${DEVELOPMENT_REVISION}" ]] \
      || fail "--development-candidate revision differs from this checkout. Nothing was changed."
  else
  git fetch --quiet origin "+refs/heads/main:refs/remotes/origin/main" \
    || fail "could not fetch Carbon's main from origin."
  if [[ -n "${RELEASE}" ]]; then
    # Origin's tag itself, never a branch or a local tag of that name.
    git fetch --quiet origin "+refs/tags/${RELEASE}:refs/tags/${RELEASE}" 2>/dev/null \
      || fail "--release ${RELEASE}: origin has no such release tag. Nothing was changed."
    target="$(git rev-parse --verify "refs/tags/${RELEASE}^{commit}")"
  elif [[ "${REF}" == "main" || "${REF}" == "origin/main" ]]; then
    target="$(git rev-parse --verify 'refs/remotes/origin/main^{commit}')"
  elif git fetch --quiet origin "${REF}" 2>/dev/null; then
    target="$(git rev-parse --verify 'FETCH_HEAD^{commit}')"
  else
    target="$(git rev-parse --verify --quiet "${REF}^{commit}")" \
      || fail "--ref ${REF}: origin has no such branch, tag or commit."
  fi
  if [[ -n "${RELEASE}" ]]; then
    git merge-base --is-ancestor "${target}" refs/remotes/origin/main \
      || fail "--release ${RELEASE} (${target:0:12}) is not in Carbon's main, so it is not a release: releases are cut from main (clean_accepted_checkout_required). Nothing was changed."
  fi
  git merge-base --is-ancestor "${target}" refs/remotes/origin/main \
    || fail "--ref ${REF} (${target:0:12}) is not in Carbon's main, and setup accepts only a revision in main (clean_accepted_checkout_required). Use --ref main, or a commit or tag on main."
  fi
  if [[ "${PYTORCH}" == 1 ]]; then
    target_installer="$(git show "${target}:scripts/install_miner.sh" 2>/dev/null || true)"
    pytorch_label="--pytorch"
    [[ "${target_installer}" == *"${pytorch_label})"* ]] \
      || fail "the installer at ${target:0:12} has no --pytorch selection. Nothing was changed. Choose a newer revision with a matching Torch analysis image."
  fi
  if [[ "${UPDATE}" == 1 ]]; then
    # The installer at the target carries on with these options; one from
    # before --update existed would refuse it after the checkout had moved.
    # It knows --update when its option parser has that case label (built
    # here from parts, so this test does not match its own text).
    target_installer="$(git show "${target}:scripts/install_miner.sh" 2>/dev/null || true)"
    update_label="--update"
    [[ "${target_installer}" == *"${update_label})"* ]] \
      || fail "the installer at ${target:0:12} has no --update. Run it without --update: ${self} --ref ${REF}"
  fi
  if [[ -n "${RELEASE}" ]]; then
    # The release's own installer carries on (below), so it must know
    # --release, as with --update above. Releases before this option cannot
    # be installed this way; they can be built.
    target_installer="$(git show "${target}:scripts/install_miner.sh" 2>/dev/null || true)"
    release_label="--release"
    [[ "${target_installer}" == *"${release_label})"* ]] \
      || fail "the installer at ${RELEASE} (${target:0:12}) has no --release, so this release cannot be pulled by it. Nothing was changed. Build its images on this machine instead: ${self} --ref ${RELEASE}"
    # --update moves forward only: to this install's revision or a newer
    # release, never back. Going back is a plain install, named on purpose.
    if [[ "${UPDATE}" == 1 && "${target}" != "${previous}" ]] \
      && git merge-base --is-ancestor "${target}" "${previous}"; then
      fail "--update moves forward only, and ${RELEASE} (${target:0:12}) is older than this install (${previous:0:12}). Nothing was changed. Name a newer release, or install this one without --update: ${self} --release ${RELEASE}"
    fi
    # Every record is fetched and checked before the checkout moves.
    fetch_release_records "${target}"
    echo "Release ${RELEASE}: its records name ${#RELEASE_KINDS[@]} images, each by digest."
  fi
  if [[ "${target}" != "${previous}" ]]; then
    git checkout --quiet --detach "${target}"
    echo "Carbon moved from ${previous:0:12} to ${target:0:12}."
  else
    echo "Carbon at ${target:0:12}, unchanged."
  fi
  if [[ "$(sha256sum < "${self}" | cut -d' ' -f1)" != "${self_digest}" ]]; then
    echo "The installer changed at ${target:0:12}; that version carries on."
    CARBON_INSTALL_AT="${target}" exec bash "${self}" \
      ${original_args[@]+"${original_args[@]}"}
  fi
fi

# Editable uv sync can create ignored egg-info/build metadata in this checkout.
# Refuse every pre-existing ignored source before that happens, including a
# pre-existing output directory: only this install's newly created metadata
# may be removed after bootstrap. The installed Python verifier below still
# checks the full revision, tree and archive identity before any image build.
if [[ -n "${DEVELOPMENT_REVISION}" ]]; then
  [[ "$(git rev-parse HEAD)" == "${DEVELOPMENT_REVISION}" ]] \
    || fail "local DEVELOPMENT source revision differs before bootstrap."
  [[ "$(git rev-parse 'HEAD^{tree}')" == "${DEVELOPMENT_TREE}" ]] \
    || fail "local DEVELOPMENT source tree differs before bootstrap."
  # The worker build inputs only (carbon/reconstruction/worker/build_inputs.txt), in plain shell: this runs before the
  # environment exists, so it needs only git and sha256sum. It prints the same bytes build_inputs.py hashes.
  build_inputs="$(git show HEAD:carbon/reconstruction/worker/build_inputs.txt \
    | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e '/^#/d' -e '/^$/d')" \
    || fail "could not read the worker build inputs file."
  [[ -n "${build_inputs}" ]] || fail "the worker build inputs file is empty."
  mapfile -t build_input_paths <<< "${build_inputs}"
  build_listing="$(git ls-tree -r --full-tree HEAD -- "${build_input_paths[@]}")" \
    || fail "could not list the worker build inputs."
  for build_input in "${build_input_paths[@]}"; do
    printf '%s\n' "${build_listing}" | cut -f2- | awk -v p="${build_input}" \
      'index($0, p) == 1 && (length($0) == length(p) || substr($0, length(p) + 1, 1) == "/") { found = 1 } END { exit !found }' \
      || fail "worker build input missing at this revision: ${build_input}"
  done
  source_digest="sha256:$(git ls-tree -r --full-tree HEAD -- "${build_input_paths[@]}" | sha256sum | cut -d' ' -f1)"
  [[ "${source_digest}" == "${DEVELOPMENT_SOURCE_TREE_DIGEST}" ]] \
    || fail "local DEVELOPMENT source archive differs before bootstrap."
  [[ -z "$(git status --porcelain=v1 --untracked-files=all)" ]] \
    || fail "local DEVELOPMENT source has changes before bootstrap."
  ignored="$(git ls-files --others --ignored --exclude-standard --directory)" \
    || fail "could not check ignored DEVELOPMENT source before bootstrap."
  while IFS= read -r path; do
    case "${path}" in
      ""|.venv/|.venv-jax-macos/|.carbon-local/|.pytest_cache/|.ruff_cache/|\
      .carbon-artifacts/|.agent/runtime/|website/ask-carbon/.wrangler/) ;;
      *) fail "development candidate has ignored runtime source before bootstrap: ${path}" ;;
    esac
  done <<< "${ignored}"
  for output in carbon.egg-info build; do
    [[ ! -e "${repo_root}/${output}" && ! -L "${repo_root}/${output}" ]] \
      || fail "development candidate has pre-existing bootstrap output: ${output}"
  done
  # Python imports during bootstrap/verification must not make ignored source
  # caches outside the isolated .venv. This does not change editable install.
  export PYTHONDONTWRITEBYTECODE=1
fi

step "3/6 Installing Carbon's locked environment"
export PATH="${HOME}/.local/bin:${PATH}"
if ! command -v uv >/dev/null 2>&1 || [[ "$(uv --version | awk '{print $2}')" != "${UV_VERSION}" ]]; then
  echo "Installing uv ${UV_VERSION} (Astral's installer) into ~/.local/bin."
  curl -LsSf "https://astral.sh/uv/${UV_VERSION}/install.sh" | sh
fi
# Every group a documented command runs with (`uv run --group ...`), so none
# of them re-syncs this environment.
CARBON_UV_GROUPS="science-jax chain archive mcp" network_step "step 3/6, installing the locked environment" ./scripts/dev/bootstrap.sh
if [[ -n "${DEVELOPMENT_REVISION}" ]]; then
  # These exact root directories were absent at the verified pre-bootstrap
  # boundary. Refuse links/files and unknown paths rather than deleting them.
  for output in carbon.egg-info build; do
    path="${repo_root}/${output}"
    if [[ -e "${path}" || -L "${path}" ]]; then
      [[ -d "${path}" && ! -L "${path}" ]] \
        || fail "bootstrap output is not an owned directory: ${output}"
      if [[ "${output}" == carbon.egg-info ]]; then
        while IFS= read -r -d '' entry; do
          [[ -f "${entry}" && ! -L "${entry}" ]] \
            || fail "bootstrap created non-file metadata; no output was removed."
          case "${entry##*/}" in
            PKG-INFO|SOURCES.txt|dependency_links.txt|entry_points.txt|\
            requires.txt|top_level.txt|not-zip-safe) ;;
            *) fail "bootstrap created unexpected metadata; no output was removed." ;;
          esac
        done < <(find "${path}" -mindepth 1 -maxdepth 1 -print0)
        rm -f -- "${path}/PKG-INFO" "${path}/SOURCES.txt" \
          "${path}/dependency_links.txt" "${path}/entry_points.txt" \
          "${path}/requires.txt" "${path}/top_level.txt" \
          "${path}/not-zip-safe"
      fi
      rmdir -- "${path}" \
        || fail "bootstrap output was not empty after owned metadata removal."
    fi
  done
fi
python="${repo_root}/.venv/bin/python"
setup_cli=("${python}" -m scripts.dev.miner_launchpad.environment_setup)
if [[ -n "${DEVELOPMENT_REVISION}" ]]; then
  "${python}" -m scripts.dev.miner_launchpad.installed verify-development-source \
    --revision "${DEVELOPMENT_REVISION}" \
    --tree "${DEVELOPMENT_TREE}" \
    --source-tree-digest "${DEVELOPMENT_SOURCE_TREE_DIGEST}" \
    || fail "local DEVELOPMENT source identity differs. No image was built."
fi

#: current_image MANIFEST: whether MANIFEST names a worker built from this
#: checkout's exact source tree that Docker still holds (installed.current).
current_image() {
  if [[ -n "${DEVELOPMENT_REVISION}" ]]; then
    [[ "$("${python}" -m scripts.dev.miner_launchpad.installed current --manifest "$1" \
      --candidate-revision "${DEVELOPMENT_REVISION}" \
      --candidate-tree "${DEVELOPMENT_TREE}" \
      --candidate-source-tree-digest "${DEVELOPMENT_SOURCE_TREE_DIGEST}" 2>/dev/null)" == "yes" ]]
  else
    [[ "$("${python}" -m scripts.dev.miner_launchpad.installed current --manifest "$1" 2>/dev/null)" == "yes" ]]
  fi
}

# Every install, not only --update: a plain run moves the checkout to the
# latest main too, and an old GPU worker would then be checked again, and
# written into the profile, beside images of the new revision.
gpu_build="${GPU}"
if [[ "${GPU}" == 0 ]] \
  && [[ "$("${setup_cli[@]}" gpu-installed --state-dir "${STATE_DIR}")" == "yes" ]]; then
  if [[ -n "${RELEASE}" ]]; then
    echo "A GPU worker was built here before; this install pulls it too."
  else
    echo "A GPU worker was built here before; this install rebuilds it too."
  fi
  gpu_build=1
fi

if [[ -n "${DEVELOPMENT_REVISION}" && "${PYTORCH}" == 0 ]]; then
  dev_pair_args=(
    --artifacts-root "${artifacts}"
    --revision "${DEVELOPMENT_REVISION}"
    --tree "${DEVELOPMENT_TREE}"
    --source-tree-digest "${DEVELOPMENT_SOURCE_TREE_DIGEST}"
  )
  # The artifact verifier reads the two normal manifest paths and inspects
  # Docker. It never loads or builds an image. An invalid cache is a refusal,
  # not permission to silently rebuild from a different identity.
  if pair_status="$("${python}" -m scripts.dev.development_image_artifact verify-installed \
    "${dev_pair_args[@]}")"; then
    case "${pair_status}" in
      VERIFIED) cpu_build_gib=0 ;;
      ABSENT) cpu_build_gib="${IMAGES_GIB}" ;;
      *) fail "DEVELOPMENT image cache verifier returned an unknown status. No image was built." ;;
    esac
  else
    fail "DEVELOPMENT image cache is invalid or could not be verified. No image was built."
  fi
  check_image_space "$(( cpu_build_gib + gpu_build * (1 + PYTORCH) * GPU_GIB ))"
fi

worker_manifest="${artifacts}/${worker_kind}-worker-image.json"
gpu_manifest=""
gpu_release_record=""
#: The PyTorch GPU worker (`scripts/dev/torch_gpu_worker_image.sh`), built
#: with --gpu when the PyTorch backend is installed (Validator ruling: --gpu
#: selects the GPU worker of each installed backend).
torch_gpu_manifest=""
if [[ -n "${RELEASE}" ]]; then
  step "4/6 Pulling the released images of ${RELEASE} by digest"
  # Fetched again at the revision this installer runs at: a carried-on
  # installer did not run step 2 itself.
  fetch_release_records "$(git rev-parse HEAD)"
  kinds=("${worker_kind}" "${analysis_kind}")
  rebuild="${self} --ref ${RELEASE}"
  if [[ "${PYTORCH}" == 1 ]]; then
    rebuild+=" --pytorch"
    kinds+=(c03)
  fi
  if [[ "${gpu_build}" == 1 ]]; then
    kinds+=(accelerator)
    rebuild+=" --gpu"
    if [[ "${PYTORCH}" == 1 ]]; then
      kinds+=(torch-gpu)
    fi
  fi
  for kind in "${kinds[@]}"; do
    network_step "step 4/6, pulling the released images" "${python}" -m scripts.dev.worker_image_release pull \
      --record "${release_dir}/${kind}-worker-image.release.json" \
      --out "${release_dir}/${kind}-worker-image.json" \
      || fail "could not pull or verify the released ${kind} image of ${RELEASE} (above). Nothing was built, and nothing was recorded for setup. To build the images on this machine instead, run without --release: ${rebuild}"
  done
  echo "Pulled and verified ${kinds[*]} of ${RELEASE}; nothing was built."
  worker_manifest="${release_dir}/${worker_kind}-worker-image.json"
  analysis="${release_dir}/${analysis_kind}-worker-image.json"
  if [[ "${gpu_build}" == 1 ]]; then
    gpu_manifest="${release_dir}/accelerator-worker-image.json"
    if [[ "${PYTORCH}" == 1 ]]; then
      torch_gpu_manifest="${release_dir}/torch-gpu-worker-image.json"
    fi
  fi
  gpu_release_record="${release_dir}/accelerator-worker-image.release.json"
else
  step "4/6 Building the pinned images on this machine"
  if [[ "${pair_status:-}" == VERIFIED ]]; then
    # The build-space reserve was waived only for this exact installed pair.
    # Recheck it now and select its manifest directly: either builder could
    # otherwise start a new image if a cache member vanished between steps.
    current_image "${worker_manifest}" \
      || fail "verified DEVELOPMENT worker cache changed. No image was built."
    analysis="$("${python}" -m scripts.dev.development_image_artifact verify-installed \
      "${dev_pair_args[@]}" --print-analysis-manifest)" \
      || fail "verified DEVELOPMENT image pair changed. No image was built."
    [[ -f "${analysis}" ]] \
      || fail "verified DEVELOPMENT analysis manifest vanished. No image was built."
    echo "The exact DEVELOPMENT worker and analysis pair is present; using it without a build."
  else
    # Another install sharing this checkout may have built them at this very
    # source tree already (LA-F16). A rebuild would be a new image with a new
    # id, written over the manifest that install recorded, and its analysis
    # image and compute check would no longer match. So a worker whose
    # manifest names this exact source tree, and whose image Docker still
    # holds, is used again; the analysis image built on it then is too.
    if current_image "${worker_manifest}"; then
      echo "The worker image built here from this exact source tree is still present; using it again."
    else
      if [[ "${PYTORCH}" == 1 ]]; then
        network_step "step 4/6, building the PyTorch worker image" ./scripts/dev/torch_worker_image.sh "${worker_manifest}"
      else
        network_step "step 4/6, building the worker image" ./scripts/dev/c03_worker_image.sh "${worker_manifest}"
      fi
    fi
    # The build's one JSON line is read only after the step succeeds: piped straight into the reader, a failed or
    # timed-out build reached it as empty input, and the miner saw a JSON traceback instead of the step's own error.
    analysis_rc=0
    analysis_document="$(
      network_step "step 4/6, building the analysis image" "${python}" -m carbon.development_session.research_image \
        --parent-manifest "${worker_manifest}" \
        --root "${artifacts}/research-images"
    )" || analysis_rc=$?
    if [[ "${analysis_rc}" != 0 ]]; then
      printf 'Carbon install stopped: building the analysis image did not finish (step 4/6, status %s; its output is above). Images already built are kept, so running the same command again continues from here.\n' \
        "${analysis_rc}" >&2
      exit "${analysis_rc}"
    fi
    analysis="$("${python}" -c 'import json, sys; print(json.load(sys.stdin)["manifest"])' <<< "${analysis_document}")"
  fi
  if [[ "${gpu_build}" == 1 ]]; then
    if current_image "${artifacts}/accelerator-worker-image.json"; then
      echo "The GPU worker built here from this exact source tree is still present; using it again."
    else
      network_step "step 4/6, building the GPU worker image" ./scripts/dev/accelerator_worker_image.sh "${artifacts}/accelerator-worker-image.json"
    fi
    gpu_manifest="${artifacts}/accelerator-worker-image.json"
    if [[ "${PYTORCH}" == 1 ]]; then
      if current_image "${artifacts}/torch-gpu-worker-image.json"; then
        echo "The PyTorch GPU worker built here from this exact source tree is still present; using it again."
      else
        network_step "step 4/6, building the PyTorch GPU worker image" ./scripts/dev/torch_gpu_worker_image.sh "${artifacts}/torch-gpu-worker-image.json"
      fi
      torch_gpu_manifest="${artifacts}/torch-gpu-worker-image.json"
    fi
  fi
fi

# The install records image ids; a later build must not have removed or retagged one it recorded.
# A --gpu install builds the C-03 parent three times, and one shared tag let the last build retag the
# others' (the CPU parent, which the CPU Torch worker was built FROM, was lost; val4090, 2026-10-29).
# So every recorded image of this source tree must still be in Docker before it is recorded, or the install
# stops with a typed code and records nothing.
verify_recorded_images_present() {
  local missing
  # The venv interpreter, else python3 or python (a minimal host and Targon's canonical sandbox have no python3 on
  # PATH); a typed refusal when there is none. CARBON_IMAGE_CHECK_PYTHON names another first, for a test that needs the
  # real one (install_validator.sh refuses it on a real install).
  local check_python
  check_python="$(bash "${repo_root}/scripts/dev/resolve_python.sh" "${CARBON_IMAGE_CHECK_PYTHON:-${python}}")" \
    || fail "installed_image_check_python_missing: no Python interpreter to check the recorded images with. Nothing was recorded."
  missing="$("${check_python}" - "${worker_manifest}" "${analysis:-}" "${gpu_manifest:-}" \
    "${torch_gpu_manifest:-}" "${artifacts}" <<'PY'
import json
import pathlib
import re
import subprocess
import sys

IMAGE = re.compile(r"sha256:[0-9a-f]{64}")
worker, analysis, gpu, torch_gpu, artifacts = sys.argv[1:6]


def load(path):
    try:
        document = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return document if isinstance(document, dict) else None


current = (load(worker) or {}).get("source_tree_digest")
paths = [worker, analysis, gpu, torch_gpu]
# A parent manifest of an earlier source tree may name an image that was removed on purpose.
for name in (
    "torch-parent-worker-image.json",
    "accelerator-parent-worker-image.json",
    "torch-gpu-parent-worker-image.json",
):
    document = load(pathlib.Path(artifacts) / name)
    if document is not None and current is not None and document.get("source_tree_digest") == current:
        paths.append(str(pathlib.Path(artifacts) / name))

def present(image):
    return (
        subprocess.run(
            ["docker", "image", "inspect", image], capture_output=True, check=False
        ).returncode
        == 0
    )


CHILDREN = {
    "torch-worker-image.json": "torch-parent-worker-image.json",
    "accelerator-worker-image.json": "accelerator-parent-worker-image.json",
    "torch-gpu-worker-image.json": "torch-gpu-parent-worker-image.json",
}
for path in paths:
    document = load(path) if path else None
    image = (document or {}).get("image_id")
    if not isinstance(image, str) or not IMAGE.fullmatch(image):
        continue
    if not present(image):
        print("installed_image_missing " + pathlib.Path(path).name + " " + image)
        continue
    # A child worker is only as good as the parent it was built FROM: its base must be the parent this install
    # recorded for it, and Docker must hold that image.
    parent_name = CHILDREN.get(pathlib.Path(path).name)
    parent = load(pathlib.Path(path).with_name(parent_name)) if parent_name else None
    if parent is not None and parent.get("source_tree_digest") != document.get(
        "source_tree_digest"
    ):
        parent = None  # an earlier tree's parent manifest is not this worker's parent
    base = (document or {}).get("base_image_digest")
    if parent is not None and (parent.get("image_id") != base or not present(base)):
        print("installed_worker_parent_stale " + pathlib.Path(path).name + " " + str(base))
PY
  )" || fail "installed_image_check_failed: could not read the recorded image manifests. Nothing was recorded."
  [[ -z "${missing}" ]] || fail "${missing//$'\n'/; }. Docker no longer holds an image this install recorded, or a recorded worker was built FROM a parent that is not the recorded one (installed_image_missing / installed_worker_parent_stale). Nothing was recorded; run the installer again."
}
verify_recorded_images_present

# Every catalog entry's library image (CPU as well as GPU) is built offline with
# the pinned uv image (carbon/development_session/library_bundles.py, UV_IMAGE):
# pulled here by digest when Docker lacks it. It was pulled only for a GPU
# install, so a CPU-only install built 0 of 241 catalog entries ('required local
# image absent', M1 rc37 on a fresh Docker 28 host). Never fatal: the catalog
# build and GPU practice then say it is missing, with this command.
if true; then
  uv_image="$(grep -o 'UV_IMAGE = "[^"]*"' "${repo_root}/carbon/development_session/library_bundles.py" 2>/dev/null | head -n1 | cut -d'"' -f2 || true)"
  if [[ -n "${uv_image}" ]] && ! docker image inspect "${uv_image}" >/dev/null 2>&1; then
    if docker pull "${uv_image}" >/dev/null 2>&1; then
      echo "Pulled the pinned uv image the catalog and GPU builds prepare with."
    else
      echo "Could not pull the pinned uv image the catalog and GPU builds prepare with; catalog installs and GPU practice say so until it is here. Run: docker pull ${uv_image}"
    fi
  fi
fi

step "5/6 Recording the images and checking setup against them"
mkdir -p "${STATE_DIR}"
chmod 700 "${STATE_DIR}"
"${python}" -m scripts.dev.miner_launchpad.installed write \
  --state-dir "${STATE_DIR}" \
  --image-manifest "${worker_manifest}" \
  --analysis-image-manifest "${analysis}" \
  ${gpu_manifest:+--gpu-image-manifest "${gpu_manifest}"} \
  ${torch_gpu_manifest:+--torch-gpu-image-manifest "${torch_gpu_manifest}"} \
  $([[ -n "${DEVELOPMENT_REVISION}" ]] || echo --clear-development-candidate) \
  ${gpu_release_record:+--gpu-release-record "${gpu_release_record}"}
if [[ -n "${DEVELOPMENT_REVISION}" ]]; then
  "${python}" -m scripts.dev.miner_launchpad.installed bind-development-candidate \
    --state-dir "${STATE_DIR}" \
    --revision "${DEVELOPMENT_REVISION}" \
    --tree "${DEVELOPMENT_TREE}" \
    --source-tree-digest "${DEVELOPMENT_SOURCE_TREE_DIGEST}"
fi
"${setup_cli[@]}" after-install --state-dir "${STATE_DIR}"
# The backbone catalog is built over this install's construction parent: an
# update that rebuilt the parent leaves every entry uninstalled (M1 E2E
# R7-1), and a newcomer should never have to know to install it (E2). When
# a runner profile exists and entries are missing for the current parent,
# it starts here in the background, said first; the page shows its
# progress. A new install has no profile yet: shared setup starts it once
# Review writes one, through either the page or MCP.
catalog_missing="$("${setup_cli[@]}" catalog-needed --state-dir "${STATE_DIR}" 2>/dev/null || true)"
if [[ "${catalog_missing}" =~ ^[0-9]+$ ]]; then
  echo
  echo "The backbone catalog needs ${catalog_missing} entries built over this install's construction parent."
  echo "Starting it in the background now (about 20 to 40 minutes on 8 or more CPUs, about 2 hours on 4 CPUs; 8 or more are recommended, 4 stays the minimum); each Challenge's starting backbone installs first, so a first practice can run within a few minutes; the Control Center's setup shows the progress. Everything else is ready now."
  "${python}" -B -m scripts.dev.miner_launchpad.catalog_build start --state-dir "${STATE_DIR}" >/dev/null \
    || echo "The catalog install could not start; the Control Center's setup offers it again, or run: ${python} -B -m scripts.dev.catalog_install --state-dir ${STATE_DIR}"
fi

subnet=567
[[ "${NETWORK}" != finney ]] || subnet=116
cat <<EOF

Next, in a terminal of your own (Carbon never holds your key):
  ${network_env}${repo_root}/.venv/bin/carbon-miner-signer --enable-fee-burns ${NETWORK:-testnet} --wallet <your wallet> --hotkey <your hotkey>

Then, in the Control Center:
  - Wallet & Identity: confirm your hotkey is registered on subnet ${subnet}
    (it prepares the unsigned call and the command to run if not; you sign
    it in your own wallet).
  - Set up your environment: inference, compute and agent; the image paths
    and the evaluation endpoint are filled in for you.
  - Challenges: choose what to mine, then launch.
EOF

if [[ "${START}" == 1 ]]; then
  step "6/6 Starting the Control Center"
else
  step "6/6 Control Center (not started: --no-start)"
fi
#: remote_line: on a rented server reached over SSH, the one command the
#: miner runs on their own computer to reach the page (M1 E2E E1).
remote_line() {
  [[ -n "${SSH_CONNECTION:-}" ]] || return 0
  local host private_note=""
  host="$(printf '%s' "${SSH_CONNECTION}" | cut -d' ' -f3)"
  # The address this server sees may be a private one (a cloud's internal network, a NAT): it is not reachable
  # from the miner's own computer, so it is never printed as the address to use.
  case "${host}" in
    ""|10.*|127.*|169.254.*|192.168.*|172.1[6-9].*|172.2[0-9].*|172.3[0-1].*|::1|[fF][cCdD]*|[fF][eE]80:*)
      host="<your server's public address>"
      private_note=1 ;;
  esac
  echo "This is a remote machine. On your own computer, run:"
  echo "  ssh -N -L ${PORT}:127.0.0.1:${PORT} ${USER:-$(id -un)}@${host}"
  [[ -z "${private_note:-}" ]] || echo "  (use the address you connect to this machine with; the one it sees for itself is private)"
  echo "then open the link below there."
}
#: open_page_lines: the last lines: the remote line, then the page's link
#: carrying this install's session token, to this terminal only and never
#: to a log (M1 E2E E1: no token to fetch or paste). The token is kept in
#: the state directory and survives restarts and updates.
open_page_lines() {
  if [[ "${START}" == 0 ]]; then
    # --no-start (a validator or a build host): nothing is started and nothing listens on the port.
    # Say so first; the link below is for when it is started later (Validator, 2026-10-29).
    echo "The Control Center was not started (--no-start); nothing listens on port ${PORT} yet. When you start it with the command above, use the link below."
  fi
  remote_line
  if [[ ! -t 1 ]]; then
    # Captured or piped (tee, an agent, CI): never the token itself, which
    # would then sit in that capture (Validator, E1 review).
    echo "Open the Control Center at http://127.0.0.1:${PORT}; its session token is in ${STATE_DIR}/session-token (owner-only). Run this installer in a terminal to get a link that carries it."
  elif [[ "${page_link}" == http://127.0.0.1:"${PORT}"/* ]]; then
    echo "Open the Control Center (this link holds your session token; do not share it):"
    echo "${page_link}"
  else
    echo "Open the Control Center at http://127.0.0.1:${PORT}"
  fi
}
#: page_link_for: the page's link for the port the Control Center will use.
page_link_for() {
  page_link="$("${setup_cli[@]}" session-link --state-dir "${STATE_DIR}" --port "${PORT}" 2>/dev/null || true)"
}
page_link_for
launcher=("${repo_root}/.venv/bin/carbon-control-center")
[[ -x "${launcher[0]}" ]] \
  || launcher=("${python}" "${repo_root}/scripts/dev/miner_launchpad/controller.py")
start_command="${network_env}PYTHONDONTWRITEBYTECODE=1 ${launcher[*]} --state-dir ${STATE_DIR} --port ${PORT}"

# Units written before LA-F15 all had the default service's name, so one may
# run another state directory than its name's. This install never rewrites
# such a unit unless it is this install's own name and the miner says
# --service; it says what it found instead.
if [[ "${service_mode}" == 0 && -f "${UNIT}" ]]; then
  echo "Note: the user service ${SERVICE_NAME%.service} runs the Control Center of $(unit_state_dir "${UNIT}" || echo 'another state directory'), not this install's ${STATE_DIR}. This install left it alone. To run this install as that service instead, install again with --service."
fi
default_unit="${UNITS}/${DEFAULT_SERVICE}"
if [[ "${SERVICE_NAME}" != "${DEFAULT_SERVICE}" && -f "${default_unit}" ]] \
  && [[ "$(unit_state_dir "${default_unit}" || true)" == "${state_real}" ]]; then
  echo "Note: the user service ${DEFAULT_SERVICE%.service} runs this install's state directory, but that service belongs to the default state directory ${DEFAULT_STATE_DIR}: an installer from before LA-F15 rewrote it. This install left it alone; its own service is ${SERVICE_NAME%.service}. If you no longer use the default install's service, stop it with: systemctl --user disable --now ${DEFAULT_SERVICE%.service}. Otherwise run the default install again with --service, which gives it back its own state directory."
fi

if [[ "${service_mode}" == 1 ]]; then
  # The miner chose the service for this state directory, now or at an
  # earlier install: this install rewrites its own unit and starts it,
  # unless --no-start. An earlier unit's port is kept unless --port or
  # CARBON_PORT names another.
  if [[ "${own_unit}" == 1 && "${PORT_GIVEN}" == 0 ]]; then
    unit_port="$(sed -n 's/^ExecStart=.* --port \([0-9]*\)$/\1/p' -- "${UNIT}" | head -n 1)"
    if [[ -n "${unit_port}" ]]; then
      PORT="${unit_port}"
      start_command="${network_env}PYTHONDONTWRITEBYTECODE=1 ${launcher[*]} --state-dir ${STATE_DIR} --port ${PORT}"
      page_link_for
    fi
  fi
  command -v systemctl >/dev/null 2>&1 && systemctl --user show-environment >/dev/null 2>&1 \
    || fail "--service needs systemd's user manager (systemctl --user). On WSL, turn systemd on in /etc/wsl.conf; or start it yourself with: ${start_command}"
  mkdir -p "$(dirname -- "${UNIT}")"
  "${setup_cli[@]}" service-unit --state-dir "${STATE_DIR}" --port "${PORT}" ${network_args[@]+"${network_args[@]}"} > "${UNIT}.tmp"
  mv -f "${UNIT}.tmp" "${UNIT}"
  # The log carries the session token. The unit's UMask covers a log the
  # service creates; systemd leaves an existing one's mode alone, so this
  # makes it owner-only either way.
  log="${STATE_DIR}/control-center.log"
  [[ ! -L "${log}" ]] || fail "${log} is a symbolic link; remove it, then run this again."
  ( umask 077 && : >> "${log}" )
  chmod 600 "${log}"
  systemctl --user daemon-reload
  systemctl --user enable --quiet "${SERVICE_NAME}"
  if [[ "${START}" == 1 ]]; then
    systemctl --user restart "${SERVICE_NAME}"
    echo "The Control Center runs as the user service ${SERVICE_NAME%.service}, on http://127.0.0.1:${PORT}."
  else
    echo "The Control Center is installed as the user service ${SERVICE_NAME%.service}; it was not started."
  fi
  cat <<EOF
  This install's own service: ${SERVICE_NAME%.service} (state directory ${STATE_DIR}).
  Restart it:  systemctl --user restart ${SERVICE_NAME%.service}
  Stop it:     systemctl --user stop ${SERVICE_NAME%.service}
  Its state:   systemctl --user status ${SERVICE_NAME%.service}
  Its output:  tail -f ${STATE_DIR}/control-center.log
EOF
  # MINER-SURVIVE-REBOOT-01: the unit is enabled, but the user manager that
  # starts it runs at boot only when this user lingers; otherwise it waits
  # for a login. Turned on here when loginctl allows it without sudo (many
  # systems do, WSL included); otherwise the sudo command is printed. Never
  # fatal: the service runs now either way. Nothing else is touched.
  linger_user="${USER:-$(id -un)}"
  linger_state() {
    loginctl show-user "${linger_user}" -p Linger --value 2>/dev/null || true
  }
  if ! command -v loginctl >/dev/null 2>&1; then
    echo "Could not check whether your services start at boot: loginctl was not found. If they do not, the Control Center will not start after a reboot until you run: sudo loginctl enable-linger ${linger_user}"
  else
    if [[ "$(linger_state)" != "yes" ]]; then
      loginctl enable-linger "${linger_user}" >/dev/null 2>&1 || true
      if [[ "$(linger_state)" != "yes" ]]; then
        echo "The Control Center will not start after a reboot until you run: sudo loginctl enable-linger ${linger_user}"
      fi
    fi
    linger="$(linger_state)"
    echo "Start at boot without a login (linger) for ${linger_user}: ${linger:-unknown}."
  fi
  if grep -qiE 'microsoft|wsl' /proc/sys/kernel/osrelease 2>/dev/null; then
    echo "On WSL, Windows does not start WSL at boot: see \"After a reboot\" in docs/development/FRESH_MINER_JOURNEY.md for the one-time logon task that starts this distro."
  fi
  open_page_lines
  exit 0
fi

echo "Start it again later with:"
echo "  ${start_command}"
if [[ "${START}" == 0 || "${UPDATE}" == 1 ]]; then
  open_page_lines
  exit 0
fi
# Started here in the foreground: it prints the same link itself, last.
remote_line
export PYTHONDONTWRITEBYTECODE=1
exec "${launcher[@]}" --state-dir "${STATE_DIR}" --port "${PORT}"
