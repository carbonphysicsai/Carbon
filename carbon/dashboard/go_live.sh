#!/usr/bin/env bash
# The dashboard go-live: fetch the launch feeds, build the live site, dry-run the deploy.
# With --deploy it also deploys the Worker, sets its feed secrets and checks the public site.
#
#   bash carbon/dashboard/go_live.sh            # fetch + build + wrangler dry run, changes nothing
#   bash carbon/dashboard/go_live.sh --deploy   # the same, then deploy + secrets + verify
#
# Settings live outside the repository, in ~/.config/carbon (or $CARBON_CONFIG_DIR):
#   dashboard-feed-urls  comma-separated https feed URLs, one per launch Challenge
#                        (https://<door>/carbon/v1/feed/<challenge>); a door that answers 404
#                        has nothing published yet and its Challenge shows "Launching soon"
#   dashboard-feed-keys  the pinned feed public key(s), 64 hex, from the validator's configuration
#   closed-feeds/*.json  optional: the saved feed document of each version that is closed to new submissions
#   cloudflare-dashboard.token / cloudflare-account-id  as DASHBOARD_CLOUDFLARE_SETUP.md section 1
# Roll back with: npx wrangler@4.151.3 rollback --config carbon/dashboard/wrangler.dashboard.toml
set -euo pipefail

cd "$(dirname "$0")/../.."
config="${CARBON_CONFIG_DIR:-$HOME/.config/carbon}"
site="${CARBON_DASHBOARD_SITE:-$HOME/carbon-dashboard-site-$(date +%Y%m%d-%H%M%S)}"
wrangler="${WRANGLER:-npx wrangler@4.151.3}"
public="${DASHBOARD_PUBLIC_URL:-https://dashboard.carbonphysics.ai}"
toml=carbon/dashboard/wrangler.dashboard.toml

# closed versions keep their last signed board on the page: one saved feed document per closed version, saved while its
# door still answered (python -m carbon.dashboard fetch --url <feed url> --out "$config/closed-feeds/<name>.json")
closed_args=()
for saved in "$config"/closed-feeds/*.json; do
  if [ -f "$saved" ]; then
    closed_args+=(--closed-feed-file "$saved")
  fi
done

python -m carbon.dashboard live \
  --urls-file "$config/dashboard-feed-urls" \
  --keys-file "$config/dashboard-feed-keys" \
  --names carbon/dashboard/names.launch.json \
  ${closed_args[@]+"${closed_args[@]}"} \
  --out "$site"

if [ -f carbon/dashboard/loyalty.json ]; then
  mkdir -p "$site/data"
  cp carbon/dashboard/loyalty.json "$site/data/loyalty.json"
fi

$wrangler deploy --dry-run --config "$toml" --assets "$site"

if [ "${1:-}" != "--deploy" ]; then
  echo "Dry run only. Site built in $site. To go live: bash carbon/dashboard/go_live.sh --deploy"
  exit 0
fi

if [ -z "${CLOUDFLARE_API_TOKEN:-}" ]; then
  CLOUDFLARE_API_TOKEN="$(cat "$config/cloudflare-dashboard.token")"
  export CLOUDFLARE_API_TOKEN
fi
if [ -z "${CLOUDFLARE_ACCOUNT_ID:-}" ]; then
  CLOUDFLARE_ACCOUNT_ID="$(cat "$config/cloudflare-account-id")"
  export CLOUDFLARE_ACCOUNT_ID
fi

$wrangler deploy --config "$toml" --assets "$site"

secrets=".dashboard-secrets.tmp.json"
trap 'rm -f "$secrets"' EXIT
python - "$config" "$secrets" <<'PY'
import json, os, pathlib, sys
config, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
names_text = json.dumps(
    json.loads(pathlib.Path("carbon/dashboard/names.launch.json").read_text(encoding="utf-8")),
    sort_keys=True,
    separators=(",", ":"),
)
def _csv(p: pathlib.Path) -> str:
    items = []
    for raw in p.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if line:
            items.extend(tok.strip() for tok in line.split(",") if tok.strip())
    return ",".join(items)
fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
    json.dump({
        "FEED_URLS": _csv(config / "dashboard-feed-urls"),
        "FEED_KEYS": _csv(config / "dashboard-feed-keys"),
        "CHALLENGE_NAMES": names_text,
    }, handle)
PY
$wrangler secret bulk "$secrets" --config "$toml"

echo "Waiting for the Worker to pick up its feeds..."
sleep 70
curl -fsS "$public/data/index.json" | python -c '
import json, sys
index = json.load(sys.stdin)
print("fixture:", index["fixture"])
for board in index["boards"]:
    print(board["state"], board["slug"], board["code"] or "")
# a version closed to new submissions stays on the page from its saved board, marked version_closed: not a failure
bad = [b for b in index["boards"] if b["state"] != "ACCEPTED" and b["code"] != "version_closed"]
if index["fixture"] or not index["boards"] or bad:
    sys.exit("CHECK FAILED: roll back with wrangler rollback")
print("live: every listed board is ACCEPTED or a closed version")
'
