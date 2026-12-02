#!/usr/bin/env bash
# Build and deploy the standalone Carbon Holdernomics site (holders.carbonphysics.ai).
#
#   bash carbon/holders_dashboard/go_live.sh            # build + wrangler dry-run (changes nothing)
#   bash carbon/holders_dashboard/go_live.sh --deploy   # build + deploy to holders.carbonphysics.ai
#
# Roll back with:
#   npx --yes wrangler@4.151.3 rollback --config carbon/holders_dashboard/wrangler.holders.toml
set -euo pipefail

cd "$(dirname "$0")/../.."
site="${CARBON_HOLDERS_SITE:-$(mktemp -d "${TMPDIR:-/tmp}/carbon-holders-site.XXXXXX")}"
wrangler="${WRANGLER:-npx --yes wrangler@4.151.3}"
public="${HOLDERS_PUBLIC_URL:-https://holders.carbonphysics.ai}"
toml="carbon/holders_dashboard/wrangler.holders.toml"

PY_BIN="${PYTHON_BIN:-}"
if [ -z "$PY_BIN" ]; then
  PY_BIN="$(ls "$HOME"/.local/share/uv/python/*/bin/python3 2>/dev/null | head -n1 || command -v python3)"
fi

PYTHONPATH="." "$PY_BIN" -m carbon.holders_dashboard.build --out "$site"

$wrangler deploy --dry-run --config "$toml" --assets "$site"

if [ "${1:-}" != "--deploy" ]; then
  echo "Dry run complete. Built static site at: $site"
  echo "To push live: bash carbon/holders_dashboard/go_live.sh --deploy"
  exit 0
fi

$wrangler deploy --config "$toml" --assets "$site"

echo "Deployed $public successfully."
