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
