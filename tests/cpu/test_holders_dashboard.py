from __future__ import annotations

import json
import re
from pathlib import Path

from carbon.holders_dashboard.build import build_holders_site


def test_holders_dashboard_build_and_security_invariants(tmp_path: Path) -> None:
    sample_loyalty = tmp_path / "loyalty.json"
    sample_loyalty.write_text(
        json.dumps(
            {
                "schema": "carbon.loyalty.dashboard.v2",
                "snapshotBlock": 9624735,
                "vault": {"freeReservoirAlpha": "18420.00"},
                "ignitionPool": {"name": "The Ignition Pool", "lockedPotAlpha": "15000.00"},
                "summary": {"eligibleHolders": 101, "totalEligiblePrincipalAlpha": "135884.59"},
                "leaderboard": [],
                "lookupByColdkey": {},
            }
        ),
        encoding="utf-8",
    )

    out = build_holders_site(tmp_path / "site", sample_loyalty)
    assert (out / "index.html").is_file()
    assert (out / "style.css").is_file()
    assert (out / "holders.js").is_file()
    assert (out / "fonts" / "neue-0.otf").is_file()
    assert (out / "fonts" / "neue-1.otf").is_file()
    assert (out / "brand" / "brand-2.svg").is_file()
    assert (out / "data" / "loyalty.json").is_file()

    html = (out / "index.html").read_text(encoding="utf-8")
    js = (out / "holders.js").read_text(encoding="utf-8")
    css = (out / "style.css").read_text(encoding="utf-8")
    combined = html + "\n" + js + "\n" + css

    # Strict self-hosted CSP, zero external script/style CDNs, zero inline styles
    assert "default-src 'self'" in html
    assert "tailwindcss" not in combined
    assert "innerHTML" not in js
    assert 'style="' not in html
    assert 'setAttribute("style"' not in js

    # Brand Board & Step 1-5 guardrails
    assert "\u2014" not in combined, "Em dashes are forbidden by Carbon Brand Board"
    assert re.search(r"\bunlocks?\b", combined, re.IGNORECASE) is None, "Use activate/starts/qualifies instead of unlock"
    assert "PROJ." not in combined.upper(), "Do not display PROJ. APY labels"
    assert ".alpha-sym" in css and "text-transform:none" in css and "alpha-sym" in js
    assert "computeLoyaltyDailyRates" in js
    assert "VERIFY_WITH_CONTRACT" in js
    assert "qualifyingWallets: 124" in js
    assert "eligiblePrincipalAlpha: 246996" in js
    assert "tier2PrincipalCapBps" not in js, "Artificial 0.5%/day Tier-2 cap removed"
    assert "(beyond a 10 " in js and "gas/dust buffer)" in js
    assert "flowSplit: { miners: 16, treasury: 0, holders: 84 }" in js
    assert "100% Overflow" in js
    assert "/api/metrics.json" in (
        Path(__file__).resolve().parents[2]
        / "carbon"
        / "holders_dashboard"
        / "worker"
        / "index.mjs"
    ).read_text(encoding="utf-8")
    assert "Estimate My Rewards" in js
    assert "By Longest Streak" in js and "By Survivor Bonus" in js
    assert "◆ OPEN" in js and "◆ ENTRY OPEN" not in js
    assert "Tier-2 weight" not in js and "TIER-2" not in combined.upper()
    assert "Daily Loyalty" in js and "Ignition bonus" in js
    assert "ILLUSTRATIVE PREVIEW" not in combined and "PREVIEW DATA" not in combined and "auto-hydrates" not in combined
    assert "compact-flow" not in combined, "Duplicate mid-page emissions bar removed from Screen 1"
    assert "Full rules & math" in js and "Ignition weighting & exit rules" in js
    assert "Eligibility & Exclusions" in js and "Permanent Loyalty Math" in js
    assert "Partial Sales & Validator Moves" in js and "Ignition Pool & Last Holders Standing" in js
    assert "ms-pos-0" in css and "ms-lbl-1" in css and "--bg:#121212" in css
    assert "Seated (90d Max)" in js
    assert "holders.carbonphysics.ai" in (
        Path(__file__).resolve().parents[2]
        / "carbon"
        / "holders_dashboard"
        / "wrangler.holders.toml"
    ).read_text(encoding="utf-8")


def test_worker_api_metrics_json_endpoint_and_cors() -> None:
    import subprocess

    worker_mjs = (
        Path(__file__).resolve().parents[2]
        / "carbon"
        / "holders_dashboard"
        / "worker"
        / "index.mjs"
    )
    script = f"""
import worker from {json.dumps(str(worker_mjs))};

// Stub fetch to simulate Finney RPC batch with 25,000 alpha parked & free reservoir on CarbonLoyaltyVault
globalThis.fetch = async (_url, init) => {{
  const batch = JSON.parse(init.body);
  const rao25k = "0x" + (25000n * 1000000000n).toString(16);
  const results = batch.map((item) => {{
    if (item.method === "eth_blockNumber") return {{ id: item.id, result: "0x92fc00" }};
    if (item.params[0].data === "0x5629f30e") return {{ id: item.id, result: rao25k }};
    if (item.params[0].data === "0x1d810308") return {{ id: item.id, result: rao25k }};
    return {{ id: item.id, result: "0x0" }};
  }});
  return new Response(JSON.stringify(results), {{ status: 200 }});
}};

const optRes = await worker.fetch(new Request("https://holders.carbonphysics.ai/api/metrics.json", {{ method: "OPTIONS" }}), {{}});
const getRes = await worker.fetch(new Request("https://holders.carbonphysics.ai/api/metrics.json", {{ method: "GET" }}), {{ CACHE_SECONDS: "60" }});
const body = await getRes.json();
console.log(JSON.stringify({{
  optStatus: optRes.status,
  cors: getRes.headers.get("Access-Control-Allow-Origin"),
  cache: getRes.headers.get("Cache-Control"),
  body,
}}));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        check=True,
        capture_output=True,
        text=True,
    )
    out = json.loads(proc.stdout.strip())
    assert out["optStatus"] == 204
    assert out["cors"] == "*"
    assert out["cache"] == "public, max-age=60"

    doc = out["body"]
    assert doc["schema"] == "carbon.holdernomics.metrics.v1"
    assert doc["chainId"] == 964 and doc["netuid"] == 116
    assert doc["rateBasis"] == "live_reservoir_modeled"
    assert doc["loyaltyVaultBalanceAlpha"] == 25000.0
    assert doc["rates"]["tier2VaultDripBps"] == 400
    assert doc["rates"]["tier2PrincipalCapBps"] is None
    assert doc["loyaltyVault"]["overflowShareBps"] == 10000
    assert doc["ignitionPool"]["gasDustBufferAlpha"] == 10
    assert doc["ignitionPool"]["spotOnly"] is True
    assert doc["qualifiedHolderCount"] == 124
    assert doc["qualifiedFloatAlpha"] == 246995.7
    # 4% of 25,000 = 1,000 alpha/d across 111,111.11 matured -> +9.00 alpha/d Loyalty at 1.0x + 3.20 base = 12.20 alpha/d -> 445.3% APR
    assert abs(doc["apr90DayHolderPct"] - 445.3) < 0.2
    assert abs(doc["aprShortTermBasePct"] - 116.8) < 0.1
    assert doc["apyShortTermBasePct"] > 220.0

