/* Carbon Holdernomics (holders.carbonphysics.ai)
 * Pure DOM nodes only (zero inline styles, strict CSP `default-src 'self'`).
 * Reconciled against CarbonLoyaltyVault.sol, loyalty-engine.mjs, and the
 * 59-day Finney SN116 archive replay (#9,211,242 -> #9,624,735).
 */
(function () {
  "use strict";

  // =========================================================================
  // STEP 0: VERIFIED SOURCE-OF-TRUTH CONFIGURATION
  // =========================================================================
  var HOLDERNOMICS_CONFIG = {
    // Immutable / Engine-Verified Rules (CarbonLoyaltyVault.sol + loyalty-engine.mjs):
    netuid: 116,
    chainId: 964,
    genesisBlock: 9211242,
    blocksPerDay: 7200,
    minEligiblePrincipalAlpha: 50,      // loyalty-engine.mjs: MIN_ELIGIBLE_PRINCIPAL_RAO = 50 alpha (Bitstarter 24 exempt)
    autoPushMinAlpha: 2,                // loyalty-engine.mjs: AUTO_PUSH_MIN_DELTA_RAO = 2 alpha
    ignitionGasBufferAlpha: 10,         // loyalty-engine.mjs: IGNITION_GAS_BUFFER_RAO = 10 alpha tolerance on Day-30 principal
    ignitionEntryDays: 30,              // loyalty-engine.mjs: IGNITION_ENTRY_DAYS = 30n (strictly 30d, not 60d)
    ignitionHoldDays: 90,               // loyalty-engine.mjs: IGNITION_HOLD_DAYS = 90n (weighted strictly by alpha x campaign blocks held)
    ignitionStreamDays: 90,             // loyalty-engine.mjs: IGNITION_STREAM_DAYS = 90n (Days 91-180)
    ignitionMaxPotAlpha: 30000,         // loyalty-engine.mjs: IGNITION_HARD_CAP_RAO = 30,000 alpha
    ignitionReservoirShareBps: 5000,    // loyalty-engine.mjs: 50% of Day-30 free reservoir
    tier2VaultDripBps: 400,             // loyalty-engine.mjs: 4.0%/day of unreserved vault reservoir (uncapped participation math)
    tier2MaxAgeMultiplier: 1.5,         // loyalty-engine.mjs: computeDailyTier2Allocation scales 1.00x (Day 90) -> 1.50x (Day 180+)
    vaultMaxDailyDripBps: 600,          // DeployLoyaltyVault.s.sol: 6.0%/day immutable on-chain circuit breaker

    // Archive-Verified SN116 Human Holder Baseline (sn116_archive_replay_report.md @ #9,624,735 + bitstarter-24.json):
    qualifyingWallets: 124,             // 101 pure human spot coldkeys (>= 50 alpha) + 24 Bitstarter wallets (1 overlap = 124 unique wallets)
    eligiblePrincipalAlpha: 246996,     // 135,884.59 alpha verified spot human float + 111,111.11 alpha Bitstarter 24 = 246,995.70 alpha
    maturedPrincipalAlpha: 111111,      // 111,111.11 alpha Genesis-credited 90d principal active at launch (scales dynamically as spot matures)
    ignitionSpotPrincipalAlpha: 135885, // 100% of Ignition Pool reserved strictly for liquid open-market spot Alpha (Bitstarter excluded)

    // Launch-Anchored & Pre-Launch Preview Parameters:
    // VERIFY_WITH_CONTRACT: Campaign Day 1 anchors dynamically to `campaignStartBlock` at public launch;
    // entry closes at `campaignStartBlock + 216,000` blocks (30 days). Hydrates automatically from `/data/loyalty.json` when live.
    ignitionEntryCloseUtcIso: "2027-01-01T00:00:00Z",
    // VERIFY_WITH_CONTRACT: Modeled unreserved reservoir & survivor pool; replaced by live `vault.freeReservoirAlpha` & dropout events on launch.
    previewVaultPoolAlpha: 18420,
    previewIgnitionPotEstimateAlpha: 30000,
    previewRedistributedAlpha: 3840,
    // VERIFY_WITH_CONTRACT: Base validator staking rate per 1,000 alpha (~116.8% APR / ~221% APY); Loyalty rates derive via `computeLoyaltyDailyRates()`.
    previewBaseDailyPer1kAlpha: 3.20,
    survivorEventsLive: false,          // VERIFY_WITH_CONTRACT: Switches true when live dropout redistributions publish in `/data/loyalty.json`
    recentDropoutCount: 0,
    recentDropoutAlpha: 0,
    flowSplit: { miners: 16, treasury: 0, holders: 84 }
  };

  // Shared single-source-of-truth daily rate calculator (pure uncapped 4.0%/day reservoir participation):
  //  - Base staking (`< 90d`): `3.20 alpha/d` per `1,000 alpha`
  //  - Permanent Loyalty daily pool: `4.0%/day` (`tier2VaultDripBps = 400`) of unreserved free reservoir split pro-rata across
  //    qualified 90-day holders (`1.00x` at Day 90 scaling linearly to `1.50x` at Day 180+; bounded by the contract's
  //    immutable `6.0%/day` circuit breaker, with zero artificial 0.5%/day principal cap).
  function computeLoyaltyDailyRates(principalAlpha, reservoirOverride, maturedPoolOverride, addStakeToPool) {
    var p = Math.max(0, Number(principalAlpha) || 0);
    var scale = p / 1000;
    var basePer1k = HOLDERNOMICS_CONFIG.previewBaseDailyPer1kAlpha;
    var unreservedAlpha = reservoirOverride !== undefined && Number(reservoirOverride) > 0
      ? Number(reservoirOverride)
      : HOLDERNOMICS_CONFIG.previewVaultPoolAlpha;
    var baseMaturedPool = maturedPoolOverride !== undefined && Number(maturedPoolOverride) > 0
      ? Number(maturedPoolOverride)
      : HOLDERNOMICS_CONFIG.maturedPrincipalAlpha;
    var effectiveMaturedPool = Math.max(1, baseMaturedPool + (addStakeToPool ? p : 0));
    var dailyTier2PoolAlpha = unreservedAlpha * (HOLDERNOMICS_CONFIG.tier2VaultDripBps / 10000);
    var loyalty1xPer1k = (dailyTier2PoolAlpha / effectiveMaturedPool) * 1000;
    var loyaltyMaxPer1k = loyalty1xPer1k * HOLDERNOMICS_CONFIG.tier2MaxAgeMultiplier;
    var totalHolderMaxPer1k = basePer1k + loyaltyMaxPer1k;
    var multVsBase = totalHolderMaxPer1k / basePer1k;
    return {
      basePer1k: basePer1k,
      loyalty1xPer1k: loyalty1xPer1k,
      loyaltyMaxPer1k: loyaltyMaxPer1k,
      totalHolderMaxPer1k: totalHolderMaxPer1k,
      multVsBase: multVsBase,
      baseDaily: scale * basePer1k,
      loyalty1xDaily: scale * loyalty1xPer1k,
      loyaltyMaxDaily: scale * loyaltyMaxPer1k,
      totalHolderMaxDaily: scale * totalHolderMaxPer1k
    };
  }

  var SVG_NS = "http://www.w3.org/2000/svg";

  function h(tag, attrs) {
    var el = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        var v = attrs[k];
        if (v === null || v === undefined || v === false) return;
        if (k === "class") el.className = v;
        else if (k === "value") { el.value = String(v); el.setAttribute(k, String(v)); }
        else if (k.indexOf("on") === 0 && typeof v === "function") el.addEventListener(k.slice(2), v);
        else el.setAttribute(k, v === true ? "" : String(v));
      });
    }
    for (var i = 2; i < arguments.length; i++) appendChildSafe(el, arguments[i]);
    return el;
  }

  function svgEl(tag, attrs) {
    var el = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        if (attrs[k] !== null && attrs[k] !== undefined) el.setAttribute(k, String(attrs[k]));
      });
    }
    for (var i = 2; i < arguments.length; i++) {
      if (arguments[i]) el.appendChild(arguments[i]);
    }
    return el;
  }

  function appendChildSafe(parent, child) {
    if (child === null || child === undefined || child === false) return;
    if (Array.isArray(child)) {
      child.forEach(function (c) { appendChildSafe(parent, c); });
    } else if (child.nodeType) {
      parent.appendChild(child);
    } else {
      parent.appendChild(document.createTextNode(String(child)));
    }
  }

  // Dedicated Greek Alpha (`α`) span so bold display numbers never render a Latin `a` lookalike
  function alphaSym() {
    return h("span", { class: "alpha-sym", "aria-label": "alpha" }, "α");
  }

  function alphaQty(formattedNumber, suffix) {
    var frag = document.createDocumentFragment();
    frag.appendChild(document.createTextNode(String(formattedNumber) + " "));
    frag.appendChild(alphaSym());
    if (suffix) frag.appendChild(document.createTextNode(String(suffix)));
    return frag;
  }

  function fmtInt(n) {
    return Math.round(Number(n) || 0).toLocaleString("en-US");
  }

  function fmtDec(n, digits) {
    var d = digits === undefined ? 2 : digits;
    return (Number(n) || 0).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
  }

  function maskColdkey(ck) {
    var s = String(ck || "");
    if (s.length <= 16) return s;
    return s.slice(0, 6) + "..." + s.slice(-6);
  }

  function crownSvg() {
    return svgEl("svg", { viewBox: "0 0 24 16", class: "crown", "aria-hidden": "true" },
      svgEl("path", { d: "M2 14h20L20 4l-5 5-3-7-3 7-5-5z" })
    );
  }

  function progressBarSvg(pct, variant) {
    var clamped = Math.max(0, Math.min(100, Number(pct) || 0));
    var fillClass = variant === "green" ? "prog-green" : variant === "muted" ? "prog-muted" : "prog-red";
    return svgEl("svg", { viewBox: "0 0 100 7", preserveAspectRatio: "none", class: "prog-svg", "aria-hidden": "true" },
      svgEl("rect", { x: 0, y: 0, width: 100, height: 7, class: "prog-track" }),
      svgEl("rect", { x: 0, y: 0, width: clamped, height: 7, class: fillClass })
    );
  }

  // Unified Coordinate Milestone Track (`0%`, `33.3333%`, `66.6667%`, `100%`)
  // Diamonds and text labels share the exact same container width & percentage anchors.
  function milestoneTrackBlock(streakDays, variant) {
    var days = Math.max(0, Number(streakDays) || 0);
    var fillUnits;
    if (days <= 30) fillUnits = (days / 30) * 300;
    else if (days <= 90) fillUnits = 300 + ((days - 30) / 60) * 300;
    else fillUnits = 600 + (Math.min(90, days - 90) / 90) * 300;
    fillUnits = Math.max(0, Math.min(900, Math.round(fillUnits)));

    var fillClass = variant === "green" ? "ms-fill-green" : variant === "muted" ? "ms-fill-muted" : "ms-fill-red";
    var barSvg = svgEl("svg", { viewBox: "0 0 900 4", preserveAspectRatio: "none", class: "ms-bar-svg", "aria-hidden": "true" },
      svgEl("rect", { x: 0, y: 0, width: 900, height: 4, class: "ms-rail" }),
      svgEl("rect", { x: 0, y: 0, width: fillUnits, height: 4, class: fillClass })
    );

    var stopDays = [1, 30, 90, 180];
    var diamondNodes = stopDays.map(function (d, idx) {
      var reached = variant !== "muted" && days >= d;
      var stateCls = reached ? (d >= 90 ? " is-green" : " is-done") : "";
      return h("span", { class: "ms-diamond ms-pos-" + idx + stateCls, "aria-hidden": "true" });
    });

    return h("div", { class: "ms-coord-box" },
      h("div", { class: "ms-rail-wrap" }, barSvg, diamondNodes),
      h("div", { class: "ms-labels-track" },
        h("span", { class: "ms-lbl ms-lbl-0" }, "Day 1", h("span", { class: "ms-sub" }, " (Start)")),
        h("span", { class: "ms-lbl ms-lbl-1" }, "Day 30", h("span", { class: "ms-sub" }, " (Seat Locked)")),
        h("span", { class: "ms-lbl ms-lbl-2" }, h("b", null, "Day 90", h("span", { class: "ms-sub" }, " (Loyalty Active)"))),
        h("span", { class: "ms-lbl ms-lbl-3" }, "Day 180", h("span", { class: "ms-sub" }, " (Max 1.5×)"))
      )
    );
  }

  function flowBarSvg(minerPct, treasuryPct) {
    var m = Math.max(0, Number(minerPct) || 0);
    var t = Math.max(0, Number(treasuryPct) || 0);
    var l = Math.max(0, 100 - m - t);
    return svgEl("svg", { viewBox: "0 0 100 12", preserveAspectRatio: "none", class: "flow-svg", role: "img", "aria-label": "Daily emission split across active miners, Council cap, and Holder Loyalty Vault" },
      svgEl("rect", { x: 0, y: 0, width: m, height: 12, class: "flow-miners" }),
      svgEl("rect", { x: m, y: 0, width: t, height: 12, class: "flow-treasury" }),
      svgEl("rect", { x: m + t, y: 0, width: l, height: 12, class: "flow-holders" })
    );
  }

  function formatCountdownText(closeUtcMs) {
    var diff = closeUtcMs - Date.now();
    if (!(diff > 0)) return "ENTRY CLOSED · POT LOCKED";
    var totalMinutes = Math.floor(diff / 60000);
    var d = Math.floor(totalMinutes / 1440);
    var hr = Math.floor((totalMinutes % 1440) / 60);
    var mn = totalMinutes % 60;
    var pad = function (v) { return v < 10 ? "0" + v : String(v); };
    return "CLOSES IN " + pad(d) + "D : " + pad(hr) + "H : " + pad(mn) + "M";
  }

  function formatFutureDate(daysFromNow) {
    var dt = new Date(Date.now() + daysFromNow * 86400000);
    return dt.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
  }

  function initTheme() {
    var btn = document.getElementById("theme");
    if (!btn) return;
    var root = document.documentElement;
    function syncLabel() {
      var explicit = root.getAttribute("data-theme");
      var sysDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
      var isDark = explicit ? explicit === "dark" : sysDark;
      btn.textContent = isDark ? "Light" : "Dark";
      btn.setAttribute("aria-pressed", isDark ? "true" : "false");
    }
    try {
      var saved = localStorage.getItem("carbon-theme");
      if (saved === "light" || saved === "dark") root.setAttribute("data-theme", saved);
    } catch (_) {}
    syncLabel();
    btn.addEventListener("click", function () {
      var cur = root.getAttribute("data-theme");
      var sysDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
      var next = (cur ? cur === "dark" : sysDark) ? "light" : "dark";
      root.setAttribute("data-theme", next);
      try { localStorage.setItem("carbon-theme", next); } catch (_) {}
      syncLabel();
    });
  }

  // Archive-verified sample cohorts & Top SN116 holders (sn116_archive_replay_report.md)
  var ARCHIVE_PRESETS = [
    {
      id: "genesis",
      buttonLabel: "Genesis Whale (55d)",
      rank: 1,
      coldkey: "5F4DuEUXMfhrjqcqL9wb1f9Je5C65AxodmDK94dyakYm5nwk",
      cohort: "Genesis Wave",
      cohortKey: "genesis",
      statusChip: "◆ GENESIS WAVE · QUALIFIES IN 35D",
      statusVariant: "default",
      streakDays: 55,
      loyaltyWeightNote: "Activates at 1.00× on Day 90 (scales to 1.50× by Day 180)",
      principalNum: 47439.73,
      bufferNote: "Principal intact (beyond a 10 α gas/dust buffer) · Per-lot LIFO",
      ignitionSeat: "Seated (90d Max)",
      ignitionEstNum: 6877.5,
      ignitionNote: "Weighted by spot α × 90 campaign days",
      upcomingMode: "starts_in",
      daysRemaining: 35,
      retentionProgress: "61% to permanent 90-day loyalty. Daily payouts start in 35 days (backfilled from SN116 Genesis).",
      exitPenaltyText: "Exit today: lose 55-day streak + forfeit est. 6,878 α Ignition share to remaining holders."
    },
    {
      id: "bitstarter",
      buttonLabel: "Bitstarter 24 (Genesis)",
      rank: 2,
      coldkey: "5GKnYk6AfRTTsTrEFrLjNdPVVNv2XVhuPFri4qwXny7PvMMc",
      cohort: "Bitstarter 24",
      cohortKey: "bitstarter",
      statusChip: "◆ BITSTARTER 24 · LOYALTY ACTIVE",
      statusVariant: "green",
      streakDays: 90,
      loyaltyWeightNote: "1.00× Loyalty weight active (ramps linearly to 1.50× at Day 180)",
      principalNum: 22222.22,
      bufferNote: "50 α floor-exempt · Genesis-credited Permanent Loyalty",
      ignitionSeat: "Spot-only pool",
      ignitionEstNum: 0,
      ignitionNote: "100% of Ignition reserved for spot α",
      upcomingMode: "active_daily",
      daysRemaining: 0,
      retentionProgress: "◆ Verified Bitstarter 24 pledger. Genesis-credited Permanent Loyalty active; Ignition Pool stays 100% reserved for liquid spot buyers.",
      exitPenaltyText: "Exit today: lose active Day-90 Permanent Loyalty status (+147.4 α/d)."
    },
    {
      id: "ignition",
      buttonLabel: "Ignition Buyer (6d)",
      rank: 33,
      coldkey: "5DUKYXgnVWrK3kZGvAcQobvfN1qBSvhMehcad1HXTzLMmo57",
      cohort: "Ignition Cohort",
      cohortKey: "ignition",
      statusChip: "◆ IGNITION SEAT OPEN · 84D TO ACTIVATE",
      statusVariant: "default",
      streakDays: 6,
      loyaltyWeightNote: "Activates at 1.00× on Day 90",
      principalNum: 1163.64,
      bufferNote: "Keep >= 1,154 α through Day 90 (beyond a 10 α gas/dust buffer)",
      ignitionSeat: "Seated (66d Wt)",
      ignitionEstNum: 123.7,
      ignitionNote: "Weighted by spot α × campaign days held",
      upcomingMode: "starts_in",
      daysRemaining: 84,
      retentionProgress: "7% to permanent 90-day loyalty. Seated inside the 30-day Ignition Pool entry window.",
      exitPenaltyText: "Exit today: lose 6-day streak + forfeit est. 124 α Ignition share to remaining holders."
    },
    {
      id: "floor_exempt",
      buttonLabel: "Floor-Exempt (46.7 α)",
      rank: 124,
      coldkey: "5DSNpEcASGg65iFXPD73r55bpAhVR8vhZLBfY6EYW1UQ12Um",
      cohort: "Bitstarter 24",
      cohortKey: "bitstarter",
      statusChip: "◆ BITSTARTER 24 · FLOOR-EXEMPT",
      statusVariant: "green",
      streakDays: 90,
      loyaltyWeightNote: "1.00× Loyalty weight active (50 α minimum floor-exempt)",
      principalNum: 46.67,
      bufferNote: "Verified Bitstarter 24 pledger · SN116 Genesis origin",
      ignitionSeat: "Spot-only pool",
      ignitionEstNum: 0,
      ignitionNote: "100% of Ignition reserved for spot α",
      upcomingMode: "active_daily",
      daysRemaining: 0,
      retentionProgress: "◆ Verified Bitstarter 24 pledger. Exempt from the 50 α floor for Permanent Loyalty; Ignition Pool stays 100% reserved for spot α.",
      exitPenaltyText: "Exit today: lose active Day-90 Permanent Loyalty status (+0.3 α/d)."
    }
  ];

  // Archive-verified SN116 leaderboard entries (from sn116_archive_replay_report.md §4 & §5)
  var ARCHIVE_LEADERBOARD = [
    { rank: 1, coldkey: "5F4DuEUXMfhrjqcqL9wb1f9Je5C65AxodmDK94dyakYm5nwk", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 47439.73, streakDays: 55, survivorBonusNum: 6877.5, statusLabel: "90d Ignition Weight" },
    { rank: 2, coldkey: "5GKnYk6AfRTTsTrEFrLjNdPVVNv2XVhuPFri4qwXny7PvMMc", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 22222.22, streakDays: 90, survivorBonusNum: 0.0, statusLabel: "◆ Loyalty Active" },
    { rank: 3, coldkey: "5DLTBUTTC85jfhMnYkmKGuZSRwZqbvR4FrkLPdAHNrvuMLAW", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 15231.70, streakDays: 47, survivorBonusNum: 2208.2, statusLabel: "90d Ignition Weight" },
    { rank: 4, coldkey: "5FpTuqcFUzC5W1UQQSyv4FrnbSw6RiMjVLDH259eXJtvypRA", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 13414.49, spotPrincipalNum: 2303.38, streakDays: 90, survivorBonusNum: 333.9, statusLabel: "◆ Loyalty Active" },
    { rank: 5, coldkey: "5EuxqP2Jx9moa2aGCNijvkyNgY6WHU9onYbt6rYVB9X1FPrN", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 11294.34, streakDays: 34, survivorBonusNum: 1637.4, statusLabel: "90d Ignition Weight" },
    { rank: 6, coldkey: "5DSW1VfYrCuQy6VcNdoL8YrgGj95x1KN1EviX7QAaVjtouV2", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 11111.11, streakDays: 90, survivorBonusNum: 0.0, statusLabel: "◆ Loyalty Active" },
    { rank: 7, coldkey: "5Dz2aEfBTjEhTyteepk2LmsSnqHKTaGS6P5ASAGRCXNJh1n5", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 11111.11, streakDays: 90, survivorBonusNum: 0.0, statusLabel: "◆ Loyalty Active" },
    { rank: 8, coldkey: "5GESSbpbMfWCgnosZKabTtxAAJHxkuNsTVLrgixjo6mix5qP", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 11111.11, streakDays: 90, survivorBonusNum: 0.0, statusLabel: "◆ Loyalty Active" },
    { rank: 9, coldkey: "5GriUu8RkCLzuBycsRwWtqqXZE59U3aSMT9HB2Un82XbdGsk", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 11111.11, streakDays: 90, survivorBonusNum: 0.0, statusLabel: "◆ Loyalty Active" },
    { rank: 10, coldkey: "5GjsZAkv15KR96RmcFFjaDrwv89CJPXt4VdZ1gGeuJchqPyN", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 9544.44, streakDays: 90, survivorBonusNum: 0.0, statusLabel: "◆ Loyalty Active" },
    { rank: 11, coldkey: "5DLiCjGz9t6RjRMuPmKYrJShcL9PadXMWotTRHChpzyMh8VG", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 5646.17, streakDays: 48, survivorBonusNum: 818.5, statusLabel: "90d Ignition Weight" },
    { rank: 12, coldkey: "5HBBX7gFKVyJvtpjziDELCw3dywkwpZawgwT8PfHnBTju3pG", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 4444.44, streakDays: 90, survivorBonusNum: 0.0, statusLabel: "◆ Loyalty Active" },
    { rank: 13, coldkey: "5EWjVnp4YdCACMu6W7zdwT9RR1RtYiE9tM3hYQPukuAZXnqx", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 3902.02, streakDays: 56, survivorBonusNum: 565.7, statusLabel: "90d Ignition Weight" },
    { rank: 14, coldkey: "5F7BkPL3EVjKTYMbBkEmPAtTZQSGeyNzFPaf1DtebPFmJsJ7", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 3333.33, streakDays: 90, survivorBonusNum: 0.0, statusLabel: "◆ Loyalty Active" },
    { rank: 15, coldkey: "5DCVcMaxQKKtcBAZLFjA9twRe7MZ1UbBBqvd5Dgfr1UUjVTZ", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 2979.98, streakDays: 1, survivorBonusNum: 292.8, statusLabel: "61d Ignition Weight" },
    { rank: 16, coldkey: "5CPz9y3M5JARXS8GrACmBr1UFSAWvwnXxV8Bo7GxTJwk4ZDY", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 2790.82, streakDays: 56, survivorBonusNum: 404.6, statusLabel: "90d Ignition Weight" },
    { rank: 17, coldkey: "5CyMQhJg62LRLzehAUt45bCkcrpgMJCj6CewnRVhmZ9mKFat", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 2455.82, streakDays: 55, survivorBonusNum: 356.0, statusLabel: "90d Ignition Weight" },
    { rank: 18, coldkey: "5DibGFZgi8ZcfothefXbC3gi45UM9JQF88YeWwPk2kuaGPzA", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 2392.63, streakDays: 56, survivorBonusNum: 346.9, statusLabel: "90d Ignition Weight" },
    { rank: 19, coldkey: "5ENnvKCmYrZKDRkAKy9zEEGmmjYiHEGwmR7ACvddpw4TMQYw", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 2222.22, streakDays: 90, survivorBonusNum: 0.0, statusLabel: "◆ Loyalty Active" },
    { rank: 20, coldkey: "5Fbh2h9hZ3qP23mFCwvTVLBwtHMBVMsSf7vLRyCLn2of8vib", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 2222.22, streakDays: 90, survivorBonusNum: 0.0, statusLabel: "◆ Loyalty Active" },
    { rank: 21, coldkey: "5H1CkRYnWUrvmrziUrD4Dmh69m3phtiV5NNz44qiyk2PuVhw", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 2222.22, streakDays: 90, survivorBonusNum: 0.0, statusLabel: "◆ Loyalty Active" },
    { rank: 22, coldkey: "5G3rEmqXvjBVDcCtvwUtzcAmi3xJsHpDm1gi5x4Nb5HkFoPb", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 2200.00, streakDays: 90, survivorBonusNum: 0.0, statusLabel: "◆ Loyalty Active" },
    { rank: 23, coldkey: "5DgbQTBk69omjtnACKQUKX3fGFSwKqhugsvXdmPfs6Q1FWoW", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 2039.21, streakDays: 1, survivorBonusNum: 200.4, statusLabel: "61d Ignition Weight" },
    { rank: 24, coldkey: "5HikgRL2moAA7vM5t4vEcEzAUQSnVWphGhwYswCwKucVs6Ys", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 1980.06, streakDays: 55, survivorBonusNum: 287.1, statusLabel: "90d Ignition Weight" },
    { rank: 25, coldkey: "5H1mk1epHHMkdEVbGaXUJKPyh9LZpn5jz77a7HmpTCN7rtD7", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 1964.68, streakDays: 3, survivorBonusNum: 199.4, statusLabel: "63d Ignition Weight" },
    { rank: 26, coldkey: "5GsZigLw6wwgBqwsGa8WaHv6duegYNQGyZdyGaKVhfosYYat", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 1804.05, streakDays: 1, survivorBonusNum: 177.3, statusLabel: "61d Ignition Weight" },
    { rank: 27, coldkey: "5CtkUKDZx7bVZPSTmG8Yrh7r9kGBRmw1h1X62Q2sqMJLARLB", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 1776.60, streakDays: 1, survivorBonusNum: 174.6, statusLabel: "61d Ignition Weight" },
    { rank: 28, coldkey: "5CfwtYHkjoottR1rhfWCHVaUHWniNBESjadNGB4DmuGsa5sa", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 1555.56, streakDays: 90, survivorBonusNum: 0.0, statusLabel: "◆ Loyalty Active" },
    { rank: 29, coldkey: "5EGbHiH7CGCYntXnnGm3X7vijEMHexVuUtEdNEjzyj7Fiv27", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 1513.07, streakDays: 36, survivorBonusNum: 219.4, statusLabel: "90d Ignition Weight" },
    { rank: 30, coldkey: "5F7dW2mBcgG5txX4ePp34TJgamipppP7GQxNq4ZEaCeZrjK1", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 1332.05, streakDays: 56, survivorBonusNum: 193.1, statusLabel: "90d Ignition Weight" },
    { rank: 31, coldkey: "5CaxDayqJteANLVh918rqUczKMk4xwdpatSkDsYJR8VKGZYr", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 1320.71, streakDays: 1, survivorBonusNum: 129.8, statusLabel: "61d Ignition Weight" },
    { rank: 32, coldkey: "5CoHfgb2jyp27ZYbsHPS2JhfitbpVGi8yYmDPTxhDrKNsGyF", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 1306.98, streakDays: 1, survivorBonusNum: 128.4, statusLabel: "61d Ignition Weight" },
    { rank: 33, coldkey: "5DUKYXgnVWrK3kZGvAcQobvfN1qBSvhMehcad1HXTzLMmo57", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 1163.64, streakDays: 6, survivorBonusNum: 123.7, statusLabel: "66d Ignition Weight" },
    { rank: 34, coldkey: "5DcywqtpDh1E8fnHHTq89eUTFfpzTvsNxvGf4t6BWvuJDuq6", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 1119.84, streakDays: 33, survivorBonusNum: 162.3, statusLabel: "90d Ignition Weight" },
    { rank: 35, coldkey: "5CqqduioFcAFyRisjwhoiofK2xPxC7KZ6XQ7ME824nZG7Ms2", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 1111.11, streakDays: 90, survivorBonusNum: 0.0, statusLabel: "◆ Loyalty Active" },
    { rank: 36, coldkey: "5EnhtJR1srrQi9wWc6hanMbeTs2ZAnUN2uftKwSyZLNZYzck", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 1111.11, streakDays: 90, survivorBonusNum: 0.0, statusLabel: "◆ Loyalty Active" },
    { rank: 37, coldkey: "5FxnZq1aKvXQPX1Csqyxhdbk3iSsWc6MY5hqG8BKAcWrWLFQ", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 1111.11, streakDays: 90, survivorBonusNum: 0.0, statusLabel: "◆ Loyalty Active" },
    { rank: 38, coldkey: "5HMfn2kPTUCNzumrcJfkw5UPjnbHfii55fNhgVKsZXsXVrn4", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 951.14, streakDays: 56, survivorBonusNum: 137.9, statusLabel: "90d Ignition Weight" },
    { rank: 39, coldkey: "5FebkRvWqsXFpisYwgcbmGfm3YVT6EB5Kb9KB6GcmTfWYw7t", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 923.37, streakDays: 1, survivorBonusNum: 90.7, statusLabel: "61d Ignition Weight" },
    { rank: 40, coldkey: "5Ebyse8FeC7RWT5QtTaSzUYjY1nDqxDRPxX6dmSeuM1v2TGJ", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 882.93, streakDays: 56, survivorBonusNum: 128.0, statusLabel: "90d Ignition Weight" },
    { rank: 41, coldkey: "5E2RRsyMnvD2mjQ98K5fcM9rsDnmMUHaQ2kEcASGcEtGysXL", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 874.24, streakDays: 56, survivorBonusNum: 126.7, statusLabel: "90d Ignition Weight" },
    { rank: 42, coldkey: "5FZUmyxyGnuNq4hc2P2mqdo83FjXTQu3ma9WacS6L5Bthc6e", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 797.96, streakDays: 56, survivorBonusNum: 115.7, statusLabel: "90d Ignition Weight" },
    { rank: 43, coldkey: "5F1TYDkLnP36HHY5btigxyKUPzBraxdrU1aX1bqFfPfcfnzU", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 718.28, streakDays: 56, survivorBonusNum: 104.1, statusLabel: "90d Ignition Weight" },
    { rank: 44, coldkey: "5Dc3n4FNTLBJr8jMECZHwPTnDcwFLAsR1JAKxSGD9WDqJBRL", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 702.14, streakDays: 1, survivorBonusNum: 69.0, statusLabel: "61d Ignition Weight" },
    { rank: 45, coldkey: "5ES84rfzpWFQQ5oWrPUTpKkWHD1CkSNYpXXqQ7DD3UErQM4w", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 694.29, streakDays: 9, survivorBonusNum: 77.2, statusLabel: "69d Ignition Weight" },
    { rank: 46, coldkey: "5EvDWeQyTZivfC6JAPdW9p7xobY9noLgsPw5hr3MyoMNSgZA", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 670.30, streakDays: 56, survivorBonusNum: 97.2, statusLabel: "90d Ignition Weight" },
    { rank: 47, coldkey: "5DXAKg1a2tKoEFoPzn36urrVeMHV1cTZ5VNJqHzJRZuEM4Hm", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 666.67, streakDays: 90, survivorBonusNum: 0.0, statusLabel: "◆ Loyalty Active" },
    { rank: 48, coldkey: "5GCUdYEGDFVZvnBJ6zBwh5xYuyeMjo1KHFpPn7HJbDsYTYbx", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 643.88, streakDays: 36, survivorBonusNum: 93.3, statusLabel: "90d Ignition Weight" },
    { rank: 49, coldkey: "5E7uMfBMuyyjD1frNGHf5DHMvF6t6NuSotcZVvhSVqGp58Qm", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 572.37, streakDays: 56, survivorBonusNum: 83.0, statusLabel: "90d Ignition Weight" },
    { rank: 50, coldkey: "5FtB9kCWR1hE22AmKRDAQFuQEJRhk1oG8fPoxonv4gREAS4Q", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 563.69, streakDays: 56, survivorBonusNum: 81.7, statusLabel: "90d Ignition Weight" },
    { rank: 51, coldkey: "5ChyVTvjKKXv2bUtWGDsimD3fweJ8B2fwyLXj3CwStq7nwKy", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 531.45, streakDays: 56, survivorBonusNum: 77.0, statusLabel: "90d Ignition Weight" },
    { rank: 52, coldkey: "5HHTPRNmUuLNrPHwy6Dy3LjhoaMHzosRutrSwkTQ63hFPdcS", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 529.66, streakDays: 56, survivorBonusNum: 76.8, statusLabel: "90d Ignition Weight" },
    { rank: 53, coldkey: "5EXFjXe5oB5P4iekUpn85SyNLqG7KMZfpK99AWVNnoNTvoH8", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 517.17, streakDays: 30, survivorBonusNum: 75.0, statusLabel: "90d Ignition Weight" },
    { rank: 54, coldkey: "5FnjDPuzF4mGL64ipFUAVqB4BG8EcLpedLicxxLNAr8gxajP", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 506.42, streakDays: 31, survivorBonusNum: 73.4, statusLabel: "90d Ignition Weight" },
    { rank: 55, coldkey: "5EkMm4mp1SvHEHpRXW7PG93KEAJ1cdMudQBFH7ftWeN5ek3D", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 489.77, streakDays: 32, survivorBonusNum: 71.0, statusLabel: "90d Ignition Weight" },
    { rank: 56, coldkey: "5F6ZEna6yTLDMni69pj9m9BaLtGmEgD78DgBn8cZzPfsRPHu", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 444.44, streakDays: 90, survivorBonusNum: 0.0, statusLabel: "◆ Loyalty Active" },
    { rank: 57, coldkey: "5Fe2xVMnDaN2td328wRuSVgHkHUpSR3s3T5R9psoMVEYfKZT", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 433.33, streakDays: 90, survivorBonusNum: 0.0, statusLabel: "◆ Loyalty Active" },
    { rank: 58, coldkey: "5CsvXUcNRPkorAFipx2qccbpw6H4dgiJnZZi6jRKqetQeBXA", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 428.62, streakDays: 56, survivorBonusNum: 62.1, statusLabel: "90d Ignition Weight" },
    { rank: 59, coldkey: "5EWvVeoscCk6atHj5ZncAqx7u7QtfvHvCifgKyysPsYbMfmh", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 426.57, streakDays: 6, survivorBonusNum: 45.4, statusLabel: "66d Ignition Weight" },
    { rank: 60, coldkey: "5FBkx8cUM7vHFP8bNCdour8PbY6YQ931u4feYmQS3vcVB9ce", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 400.59, streakDays: 1, survivorBonusNum: 39.4, statusLabel: "61d Ignition Weight" },
    { rank: 61, coldkey: "5CerKrvptmdGG1ACaso4KJPSEJ32x4PJKKVg4qPP63z1sZ2x", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 350.76, streakDays: 31, survivorBonusNum: 50.9, statusLabel: "90d Ignition Weight" },
    { rank: 62, coldkey: "5Gpdt4rBVUPrfyqFUKvXKeHV5ooVNDPT3ZmmF7GvQZDFpZxb", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 342.22, streakDays: 90, survivorBonusNum: 0.0, statusLabel: "◆ Loyalty Active" },
    { rank: 63, coldkey: "5CFjSegGqcf5zWvKrzVc82StX6Ap59MZ93D5N2cdXNzPviKj", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 339.28, streakDays: 9, survivorBonusNum: 37.7, statusLabel: "69d Ignition Weight" },
    { rank: 64, coldkey: "5ECffLch6P6VzHf9BN7NJk7iugyt5CYC3Ztp26sGhntpBJcw", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 332.86, streakDays: 32, survivorBonusNum: 48.3, statusLabel: "90d Ignition Weight" },
    { rank: 65, coldkey: "5FLXBSxqPcDiTjiUciMXxZaHPWSbwBuaX1ZFgktfnM7max4y", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 323.77, streakDays: 56, survivorBonusNum: 46.9, statusLabel: "90d Ignition Weight" },
    { rank: 66, coldkey: "5ErfbSM7qLUkrpV85cqUEjW9T56DSA1E9C4j1sDh8zRyws4E", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 316.99, streakDays: 48, survivorBonusNum: 46.0, statusLabel: "90d Ignition Weight" },
    { rank: 67, coldkey: "5GuJG6oa9boxFXZCtyNxjt7SH7fVCVWMNbJY3mgc7JDDZ4jV", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 309.69, streakDays: 31, survivorBonusNum: 44.9, statusLabel: "90d Ignition Weight" },
    { rank: 68, coldkey: "5EjrXZdXzVv72hFo832d4bXvrtjjP3ycLmxYp2gFnLgVHFPu", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 309.37, streakDays: 56, survivorBonusNum: 44.9, statusLabel: "90d Ignition Weight" },
    { rank: 69, coldkey: "5EnBPQMfQZuJScfc6xQhNb3gHqH8mdYS4nDeynDcouk61jS9", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 291.91, streakDays: 55, survivorBonusNum: 42.3, statusLabel: "90d Ignition Weight" },
    { rank: 70, coldkey: "5FKxovBxzQDTb5qK6JRDiRe3iyHSAtVGBBXqZT1hy577JP77", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 255.56, streakDays: 90, survivorBonusNum: 0.0, statusLabel: "◆ Loyalty Active" },
    { rank: 71, coldkey: "5FCdEwXnkKVSJ7tYcbBxtYLcFvRWL3YydLLQkCBfHMGcE6zE", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 254.23, streakDays: 6, survivorBonusNum: 27.0, statusLabel: "66d Ignition Weight" },
    { rank: 72, coldkey: "5CLMmJrdw5dHMdn7Pj9ZSiPGCdhfiCgD6hS7xwu1a8g8a6zF", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 249.36, streakDays: 56, survivorBonusNum: 36.2, statusLabel: "90d Ignition Weight" },
    { rank: 73, coldkey: "5CyGSPZNqQMsWCEjqjTHLtyhtuMEAERzGpgERq69sh8M5SHd", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 248.47, streakDays: 9, survivorBonusNum: 27.6, statusLabel: "69d Ignition Weight" },
    { rank: 74, coldkey: "5Ci1DAqDKzxeWSyd6zMkPYE7wMo7D9z4PcGdz1B8GVydpxAV", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 230.81, streakDays: 32, survivorBonusNum: 33.5, statusLabel: "90d Ignition Weight" },
    { rank: 75, coldkey: "5HK45QZLwjAjYwBCpwfTapNE4fRKMVxwdZwR4roZ98GgRPTk", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 204.02, streakDays: 28, survivorBonusNum: 28.9, statusLabel: "88d Ignition Weight" },
    { rank: 76, coldkey: "5GHg6ASHBdRrif356tZSs2gDLn73RwLXM8hRT7KquhoAjwWR", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 203.41, streakDays: 32, survivorBonusNum: 29.5, statusLabel: "90d Ignition Weight" },
    { rank: 77, coldkey: "5GNAZz4s7C8vGEsfe2usEbKahRZ27A2QBKC7yQW6WiSRMwMm", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 202.03, streakDays: 28, survivorBonusNum: 28.6, statusLabel: "88d Ignition Weight" },
    { rank: 78, coldkey: "5HJzdbvQXaSnMXRj5qwhSUEf4EZzHxf4KKQzuDSdFZ5Cn7Hj", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 197.16, streakDays: 1, survivorBonusNum: 19.4, statusLabel: "61d Ignition Weight" },
    { rank: 79, coldkey: "5FscRcR9yaV812n1WkWN1jpm4phSDge5yZCRMWjB1dELqdzp", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 197.13, streakDays: 26, survivorBonusNum: 27.3, statusLabel: "86d Ignition Weight" },
    { rank: 80, coldkey: "5D7zjcbRroRPRK3NPADHAeMG2xD5q4MdHnvbHGAEz3SGbYk8", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 197.09, streakDays: 56, survivorBonusNum: 28.6, statusLabel: "90d Ignition Weight" },
    { rank: 81, coldkey: "5HQftMAnSdo4F6hXpRRVRkm765ZumvKWGr4GiRLcTXit4bDN", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 195.44, streakDays: 28, survivorBonusNum: 27.7, statusLabel: "88d Ignition Weight" },
    { rank: 82, coldkey: "5EwCxRzZxpE7j43gV1Q5rSPodMgghPmbjCZgrNvST65Tf6VB", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 192.77, streakDays: 32, survivorBonusNum: 27.9, statusLabel: "90d Ignition Weight" },
    { rank: 83, coldkey: "5HYYMyRXHB2KvLDUoWKTtzqYGbTYbdd4D3QTYdqoGscmmndg", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 192.15, streakDays: 26, survivorBonusNum: 26.6, statusLabel: "86d Ignition Weight" },
    { rank: 84, coldkey: "5Hi6JBwEFPACXiSYRpBxYDebwJejQcJFpASHgTBtkcThNw77", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 186.49, streakDays: 56, survivorBonusNum: 27.0, statusLabel: "90d Ignition Weight" },
    { rank: 85, coldkey: "5CUinZxGv38Pa6VeHMx8o3YAYxchZZTAeKJgvUF2EeHzyqyK", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 186.24, streakDays: 28, survivorBonusNum: 26.4, statusLabel: "88d Ignition Weight" },
    { rank: 86, coldkey: "5GCayQvgBF1hpKhMwpsw42DhJKWSj9uYe1i8gK5gjCkXEo7a", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 180.47, streakDays: 26, survivorBonusNum: 25.0, statusLabel: "86d Ignition Weight" },
    { rank: 87, coldkey: "5D38DkS68c9WtpeG1ALGx2RPATgLjyXXqtmDtDwvUuUgGxFB", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 175.31, streakDays: 56, survivorBonusNum: 25.4, statusLabel: "90d Ignition Weight" },
    { rank: 88, coldkey: "5GzfkTD7b4sHtiAeCncXRmqbq2z51iXARwqiw1333kQwMTpC", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 169.08, streakDays: 26, survivorBonusNum: 23.4, statusLabel: "86d Ignition Weight" },
    { rank: 89, coldkey: "5E4KpbET6hjLqeG1FFuNgZ5pnneqcjb2uTxeqELEau8LQ3cZ", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 163.83, streakDays: 55, survivorBonusNum: 23.8, statusLabel: "90d Ignition Weight" },
    { rank: 90, coldkey: "5FqXnh2GmpJuZJzPfunWcduhLY3sZ2FFdv42FSYZCPf98A3i", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 158.64, streakDays: 56, survivorBonusNum: 23.0, statusLabel: "90d Ignition Weight" },
    { rank: 91, coldkey: "5H6DgTgZ97ARRJ8NqeWEu3nZg8u52q4uA5sQzZMKjj1wTv6R", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 149.91, streakDays: 27, survivorBonusNum: 21.0, statusLabel: "87d Ignition Weight" },
    { rank: 92, coldkey: "5DXmLVHwX1ABXBgkaBm7MkawpNUwKtaJHCSKb1AZVhREW1TE", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 145.13, streakDays: 40, survivorBonusNum: 21.0, statusLabel: "90d Ignition Weight" },
    { rank: 93, coldkey: "5FqVJ7yHt5op9o5sWdLFPe681JBeaTVWuWGYja57Z5Us75XT", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 142.95, streakDays: 55, survivorBonusNum: 20.7, statusLabel: "90d Ignition Weight" },
    { rank: 94, coldkey: "5F53Q8nbZ9gi1GziFFT9buuHvBLDZkk8FHJ2nirZCHC7TdND", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 131.37, streakDays: 55, survivorBonusNum: 19.0, statusLabel: "90d Ignition Weight" },
    { rank: 95, coldkey: "5HpygQm29nkN1rjgxJnRBcEzZokVkocRHLWo6YmuhBkaToTH", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 121.97, streakDays: 56, survivorBonusNum: 17.7, statusLabel: "90d Ignition Weight" },
    { rank: 96, coldkey: "5FHKxZgHPBRk5VQ4w1ht57vPfgqKaTnz2x8KMJt3ihf2ZnCr", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 114.74, streakDays: 2, survivorBonusNum: 11.5, statusLabel: "62d Ignition Weight" },
    { rank: 97, coldkey: "5F5fHAR7LbxVouBgMGxPwPUR9Ev44xGWGH88THsViWAoneGf", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 104.03, streakDays: 42, survivorBonusNum: 15.1, statusLabel: "90d Ignition Weight" },
    { rank: 98, coldkey: "5EtSfpoKHT6gzaw56gyKSZuWCAcNuFTrgUhsh1bAqtC9NKmU", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 101.07, streakDays: 34, survivorBonusNum: 14.7, statusLabel: "90d Ignition Weight" },
    { rank: 99, coldkey: "5GsVpfcS3RCLGm4ZrNccamTPUXwS6vkMN8rEYRkDdNRtvEAx", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 101.01, streakDays: 55, survivorBonusNum: 14.6, statusLabel: "90d Ignition Weight" },
    { rank: 100, coldkey: "5GYoXD3B34T35k1c2GukxVxrJuzRXMBXBUowPwtXhoZgJar2", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 99.63, streakDays: 56, survivorBonusNum: 14.4, statusLabel: "90d Ignition Weight" },
    { rank: 101, coldkey: "5HnAvcNdmR4xVX8kbujtZN2xTxKs7GBbHyY2zy2CaULKKcm8", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 93.98, streakDays: 56, survivorBonusNum: 13.6, statusLabel: "90d Ignition Weight" },
    { rank: 102, coldkey: "5GGg5L8C31dbe77LDbevdzuo4wdLkgDcSMenGnSSxuBdvR2L", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 93.02, streakDays: 56, survivorBonusNum: 13.5, statusLabel: "90d Ignition Weight" },
    { rank: 103, coldkey: "5GNBNSSAi3p8gHpxq5XnfYzkJ2pcFJB58vC37orqGDvGuf1L", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 92.26, streakDays: 56, survivorBonusNum: 13.4, statusLabel: "90d Ignition Weight" },
    { rank: 104, coldkey: "5ExovRHW3TDj9D8ZGKKdBepvkAHjvzde1McaMUEHoZopLuGG", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 91.90, streakDays: 2, survivorBonusNum: 9.2, statusLabel: "62d Ignition Weight" },
    { rank: 105, coldkey: "5DD2zvE8K2kxTaCRLhkavUqRJWphDgZb7pLb2qLY4S8m5Egb", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 79.06, streakDays: 52, survivorBonusNum: 11.5, statusLabel: "90d Ignition Weight" },
    { rank: 106, coldkey: "5HgroCjbMiBqkv4tBzzwY3cF5FDCRxaqfUKt7ZJC8PUuz1XL", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 77.47, streakDays: 56, survivorBonusNum: 11.2, statusLabel: "90d Ignition Weight" },
    { rank: 107, coldkey: "5CPTZML41vFaccRXX7uNESCZQHxfVHhJjekhJmcv7EWcUfYL", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 76.77, streakDays: 56, survivorBonusNum: 11.1, statusLabel: "90d Ignition Weight" },
    { rank: 108, coldkey: "5CfNaRuBg8KjNSko25HumsbtpPqVLPEuazMvZCGNY6PDaYcT", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 72.07, streakDays: 19, survivorBonusNum: 9.2, statusLabel: "79d Ignition Weight" },
    { rank: 109, coldkey: "5DXubdxCtTpRCRfpP521C6TWdG3kPMrzDDtVFBjn8TpJitCf", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 70.18, streakDays: 55, survivorBonusNum: 10.2, statusLabel: "90d Ignition Weight" },
    { rank: 110, coldkey: "5FQ3Au1LwBdJ6ESeJPzjeBJEceaiB1QUBtp3sj27iGgduAS2", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 68.66, streakDays: 31, survivorBonusNum: 10.0, statusLabel: "90d Ignition Weight" },
    { rank: 111, coldkey: "5Ci5Ndb5Dt1tm8KC6u5N4HtbPWUzEMQKMNAwoVUrGyveonAs", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 68.21, streakDays: 53, survivorBonusNum: 9.9, statusLabel: "90d Ignition Weight" },
    { rank: 112, coldkey: "5E7fWV6hftyJ8LTos4LYyEySDp4TAq7Vthx539Qv7wLQXnoP", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 67.57, streakDays: 56, survivorBonusNum: 9.8, statusLabel: "90d Ignition Weight" },
    { rank: 113, coldkey: "5FhfWzv7wHzGa7Yxw4Ucr6m3cB27sjPkAMTMkpgRWZQTUfpo", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 66.67, streakDays: 90, survivorBonusNum: 0.0, statusLabel: "◆ Loyalty Active" },
    { rank: 114, coldkey: "5FW4i7dDH6YqkaQhbPtNsKVMYDqUz5oy5AmGXv9s7LaHyZUP", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 64.60, streakDays: 1, survivorBonusNum: 6.3, statusLabel: "61d Ignition Weight" },
    { rank: 115, coldkey: "5GzykYK5k9a2zDi3nRpUsPArLDF4nBo6p19Zf6hXNp8GxC9e", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 64.53, streakDays: 1, survivorBonusNum: 6.3, statusLabel: "61d Ignition Weight" },
    { rank: 116, coldkey: "5GjyBnT16KMhjaFmWKvSx5wD7kj5xcvxZnTXo5XRPbx4eszW", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 63.57, streakDays: 56, survivorBonusNum: 9.2, statusLabel: "90d Ignition Weight" },
    { rank: 117, coldkey: "5Eph7xyRhpjV341mqz5sNRYDCGnwQ9oV7nM8GGQN2JrdupcE", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 63.12, streakDays: 5, survivorBonusNum: 6.6, statusLabel: "65d Ignition Weight" },
    { rank: 118, coldkey: "5HBnRacq2C8kUYKco9RFvq2WGejCjHyTmWwQcDV775Dw4FUa", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 59.78, streakDays: 6, survivorBonusNum: 6.4, statusLabel: "66d Ignition Weight" },
    { rank: 119, coldkey: "5FuxPStthqkkjTH9ttDFrVEdB96oWRGsHJvFcxgE7CE21rH9", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 58.67, streakDays: 56, survivorBonusNum: 8.5, statusLabel: "90d Ignition Weight" },
    { rank: 120, coldkey: "5FsdbCQVmwukiAhqHr9BqHjkwfjo68YyYfCXQLiE2tLDu6bL", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 52.09, streakDays: 55, survivorBonusNum: 7.6, statusLabel: "90d Ignition Weight" },
    { rank: 121, coldkey: "5G4T3iUUzWCTUPpEbNFhUgzaZz6oPxvk9hTeUm4SKKjSSM4Q", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 51.55, streakDays: 29, survivorBonusNum: 7.4, statusLabel: "89d Ignition Weight" },
    { rank: 122, coldkey: "5FjnzcYL2q3qEPoPLhwHpFcvMX6Ed3phDmzoUE24uvog5wRa", cohort: "Genesis Wave", cohortKey: "genesis", principalNum: 51.44, streakDays: 56, survivorBonusNum: 7.5, statusLabel: "90d Ignition Weight" },
    { rank: 123, coldkey: "5ECSbcB6zqei9mUHPnj2JdaWzZYTZo3PFkDSD4o4dQ6zdgVE", cohort: "Ignition Cohort", cohortKey: "ignition", principalNum: 51.20, streakDays: 10, survivorBonusNum: 5.8, statusLabel: "70d Ignition Weight" },
    { rank: 124, coldkey: "5DSNpEcASGg65iFXPD73r55bpAhVR8vhZLBfY6EYW1UQ12Um", cohort: "Bitstarter 24", cohortKey: "bitstarter", principalNum: 46.67, streakDays: 90, survivorBonusNum: 0.0, statusLabel: "◆ Floor-Exempt" }
  ];

  function buildInitialState(liveDoc) {
    if (!liveDoc) {
      return {
        isPreview: true,
        rawDoc: null,
        snapshotBlock: 9624735,
        closeUtcMs: Date.parse(HOLDERNOMICS_CONFIG.ignitionEntryCloseUtcIso),
        vaultPoolNum: HOLDERNOMICS_CONFIG.previewVaultPoolAlpha,
        redistributedNum: HOLDERNOMICS_CONFIG.previewRedistributedAlpha,
        qualifyingWallets: HOLDERNOMICS_CONFIG.qualifyingWallets,
        eligiblePrincipalNum: HOLDERNOMICS_CONFIG.eligiblePrincipalAlpha,
        maturedPrincipalNum: HOLDERNOMICS_CONFIG.maturedPrincipalAlpha,
        ignitionSpotPrincipalNum: HOLDERNOMICS_CONFIG.ignitionSpotPrincipalAlpha,
        survivorEventsLive: HOLDERNOMICS_CONFIG.survivorEventsLive,
        recentDropoutCount: HOLDERNOMICS_CONFIG.recentDropoutCount,
        recentDropoutAlpha: HOLDERNOMICS_CONFIG.recentDropoutAlpha,
        presets: ARCHIVE_PRESETS,
        leaderboard: ARCHIVE_LEADERBOARD.slice()
      };
    }

    var cohortTag = function (c) {
      var s = String(c || "").toLowerCase();
      if (s.indexOf("bitstarter") >= 0) return "bitstarter";
      if (s.indexOf("genesis") >= 0) return "genesis";
      return "ignition";
    };

    var board = (liveDoc.leaderboard || []).map(function (r, idx) {
      var days = Number(r.oldestAgeDays) || 0;
      var earned = Number(r.cumulativeEarnedAlpha) || 0;
      return {
        rank: r.rank || (idx + 1),
        coldkey: r.coldkey || r.displayColdkey,
        cohort: r.cohort === "Bitstarter" ? "Bitstarter 24" : r.cohort,
        cohortKey: cohortTag(r.cohort),
        principalNum: Number(r.principalAlpha) || 0,
        streakDays: days,
        survivorBonusNum: earned,
        statusLabel: days >= 90 ? "◆ Loyalty Active" : ("Qualifies in " + Math.max(0, 90 - days) + "d")
      };
    });

    var closeMs = Date.parse(HOLDERNOMICS_CONFIG.ignitionEntryCloseUtcIso);
    if (liveDoc.snapshotBlock && liveDoc.ignitionPool && liveDoc.ignitionPool.entryCutoffBlock) {
      var remBlocks = Number(liveDoc.ignitionPool.entryCutoffBlock) - Number(liveDoc.snapshotBlock);
      closeMs = Date.now() + remBlocks * 12000;
    }

    return {
      isPreview: false,
      rawDoc: liveDoc,
      snapshotBlock: liveDoc.snapshotBlock || HOLDERNOMICS_CONFIG.genesisBlock,
      closeUtcMs: closeMs,
      vaultPoolNum: Number(liveDoc.vault && liveDoc.vault.freeReservoirAlpha) || 0,
      redistributedNum: Number(liveDoc.ignitionPool && liveDoc.ignitionPool.redistributedAlpha) || 0,
      qualifyingWallets: Number(liveDoc.summary && liveDoc.summary.eligibleHolders) || board.length,
      eligiblePrincipalNum: Number(liveDoc.summary && liveDoc.summary.totalEligiblePrincipalAlpha) || HOLDERNOMICS_CONFIG.eligiblePrincipalAlpha,
      maturedPrincipalNum: Number(liveDoc.summary && liveDoc.summary.totalMaturedPrincipalAlpha) || HOLDERNOMICS_CONFIG.maturedPrincipalAlpha,
      ignitionSpotPrincipalNum: Number(liveDoc.ignitionPool && liveDoc.ignitionPool.eligibleSpotPrincipalAlpha) || HOLDERNOMICS_CONFIG.ignitionSpotPrincipalAlpha,
      survivorEventsLive: Boolean(liveDoc.ignitionPool && Number(liveDoc.ignitionPool.dropoutCount) > 0),
      recentDropoutCount: Number(liveDoc.ignitionPool && liveDoc.ignitionPool.dropoutCount) || 0,
      recentDropoutAlpha: Number(liveDoc.ignitionPool && liveDoc.ignitionPool.redistributedAlpha) || 0,
      presets: ARCHIVE_PRESETS,
      leaderboard: board.length ? board : ARCHIVE_LEADERBOARD.slice()
    };
  }

  // =========================================================================
  // 1200x675 SHARE CARD GENERATOR (PURE HTML5 CANVAS, ZERO EXTERNAL REQUESTS)
  // =========================================================================
  function openShareModal(walletRec) {
    var showFullKey = false;
    var darkCard = true;
    var canvas = h("canvas", { width: 1200, height: 675, class: "share-canvas" });

    function drawShareCanvas() {
      var ctx = canvas.getContext("2d");
      if (!ctx) return;

      var bg = darkCard ? "#121212" : "#f5f5f0";
      var cardBg = darkCard ? "#1a1a1d" : "#ffffff";
      var fg = darkCard ? "#f5f5f0" : "#121212";
      var muted = darkCard ? "#d8d9d4" : "#454547";
      var border = darkCard ? "#2f3035" : "#d8d9d4";
      var red = "#f04f34";
      var green = darkCard ? "#34d399" : "#187a55";

      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, 1200, 675);

      // Outer Swiss architectural frame + top Vermilion bar
      ctx.fillStyle = cardBg;
      ctx.fillRect(44, 40, 1112, 595);
      ctx.strokeStyle = border;
      ctx.lineWidth = 2;
      ctx.strokeRect(44, 40, 1112, 595);
      ctx.fillStyle = red;
      ctx.fillRect(44, 40, 1112, 8);

      // Carbon Diamond mark + Wordmark
      ctx.fillStyle = red;
      ctx.beginPath();
      ctx.moveTo(96, 86);
      ctx.lineTo(112, 102);
      ctx.lineTo(96, 118);
      ctx.lineTo(80, 102);
      ctx.closePath();
      ctx.fill();

      ctx.fillStyle = fg;
      ctx.font = "600 30px Montreal, Arial, sans-serif";
      ctx.fillText("CARBON", 126, 112);

      ctx.fillStyle = muted;
      ctx.font = "16px ui-monospace, SFMono-Regular, Menlo, monospace";
      ctx.fillText("SUBNET 116 · HOLDERNOMICS POSITION", 278, 109);

      // Cohort badge top-right
      var cohortText = String(walletRec.cohort || "QUALIFYING HOLDER").toUpperCase();
      ctx.font = "600 15px ui-monospace, SFMono-Regular, Menlo, monospace";
      var cw = ctx.measureText(cohortText).width + 32;
      ctx.strokeStyle = fg;
      ctx.strokeRect(1112 - cw, 82, cw, 38);
      ctx.fillStyle = fg;
      ctx.fillText(cohortText, 1112 - cw + 16, 106);

      // Divider
      ctx.fillStyle = border;
      ctx.fillRect(80, 146, 1040, 1);

      // Coldkey row
      ctx.fillStyle = muted;
      ctx.font = "14px ui-monospace, SFMono-Regular, Menlo, monospace";
      ctx.fillText("COLDKEY", 80, 184);

      ctx.fillStyle = fg;
      var dispKey = showFullKey ? walletRec.coldkey : maskColdkey(walletRec.coldkey);
      ctx.font = (showFullKey ? "19px" : "26px") + " ui-monospace, SFMono-Regular, Menlo, monospace";
      ctx.fillText(dispKey, 80, 218);

      // 3 Hero Telemetry Columns: Rank | 90-Day Streak | Principal
      ctx.fillStyle = border;
      ctx.fillRect(80, 250, 1040, 1);

      // Col 1: Rank
      ctx.fillStyle = muted;
      ctx.font = "14px ui-monospace, SFMono-Regular, Menlo, monospace";
      ctx.fillText("LEADERBOARD RANK", 80, 290);
      ctx.fillStyle = red;
      ctx.font = "600 68px Montreal, Arial, sans-serif";
      ctx.fillText("#" + (walletRec.rank || "-"), 80, 362);

      // Col 2: Streak
      ctx.fillStyle = muted;
      ctx.font = "14px ui-monospace, SFMono-Regular, Menlo, monospace";
      ctx.fillText("HOLD STREAK", 420, 290);
      ctx.fillStyle = fg;
      ctx.font = "600 68px Montreal, Arial, sans-serif";
      ctx.fillText(Math.min(180, walletRec.streakDays) + " / 90d", 420, 362);

      // Col 3: Principal with crisp monospace alpha
      ctx.fillStyle = muted;
      ctx.font = "14px ui-monospace, SFMono-Regular, Menlo, monospace";
      ctx.fillText("ELIGIBLE PRINCIPAL", 790, 290);
      ctx.fillStyle = fg;
      var pStr = fmtDec(walletRec.principalNum, 2);
      ctx.font = "600 54px Montreal, Arial, sans-serif";
      ctx.fillText(pStr, 790, 358);
      var pw = ctx.measureText(pStr).width;
      ctx.font = "44px ui-monospace, SFMono-Regular, Menlo, monospace";
      ctx.fillText(" α", 790 + pw, 358);

      // Milestone diamond track (Day 1 -> Day 30 -> Day 90 -> Day 180)
      var trackY = 445;
      var trackX = 80;
      var trackW = 1040;
      ctx.fillStyle = border;
      ctx.fillRect(trackX, trackY, trackW, 6);

      var sDays = walletRec.streakDays || 0;
      var pct = sDays <= 30 ? (sDays / 30) * 0.30 : sDays <= 90 ? 0.30 + ((sDays - 30) / 60) * 0.38 : 0.68 + (Math.min(90, sDays - 90) / 90) * 0.32;
      ctx.fillStyle = sDays >= 90 ? green : red;
      ctx.fillRect(trackX, trackY, Math.round(trackW * Math.min(1, pct)), 6);

      var nodes = [
        { d: 1, x: trackX + 8, label: "DAY 1 START" },
        { d: 30, x: trackX + Math.round(trackW * 0.30), label: "DAY 30 SEAT LOCKED" },
        { d: 90, x: trackX + Math.round(trackW * 0.68), label: "DAY 90 LOYALTY ACTIVE" },
        { d: 180, x: trackX + trackW - 8, label: "DAY 180 MAX 1.5x" }
      ];
      nodes.forEach(function (nd) {
        ctx.beginPath();
        ctx.moveTo(nd.x, trackY - 8);
        ctx.lineTo(nd.x + 10, trackY + 3);
        ctx.lineTo(nd.x, trackY + 14);
        ctx.lineTo(nd.x - 10, trackY + 3);
        ctx.closePath();
        ctx.fillStyle = sDays >= nd.d ? (nd.d >= 90 ? green : fg) : cardBg;
        ctx.fill();
        ctx.strokeStyle = sDays >= nd.d ? fg : muted;
        ctx.lineWidth = 2;
        ctx.stroke();
      });

      ctx.fillStyle = muted;
      ctx.font = "13px ui-monospace, SFMono-Regular, Menlo, monospace";
      ctx.fillText("DAY 1 START", 80, 486);
      ctx.fillText("DAY 30 SEAT LOCKED", 325, 486);
      ctx.fillText("DAY 90 LOYALTY ACTIVE", 700, 486);
      ctx.fillText("DAY 180 MAX 1.5x", 990, 486);

      // Footer bar
      ctx.fillStyle = border;
      ctx.fillRect(80, 540, 1040, 1);
      ctx.fillStyle = muted;
      ctx.font = "15px ui-monospace, SFMono-Regular, Menlo, monospace";
      ctx.fillText("ZERO LOCKUPS · 100% SELF-CUSTODY · 0% BURN", 80, 585);
      ctx.fillStyle = fg;
      ctx.fillText("dashboard.carbonphysics.ai/#/waterfall", 765, 585);
    }

    var maskToggleBtn = h("button", {
      type: "button",
      class: "btn btn-sm",
      onclick: function () {
        showFullKey = !showFullKey;
        maskToggleBtn.textContent = showFullKey ? "Mask address" : "Show full address";
        drawShareCanvas();
      }
    }, "Show full address");

    var themeToggleBtn = h("button", {
      type: "button",
      class: "btn btn-sm",
      onclick: function () {
        darkCard = !darkCard;
        themeToggleBtn.textContent = darkCard ? "Mineral light card" : "Carbon dark card";
        drawShareCanvas();
      }
    }, "Mineral light card");

    var downloadBtn = h("button", {
      type: "button",
      class: "btn btn-active",
      onclick: function () {
        canvas.toBlob(function (blob) {
          if (!blob) return;
          var url = URL.createObjectURL(blob);
          var a = h("a", { href: url, download: "carbon-sn116-position.png" });
          document.body.appendChild(a);
          a.click();
          document.body.removeChild(a);
          setTimeout(function () { URL.revokeObjectURL(url); }, 2000);
        }, "image/png");
      }
    }, "Download 1200x675 PNG");

    var backdrop = h("div", {
      class: "modal-backdrop",
      role: "dialog",
      "aria-modal": "true",
      "aria-label": "Share Subnet 116 position card",
      onclick: function (e) {
        if (e.target === backdrop && backdrop.parentNode) backdrop.parentNode.removeChild(backdrop);
      }
    },
      h("div", { class: "modal-card" },
        h("div", { class: "card-head" },
          h("span", { class: "eyebrow" }, "SHARE MY SUBNET 116 POSITION"),
          h("button", {
            type: "button",
            class: "btn btn-sm",
            onclick: function () {
              if (backdrop.parentNode) backdrop.parentNode.removeChild(backdrop);
            }
          }, "Close ✕")
        ),
        canvas,
        h("div", { class: "modal-actions" },
          h("div", { class: "chips" }, maskToggleBtn, themeToggleBtn),
          downloadBtn
        )
      )
    );

    drawShareCanvas();
    document.body.appendChild(backdrop);
  }

  // =========================================================================
  // PROGRESSIVE DISCLOSURE: FULL RULES & MATH MODAL
  // =========================================================================
  function openRulesModal(focusTopic, state) {
    var existing = document.getElementById("rulesModalBackdrop");
    if (existing && existing.parentNode) {
      existing.parentNode.removeChild(existing);
    }

    var returnFocusEl = document.activeElement;
    var r = computeLoyaltyDailyRates(1000, state && state.vaultPoolNum, state && state.maturedPrincipalNum);
    var multStr = r.multVsBase.toFixed(1) + "×";

    function closeModal() {
      document.removeEventListener("keydown", onKeyDown);
      if (backdrop.parentNode) {
        backdrop.parentNode.removeChild(backdrop);
      }
      if (returnFocusEl && typeof returnFocusEl.focus === "function") {
        returnFocusEl.focus();
      }
    }

    function onKeyDown(e) {
      if (e.key === "Escape") {
        e.preventDefault();
        closeModal();
      }
    }

    var closeBtn = h("button", {
      type: "button",
      class: "btn btn-sm",
      "aria-label": "Close Full rules and math modal",
      onclick: closeModal
    }, "Close ✕");

    var backdrop = h("div", {
      id: "rulesModalBackdrop",
      class: "modal-backdrop",
      role: "dialog",
      "aria-modal": "true",
      "aria-labelledby": "rulesModalTitle",
      onclick: function (e) {
        if (e.target === backdrop) closeModal();
      }
    },
      h("div", { class: "modal-card rules-modal-card" },
        h("div", { class: "card-head" },
          h("div", { class: "rules-modal-head" },
            h("span", { class: "eyebrow" }, "SUBNET 116 · VERIFIED CONTRACT & INDEXER RULES"),
            h("h2", { id: "rulesModalTitle" }, "Full rules & math")
          ),
          closeBtn
        ),
        h("div", { class: "rules-grid" },
          h("section", { class: "rules-group" },
            h("span", { class: "rules-group-kicker" }, "01 · ELIGIBILITY"),
            h("h3", null, "Eligibility & Exclusions"),
            h("p", null,
              h("b", null, "50 ", alphaSym()),
              " minimum balance; team, escrow, treasury, exchanges, validator operators, and smart contracts excluded. Bitstarter 24 tranches are Genesis-credited and floor-exempt. Mined Crown ",
              alphaSym(),
              " held on the winning coldkey graduates into Permanent Loyalty at Day 90 (no double-dipping during the Days 1-30 Miner Hold Bonus window; bonus ",
              alphaSym(),
              " stays non-compounding)."
            )
          ),
          h("section", { class: focusTopic === "loyalty" ? "rules-group is-highlight" : "rules-group" },
            h("span", { class: "rules-group-kicker" }, "02 · LOYALTY YIELD"),
            h("h3", null, "Permanent Loyalty Math"),
            h("p", null,
              "Pure uncapped participation: ",
              h("b", null, "4.0%/day"),
              " of the unreserved Loyalty Vault splits pro-rata across qualified 90-day holders (1.0× at Day 90 scaling linearly to 1.5× at Day 180; bounded by the contract's immutable 6.0%/day circuit breaker). Currently ",
              h("b", null, "+" + fmtDec(r.loyalty1xDaily, 1) + " to +" + fmtDec(r.loyaltyMaxDaily, 1) + " ", alphaSym(), "/d"),
              " per 1,000 ", alphaSym(), " -> up to ",
              h("b", null, fmtDec(r.totalHolderMaxPer1k, 1) + " ", alphaSym(), "/d"),
              " with " + fmtDec(r.basePer1k, 1) + " ", alphaSym(), "/d base yield (" + multStr + "); auto-staked >= 2 ", alphaSym(), "."
            )
          ),
          h("section", { class: "rules-group" },
            h("span", { class: "rules-group-kicker" }, "03 · SELF-CUSTODY & LIFO"),
            h("h3", null, "Partial Sales & Validator Moves"),
            h("p", null,
              "Reward-first per-lot LIFO on partial sales (newest buys and rewards exit first; mature principal keeps earning); switching validators on SN116 preserves hold clock; cross-coldkey or cross-subnet moves reset clock."
            )
          ),
          h("section", { class: focusTopic === "ignition" ? "rules-group is-highlight" : "rules-group" },
            h("span", { class: "rules-group-kicker" }, "04 · LAUNCH CAMPAIGN"),
            h("h3", null, "Ignition Pool & Last Holders Standing"),
            h("p", null,
              "100% reserved for liquid open-market spot ", alphaSym(), " (Bitstarter crowdloan tranches excluded). 30-day entry window weighted strictly by ",
              h("b", null, "spot ", alphaSym(), " × days held"),
              " (existing/Day-1 holders earn up to 1.5× the weight of Day-30 entries). Dipping below your locked Day-30 balance ",
              h("b", null, "(beyond a 10 ", alphaSym(), " gas/dust buffer)"),
              " during Days 31-180 routes 100% of your unpaid Ignition share pro-rata to remaining finishers."
            )
          )
        ),
        h("div", { class: "rules-modal-foot" },
          h("span", null, "SN116 Genesis emission block #9,211,242 · 100% self-custody in your own coldkey"),
          h("span", null, "Press Esc or click outside to close")
        )
      )
    );

    document.addEventListener("keydown", onKeyDown);
    document.body.appendChild(backdrop);
    closeBtn.focus();
  }

  // =========================================================================
  // MAIN VIEW RENDERER
  // =========================================================================
  function renderApp(state) {
    var app = document.getElementById("app");
    var modeChip = document.getElementById("modeChip");
    var stamp = document.getElementById("feedstamp");

    if (modeChip) {
      modeChip.textContent = "SELF-CUSTODY";
    }
    if (stamp) {
      stamp.textContent = "Verified Finney snapshot #" + fmtInt(state.snapshotBlock);
    }

    // Live ticking countdown badge (kept solely on The Ignition Pool hero card header)
    var maxWindowCloseMs = Date.now() + HOLDERNOMICS_CONFIG.ignitionEntryDays * 86400000;
    var effectiveCloseMs = state.isPreview ? Math.min(state.closeUtcMs, maxWindowCloseMs) : state.closeUtcMs;
    var heroCountdownBadge = h("span", { class: "chip chip-countdown" }, formatCountdownText(effectiveCloseMs));
    setInterval(function () {
      heroCountdownBadge.textContent = formatCountdownText(effectiveCloseMs);
    }, 1000);

    // Interactive state
    var inspectorMode = "wallet"; // "wallet" | "simulate"
    var selectedPreset = state.presets[0];
    var searchQuery = "";
    var pinnedWalletRec = null;
    var simStakeAlpha = 1000;
    var activeCohort = "all";
    var sortBy = "principal"; // "principal" | "streak" | "bonus"

    var inspectorBodyHost = h("div", { class: "inspector-controls" });
    var pinnedRowHost = h("div");
    var tableBody = h("tbody");

    var lookupInput = h("input", {
      type: "search",
      class: "lookup-input",
      placeholder: "Paste SS58 (5...) or 0x coldkey (read-only, no wallet connect)",
      "aria-label": "Paste SS58 or 0x coldkey"
    });

    var pageSize = 25;
    var currentPage = 0;
    var pagerHost = h("div");

    var presetChips = state.presets.map(function (p, idx) {
      return h("button", {
        type: "button",
        class: "example-chip",
        "aria-pressed": idx === 0 ? "true" : "false",
        onclick: function () {
          selectedPreset = p;
          lookupInput.value = "";
          searchQuery = "";
          pinnedWalletRec = findLeaderboardMatch(p.coldkey);
          jumpPageToWallet(pinnedWalletRec);
          presetChips.forEach(function (b, bi) {
            b.setAttribute("aria-pressed", bi === idx ? "true" : "false");
          });
          drawInspector();
          drawLeaderboard();
        }
      }, p.buttonLabel);
    });

    function findLeaderboardMatch(ckQuery) {
      var q = String(ckQuery || "").trim().toLowerCase();
      if (!q) return null;
      for (var i = 0; i < state.leaderboard.length; i++) {
        var r = state.leaderboard[i];
        if (r.coldkey.toLowerCase().indexOf(q) >= 0 || maskColdkey(r.coldkey).toLowerCase().indexOf(q) >= 0) {
          return r;
        }
      }
      return null;
    }

    function resolveInspectedWallet(q) {
      var clean = String(q || "").trim();
      if (!clean) return selectedPreset;

      if (state.rawDoc && state.rawDoc.lookupByColdkey) {
        var hit = state.rawDoc.lookupByColdkey[clean] || state.rawDoc.lookupByColdkey[clean.toLowerCase()];
        if (hit) {
          var age = Number(hit.oldestAgeDays) || 0;
          var rem = Number(hit.daysToFirstMaturity) || 0;
          var pNum = Number(hit.principalAlpha) || 0;
          var earnedNum = Number(hit.cumulativeEarnedAlpha) || 0;
          return {
            rank: hit.rank,
            coldkey: clean,
            cohort: rem === 0 ? "Qualifying Holder" : "Building Streak",
            statusChip: rem === 0 ? "◆ DAY-90 LOYALTY ACTIVE" : ("◆ QUALIFIES IN " + rem + "D"),
            statusVariant: rem === 0 ? "green" : "default",
            streakDays: age,
            loyaltyWeightNote: rem === 0 ? "1.00×–1.50× Loyalty weight active" : ("Activates at Day 90 (" + rem + "d remaining)"),
            principalNum: pNum,
            bufferNote: "Rank #" + hit.rank + " · " + hit.deliveryMode,
            ignitionSeat: rem === 0 ? "Active (90d Max)" : "Seated (90d Max)",
            ignitionEstNum: earnedNum,
            ignitionNote: "Validator: " + hit.primaryValidatorHotkey,
            earnedLiveNum: earnedNum,
            upcomingMode: "earned_live",
            upcomingPaidNote: hit.cumulativePaidAlpha + " paid · " + hit.pendingUnpaidAlpha + " pending",
            daysRemaining: rem,
            retentionProgress: rem === 0
              ? "◆ Permanent 90-day loyalty active. Payouts push straight onto your validator hotkey at >= 2 α."
              : (Math.round((Math.min(90, age) / 90) * 100) + "% to permanent 90-day loyalty. Starts in " + rem + " days."),
            exitPenaltyText: "Exit today: lose " + age + "-day hold streak + forfeit remaining Ignition Pool eligibility."
          };
        }
      }

      var lower = clean.toLowerCase();
      for (var i = 0; i < state.presets.length; i++) {
        if (state.presets[i].coldkey.toLowerCase().indexOf(lower) >= 0) {
          return state.presets[i];
        }
      }
      var lbHit = findLeaderboardMatch(lower);
      if (lbHit) {
        var left = Math.max(0, 90 - lbHit.streakDays);
        var pct = Math.min(100, Math.round((lbHit.streakDays / 90) * 100));
        var isBsOnly = lbHit.cohortKey === "bitstarter" && !(lbHit.survivorBonusNum > 0);
        var hasBsPlusSpot = lbHit.cohortKey === "bitstarter" && lbHit.spotPrincipalNum > 0;
        var shortSeat = isBsOnly
          ? "Spot-only pool"
          : hasBsPlusSpot
            ? "Seated (Spot Only)"
            : (left === 0 ? "Active (90d Max)" : (lbHit.streakDays >= 30 ? "Seated (90d Max)" : ("Seated (" + (60 + lbHit.streakDays) + "d Wt)")));
        var hitRates = computeLoyaltyDailyRates(lbHit.principalNum, state.vaultPoolNum, state.maturedPrincipalNum);
        return {
          rank: lbHit.rank,
          coldkey: lbHit.coldkey,
          cohort: lbHit.cohort,
          statusChip: left === 0 ? ("◆ " + lbHit.cohort.toUpperCase() + " · ACTIVE") : ("◆ " + lbHit.cohort.toUpperCase() + " · STARTS IN " + left + "D"),
          statusVariant: left === 0 ? "green" : "default",
          streakDays: lbHit.streakDays,
          loyaltyWeightNote: left === 0 ? "1.00×–1.50× Loyalty weight active" : "Activates at 1.00× on Day 90",
          principalNum: lbHit.principalNum,
          bufferNote: isBsOnly
            ? ("Rank #" + lbHit.rank + " · Genesis-credited Permanent Loyalty")
            : hasBsPlusSpot
              ? ("Rank #" + lbHit.rank + " · " + fmtDec(lbHit.spotPrincipalNum, 2) + " α spot + Bitstarter")
              : ("Rank #" + lbHit.rank + " · Intact (beyond a 10 α gas/dust buffer)"),
          ignitionSeat: shortSeat,
          ignitionEstNum: lbHit.survivorBonusNum,
          ignitionNote: isBsOnly
            ? "100% of Ignition reserved for spot α"
            : hasBsPlusSpot
              ? ("Calculated strictly on " + fmtDec(lbHit.spotPrincipalNum, 2) + " α spot")
              : "Eligible for Last Holders Standing pool",
          upcomingMode: left === 0 ? "active_daily" : "starts_in",
          daysRemaining: left,
          retentionProgress: isBsOnly
            ? "◆ Verified Bitstarter 24 pledger. Genesis-credited Permanent Loyalty active; Ignition Pool stays 100% reserved for liquid spot buyers."
            : (left === 0
                ? "◆ Permanent 90-day loyalty active. Starts daily Loyalty payouts automatically."
                : (pct + "% to permanent 90-day loyalty. Starts in " + left + " days.")),
          exitPenaltyText: isBsOnly
            ? ("Exit today: lose active Day-90 Permanent Loyalty status (+" + fmtDec(hitRates.loyalty1xDaily, 1) + " α/d).")
            : ("Exit today: lose " + lbHit.streakDays + "-day streak + forfeit est. " + fmtInt(lbHit.survivorBonusNum) + " α Ignition share to remaining holders.")
        };
      }
      return null;
    }

    function renderWalletCheckerView() {
      var rec = resolveInspectedWallet(searchQuery);
      var controls = h("div", { class: "inspector-controls" },
        h("div", { class: "lookup-input-wrap" }, lookupInput),
        h("div", { class: "examples-row", "aria-label": "Sample holder profiles" },
          h("span", { class: "examples-label" }, "Examples:"),
          presetChips
        )
      );

      if (!rec) {
        controls.appendChild(
          h("div", { class: "card" },
            h("p", { class: "notice" },
              h("strong", null, "No qualifying Subnet 116 position found for that coldkey yet. "),
              "Wallets require at least 50 ", alphaSym(), " staked on SN116 (verified Bitstarter 24 pledgers are floor-exempt). Switch to Estimate My Rewards above to model a new position."
            )
          )
        );
        return controls;
      }

      var chipCls = rec.statusVariant === "green" ? "chip chip-green" : rec.statusVariant === "muted" ? "chip" : "chip chip-label";
      var barVar = rec.statusVariant === "green" ? "green" : rec.statusVariant === "muted" ? "muted" : "red";
      var walletRates = computeLoyaltyDailyRates(rec.principalNum, state.vaultPoolNum, state.maturedPrincipalNum);

      var upcomingValNode;
      var upcomingSubNode;
      if (rec.upcomingMode === "earned_live") {
        upcomingValNode = alphaQty("+" + fmtDec(rec.earnedLiveNum, 2), " earned");
        upcomingSubNode = rec.upcomingPaidNote;
      } else if (rec.upcomingMode === "active_daily") {
        upcomingValNode = alphaQty("Up to +" + fmtDec(walletRates.loyaltyMaxDaily, 1), "/d");
        upcomingSubNode = alphaQty("+" + fmtDec(walletRates.loyalty1xDaily, 1), "/d at 1.0× (+" + fmtDec(walletRates.baseDaily, 1) + "/d base)");
      } else {
        upcomingValNode = "Starts in " + rec.daysRemaining + "d";
        upcomingSubNode = alphaQty("+" + fmtDec(walletRates.loyalty1xDaily, 1) + " to +" + fmtDec(walletRates.loyaltyMaxDaily, 1), "/d Loyalty");
      }

      controls.appendChild(
        h("div", { class: "card card-leader" },
          h("div", { class: "card-head" },
            h("span", { class: "mono" }, rec.coldkey),
            h("div", { class: "chips" },
              h("span", { class: chipCls }, rec.statusChip),
              h("button", {
                type: "button",
                class: "btn btn-sm",
                onclick: function () { openShareModal(rec); }
              }, "Share card ↗")
            )
          ),

          // Unified Coordinate Milestone Diamond Streak Bar
          h("div", { class: "milestone-wrap" },
            h("div", { class: "milestone-head" },
              h("span", null, "Hold streak: ", h("b", null, rec.streakDays + " / 90 days")),
              h("span", null, rec.loyaltyWeightNote)
            ),
            milestoneTrackBlock(rec.streakDays, barVar)
          ),

          h("dl", { class: "wallet-grid" },
            h("div", { class: "wallet-cell" },
              h("dt", null, "Leaderboard rank"),
              h("dd", null, "#" + (rec.rank || "-")),
              h("dd", { class: "note" }, rec.cohort)
            ),
            h("div", { class: "wallet-cell" },
              h("dt", null, "Eligible principal"),
              h("dd", null, alphaQty(fmtDec(rec.principalNum, 2))),
              h("dd", { class: "note" }, rec.bufferNote)
            ),
            h("div", { class: "wallet-cell" },
              h("dt", null, "The Ignition Pool"),
              h("dd", null, rec.ignitionSeat),
              h("dd", { class: "note" }, rec.ignitionEstNum > 0
                ? alphaQty("Est. +" + fmtDec(rec.ignitionEstNum, 1), " + survivor bonus")
                : rec.ignitionNote)
            ),
            h("div", { class: "wallet-cell" },
              h("dt", null, "Permanent Loyalty"),
              h("dd", { class: "display-red" }, upcomingValNode),
              h("dd", { class: "note" }, upcomingSubNode)
            )
          ),

          // Cost of Exiting Today Loss-Aversion Strip
          h("div", { class: rec.statusVariant === "green" ? "retention-strip is-active" : "retention-strip" },
            h("span", null, rec.retentionProgress),
            h("span", { class: "retention-warn" }, rec.exitPenaltyText)
          )
        )
      );
      return controls;
    }

    // Tab 2: "Estimate My Rewards" Position Simulator
    function renderSimulatorView() {
      var simCardHost = h("div");
      var stakeInput = h("input", {
        type: "number",
        min: "50",
        max: "250000",
        step: "50",
        value: String(simStakeAlpha),
        class: "sim-input",
        "aria-label": "Simulated Alpha stake amount"
      });

      var simPresets = [100, 1000, 5000, 10000, 25000];
      var simChipBtns = simPresets.map(function (amt) {
        return h("button", {
          type: "button",
          class: "btn btn-sm",
          "aria-pressed": amt === simStakeAlpha ? "true" : "false",
          onclick: function () {
            simStakeAlpha = amt;
            stakeInput.value = String(amt);
            simChipBtns.forEach(function (b, bi) {
              b.setAttribute("aria-pressed", simPresets[bi] === amt ? "true" : "false");
            });
            drawSimOutput();
          }
        }, alphaQty(fmtInt(amt)));
      });

      function drawSimOutput() {
        simCardHost.textContent = "";
        var stake = Math.max(0, Number(stakeInput.value) || 0);
        var windowOpen = effectiveCloseMs > Date.now();
        var daysLeftInWindow = windowOpen ? Math.max(1, Math.min(30, Math.ceil((effectiveCloseMs - Date.now()) / 86400000))) : 0;
        var ignitionHoldWeightDays = 60 + daysLeftInWindow; // 90d on Day 1 -> 61d on Day 29

        // Shared single-source-of-truth Loyalty daily rates (pure uncapped 4.0%/day reservoir participation, including simulated position):
        var simRates = computeLoyaltyDailyRates(
          stake >= HOLDERNOMICS_CONFIG.minEligiblePrincipalAlpha ? stake : 0,
          state.vaultPoolNum,
          state.maturedPrincipalNum,
          true
        );
        var lowDailyLoyalty = simRates.loyalty1xDaily;
        var highDailyLoyalty = simRates.loyaltyMaxDaily;

        // Ignition share estimate weighted by (stake * ignitionHoldWeightDays) vs existing spot pool * 82 avg days
        var estPot = Math.min(HOLDERNOMICS_CONFIG.ignitionMaxPotAlpha, Math.max(HOLDERNOMICS_CONFIG.previewIgnitionPotEstimateAlpha, (state.vaultPoolNum || HOLDERNOMICS_CONFIG.previewVaultPoolAlpha) * 0.5));
        var userWeight = stake * ignitionHoldWeightDays;
        var spotPoolBase = state.ignitionSpotPrincipalNum || HOLDERNOMICS_CONFIG.ignitionSpotPrincipalAlpha;
        var totalWeight = (spotPoolBase * 82) + userWeight;
        var estIgnitionShare = (windowOpen && stake >= HOLDERNOMICS_CONFIG.minEligiblePrincipalAlpha && totalWeight > 0)
          ? (estPot * (userWeight / totalWeight))
          : 0;

        simCardHost.appendChild(
          h("div", { class: "card card-hero" },
            h("div", { class: "card-head" },
              h("span", { class: "eyebrow" }, "SIMULATED SUBNET 116 POSITION"),
              h("span", { class: "chip chip-label" }, "VARIABLE ON-CHAIN RATES")
            ),
            stake < HOLDERNOMICS_CONFIG.minEligiblePrincipalAlpha
              ? h("p", { class: "notice" },
                  h("strong", null, "Minimum 50 α required. "),
                  "Positions below 50 ", alphaSym(), " are filtered out as dust (except verified Bitstarter 24 crowdloan wallets)."
                )
              : h("dl", { class: "wallet-grid" },
                  h("div", { class: "wallet-cell" },
                    h("dt", null, "Day-90 activation date"),
                    h("dd", null, formatFutureDate(90)),
                    h("dd", { class: "note" }, "Permanent Loyalty activates (90 days)")
                  ),
                  h("div", { class: "wallet-cell" },
                    h("dt", null, "Est. daily Loyalty (post-Day 90)"),
                    h("dd", { class: "display-red" }, alphaQty("+" + fmtDec(lowDailyLoyalty, 2) + " to +" + fmtDec(highDailyLoyalty, 2), "/d")),
                    h("dd", { class: "note" }, alphaQty("Plus ~" + fmtDec(simRates.baseDaily, 2), "/d base (up to " + fmtDec(simRates.totalHolderMaxDaily, 1) + "/d total)"))
                  ),
                  h("div", { class: "wallet-cell" },
                    h("dt", null, "Est. Ignition Pool share"),
                    h("dd", null, windowOpen ? alphaQty("+" + fmtDec(estIgnitionShare, 1)) : "Window closed"),
                    h("dd", { class: "note" }, windowOpen
                      ? (ignitionHoldWeightDays + "d duration weight · streams Days 91–180")
                      : "Permanent 90-day Loyalty still active")
                  ),
                  h("div", { class: "wallet-cell" },
                    h("dt", null, "Custody & liquidity"),
                    h("dd", { class: "status-green" }, "◆ Zero Lockups"),
                    h("dd", { class: "note" }, "Stays liquid in your own wallet on SN116")
                  )
                ),
            h("p", { class: "footnote" }, "Estimates reflect pure uncapped participation in the 4.0%/day unreserved Loyalty Vault drip (1.0× weight at Day 90 scaling linearly to 1.5× at Day 180, bounded by the contract's immutable 6.0%/day circuit breaker), accounting for your simulated position's pool share. Entering earlier in the 30-day Ignition window captures higher spot α × days duration weight.")
          )
        );
      }

      stakeInput.addEventListener("input", function () {
        simStakeAlpha = Number(stakeInput.value) || 0;
        simChipBtns.forEach(function (b, bi) {
          b.setAttribute("aria-pressed", simPresets[bi] === simStakeAlpha ? "true" : "false");
        });
        drawSimOutput();
      });

      drawSimOutput();
      return h("div", { class: "inspector-controls" },
        h("div", { class: "sim-bar" },
          h("label", { class: "eyebrow" }, "Stake amount:"),
          h("div", { class: "sim-input-group" }, stakeInput, alphaSym()),
          h("div", { class: "chips" }, simChipBtns)
        ),
        simCardHost
      );
    }

    var modeTabWallet = h("button", {
      type: "button",
      role: "tab",
      class: "seg-btn",
      "aria-selected": "true",
      onclick: function () {
        inspectorMode = "wallet";
        modeTabWallet.setAttribute("aria-selected", "true");
        modeTabSim.setAttribute("aria-selected", "false");
        drawInspector();
      }
    }, "Check My Wallet");

    var modeTabSim = h("button", {
      type: "button",
      role: "tab",
      class: "seg-btn",
      "aria-selected": "false",
      onclick: function () {
        inspectorMode = "simulate";
        modeTabWallet.setAttribute("aria-selected", "false");
        modeTabSim.setAttribute("aria-selected", "true");
        drawInspector();
      }
    }, "Estimate My Rewards");

    function drawInspector() {
      inspectorBodyHost.textContent = "";
      inspectorBodyHost.appendChild(inspectorMode === "wallet" ? renderWalletCheckerView() : renderSimulatorView());
    }

    lookupInput.addEventListener("input", function () {
      searchQuery = lookupInput.value || "";
      pinnedWalletRec = findLeaderboardMatch(searchQuery);
      jumpPageToWallet(pinnedWalletRec);
      presetChips.forEach(function (b) { b.setAttribute("aria-pressed", "false"); });
      drawInspector();
      drawLeaderboard();
    });

    // Leaderboard Cohort Filters, Pagination & Sort Segmented Control
    var isPreviewSlice = state.leaderboard.length < state.qualifyingWallets;
    var cohortDefs = [
      {
        key: "all",
        labelText: isPreviewSlice
          ? ("Top holders (" + state.leaderboard.length + " of " + fmtInt(state.qualifyingWallets) + ")")
          : ("All holders (" + fmtInt(state.leaderboard.length) + ")")
      },
      { key: "bitstarter", label: "Bitstarter 24" },
      { key: "genesis", label: "Genesis wave" },
      { key: "ignition", label: "Ignition cohort" }
    ];

    var cohortButtons = cohortDefs.map(function (c) {
      var count = c.key === "all"
        ? state.leaderboard.length
        : state.leaderboard.filter(function (r) { return r.cohortKey === c.key; }).length;
      var btnText = c.labelText || (c.label + " (" + count + ")");
      return h("button", {
        type: "button",
        class: "btn btn-sm",
        "aria-pressed": c.key === "all" ? "true" : "false",
        onclick: function () {
          activeCohort = c.key;
          currentPage = 0;
          cohortButtons.forEach(function (b, bi) {
            b.setAttribute("aria-pressed", cohortDefs[bi].key === c.key ? "true" : "false");
          });
          drawLeaderboard();
        }
      }, btnText);
    });

    var sortDefs = [
      { key: "principal", label: "By Principal" },
      { key: "streak", label: "By Longest Streak" },
      { key: "bonus", label: "By Survivor Bonus" }
    ];

    var sortButtons = sortDefs.map(function (s) {
      return h("button", {
        type: "button",
        class: "seg-btn",
        "aria-pressed": s.key === "principal" ? "true" : "false",
        onclick: function () {
          sortBy = s.key;
          currentPage = 0;
          sortButtons.forEach(function (b, bi) {
            b.setAttribute("aria-pressed", sortDefs[bi].key === s.key ? "true" : "false");
          });
          drawLeaderboard();
        }
      }, s.label);
    });

    function getSortedRows() {
      var copy = state.leaderboard.slice();
      copy.sort(function (a, b) {
        if (sortBy === "streak") {
          if (b.streakDays !== a.streakDays) return b.streakDays - a.streakDays;
          return b.principalNum - a.principalNum;
        }
        if (sortBy === "bonus") {
          if (b.survivorBonusNum !== a.survivorBonusNum) return b.survivorBonusNum - a.survivorBonusNum;
          return b.principalNum - a.principalNum;
        }
        return b.principalNum - a.principalNum;
      });
      return copy;
    }

    function jumpPageToWallet(rec) {
      if (!rec) return;
      if (activeCohort !== "all" && rec.cohortKey !== activeCohort) {
        activeCohort = "all";
        cohortButtons.forEach(function (b, bi) {
          b.setAttribute("aria-pressed", cohortDefs[bi].key === "all" ? "true" : "false");
        });
      }
      var sorted = getSortedRows().filter(function (r) {
        return activeCohort === "all" || r.cohortKey === activeCohort;
      });
      for (var i = 0; i < sorted.length; i++) {
        if (sorted[i].coldkey === rec.coldkey) {
          currentPage = Math.floor(i / pageSize);
          return;
        }
      }
    }

    function drawLeaderboard() {
      tableBody.textContent = "";
      pinnedRowHost.textContent = "";
      pagerHost.textContent = "";

      var sortedAll = getSortedRows();

      // Pinned User Summary Row when a wallet is searched or selected
      if (pinnedWalletRec) {
        var idxInSort = -1;
        for (var i = 0; i < sortedAll.length; i++) {
          if (sortedAll[i].coldkey === pinnedWalletRec.coldkey) {
            idxInSort = i;
            break;
          }
        }
        var gapMsg;
        if (idxInSort === 0) {
          gapMsg = "Rank #1 Leader in current sort";
        } else if (idxInSort > 0) {
          var above = sortedAll[idxInSort - 1];
          if (sortBy === "streak") {
            gapMsg = "+" + Math.max(1, above.streakDays - pinnedWalletRec.streakDays) + "d streak to pass #" + idxInSort;
          } else {
            var deltaAlpha = Math.max(0.01, above.principalNum - pinnedWalletRec.principalNum);
            gapMsg = "+" + fmtDec(deltaAlpha, 2) + " α to pass #" + idxInSort;
          }
        } else {
          gapMsg = pinnedWalletRec.streakDays + " / 90d streak";
        }

        pinnedRowHost.appendChild(
          h("div", { class: "pinned-row-bar" },
            h("span", null, h("b", null, "◆ Your wallet: "), maskColdkey(pinnedWalletRec.coldkey), " · #", String(idxInSort >= 0 ? idxInSort + 1 : pinnedWalletRec.rank), " · ", pinnedWalletRec.streakDays + "/90d"),
            h("div", { class: "chips" },
              h("span", null, gapMsg),
              h("button", {
                type: "button",
                class: "btn btn-sm",
                onclick: function () {
                  pinnedWalletRec = null;
                  lookupInput.value = "";
                  searchQuery = "";
                  drawInspector();
                  drawLeaderboard();
                }
              }, "Clear")
            )
          )
        );
      }

      // Assign each wallet's global rank in the current sort BEFORE cohort filtering
      var rankedAll = sortedAll.map(function (item, idx) {
        return { row: item, globalRank: idx + 1 };
      });

      var filteredRows = rankedAll.filter(function (entry) {
        if (activeCohort !== "all" && entry.row.cohortKey !== activeCohort) return false;
        return true;
      });

      if (!filteredRows.length) {
        tableBody.appendChild(h("tr", null, h("td", { colspan: 7 }, "No qualifying holders in this cohort filter.")));
        return;
      }

      var totalPages = Math.max(1, Math.ceil(filteredRows.length / pageSize));
      if (currentPage >= totalPages) currentPage = totalPages - 1;
      var pageRows = filteredRows.slice(currentPage * pageSize, (currentPage + 1) * pageSize);

      pageRows.forEach(function (entry) {
        var r = entry.row;
        var globalRank = entry.globalRank;
        var pct = Math.min(100, Math.round((r.streakDays / 90) * 100));
        var isTop = globalRank === 1;
        var isPinned = pinnedWalletRec && pinnedWalletRec.coldkey === r.coldkey;
        var isActive = r.streakDays >= 90;
        var rowRates = computeLoyaltyDailyRates(r.principalNum, state.vaultPoolNum, state.maturedPrincipalNum);
        var daysLeft = Math.max(1, 90 - r.streakDays);

        var dailyCellNode = isActive
          ? h("td", { class: "daily-cell" },
              h("span", { class: "daily-active-val" }, alphaQty("+" + fmtDec(rowRates.loyalty1xDaily, 1), "/d")),
              h("span", { class: "daily-sub" }, "Active daily")
            )
          : h("td", { class: "daily-cell" },
              h("span", { class: "daily-building-val" }, alphaQty("~" + fmtDec(rowRates.loyalty1xDaily, 1), "/d")),
              h("span", { class: "daily-sub" }, "Starts in " + daysLeft + "d")
            );

        tableBody.appendChild(
          h("tr", {
            class: (isTop ? "is-top " : "") + (isPinned ? "is-pinned" : ""),
            title: "Click to inspect wallet & share card",
            onclick: function () {
              inspectorMode = "wallet";
              modeTabWallet.setAttribute("aria-selected", "true");
              modeTabSim.setAttribute("aria-selected", "false");
              lookupInput.value = r.coldkey;
              searchQuery = r.coldkey;
              pinnedWalletRec = r;
              presetChips.forEach(function (b) { b.setAttribute("aria-pressed", "false"); });
              drawInspector();
              drawLeaderboard();
              var sec = document.getElementById("streak");
              if (sec && sec.scrollIntoView) sec.scrollIntoView({ behavior: "smooth", block: "start" });
            }
          },
            h("td", { class: "mono" }, isTop ? crownSvg() : null, "#" + globalRank),
            h("td", { class: "mono" }, maskColdkey(r.coldkey)),
            h("td", null, h("span", { class: r.cohortKey === "bitstarter" ? "chip chip-green" : "chip chip-label" }, r.cohort)),
            h("td", { class: "num mono" }, alphaQty(fmtDec(r.principalNum, 2))),
            h("td", { class: "streak-cell" },
              h("div", { class: "streak-meta" },
                h("b", null, r.streakDays + " / 90d"),
                h("span", null, r.statusLabel)
              ),
              progressBarSvg(pct, isActive ? "green" : "red")
            ),
            dailyCellNode,
            r.survivorBonusNum > 0
              ? h("td", { class: "daily-cell" },
                  h("span", { class: "mono" }, alphaQty("+" + fmtDec(r.survivorBonusNum, 1), " est.")),
                  r.spotPrincipalNum > 0
                    ? h("span", { class: "daily-sub" }, alphaQty("On " + fmtInt(r.spotPrincipalNum), " spot"))
                    : null
                )
              : h("td", { class: "daily-cell" },
                  h("span", { class: "daily-building-val" }, "Spot-only"),
                  h("span", { class: "daily-sub" }, "Excluded")
                )
          )
        );
      });

      if (totalPages > 1) {
        var pageButtons = [];
        pageButtons.push(
          h("button", {
            type: "button",
            class: "btn btn-sm",
            disabled: currentPage === 0,
            onclick: function () { if (currentPage > 0) { currentPage--; drawLeaderboard(); } }
          }, "← Previous")
        );
        for (var pi = 0; pi < totalPages; pi++) {
          (function (pageIdx) {
            var isCur = pageIdx === currentPage;
            pageButtons.push(
              h("button", {
                type: "button",
                class: isCur ? "btn btn-sm btn-active" : "btn btn-sm",
                "aria-current": isCur ? "page" : null,
                "aria-label": "Page " + (pageIdx + 1),
                onclick: function () {
                  if (currentPage !== pageIdx) {
                    currentPage = pageIdx;
                    drawLeaderboard();
                  }
                }
              }, String(pageIdx + 1))
            );
          })(pi);
        }
        pageButtons.push(
          h("button", {
            type: "button",
            class: "btn btn-sm",
            disabled: currentPage >= totalPages - 1,
            onclick: function () { if (currentPage < totalPages - 1) { currentPage++; drawLeaderboard(); } }
          }, "Next →")
        );

        pagerHost.appendChild(
          h("div", { class: "pager-bar" },
            h("span", null, "Showing " + (currentPage * pageSize + 1) + "–" + Math.min(filteredRows.length, (currentPage + 1) * pageSize) + " of " + filteredRows.length + " wallets (Page " + (currentPage + 1) + " of " + totalPages + ")"),
            h("div", { class: "chips", role: "navigation", "aria-label": "Leaderboard pages" }, pageButtons)
          )
        );
      }
    }

    // =========================================================================
    // ASSEMBLE PAGE (STRICT PREVIEW VS LIVE CONSISTENCY FOR KPI 3)
    // =========================================================================
    var heroRates = computeLoyaltyDailyRates(1000, state.vaultPoolNum, state.maturedPrincipalNum);
    var multRatio = heroRates.multVsBase.toFixed(1);

    var kpi3ValueNode;
    var kpi3SubText;

    if (state.isPreview || (state.survivorEventsLive && state.redistributedNum > 0)) {
      kpi3ValueNode = alphaQty("+" + fmtInt(state.redistributedNum));
      kpi3SubText = "Forfeited to remaining holders";
    } else {
      kpi3ValueNode = alphaQty("0");
      kpi3SubText = "Starts on launch · 100% to finishers";
    }

    var page = h("div", { class: "page" },
      // SECTION 1: ABOVE THE FOLD (SURGICALLY DECLUTTERED)
      h("section", { id: "overview", class: "block" },
        h("div", null,
          h("p", { class: "eyebrow" }, "SUBNET 116 · HOLDERNOMICS & THE IGNITION POOL"),
          h("h1", null, "Conviction finally gets paid."),
          h("p", { class: "lede" }, "Hold 50+ ", alphaSym(), " in your own wallet for 90 days to earn protocol-routed Loyalty rewards. Zero lockups.")
        ),

        // 1. Top 4-KPI Strip (single-line subtext across all 4 cards)
        h("dl", { class: "counts-strip", "aria-label": "Holdernomics key metrics" },
          h("div", { class: "count-cell" },
            h("dt", null, "LOYALTY VAULT POOL"),
            h("dd", null, alphaQty(fmtInt(state.vaultPoolNum))),
            h("dd", { class: "sub" }, "Compounding daily · 0% burn")
          ),
          h("div", { class: "count-cell" },
            h("dt", null, "THE IGNITION POOL"),
            h("dd", { class: "display-red" }, alphaQty("Up to " + fmtInt(HOLDERNOMICS_CONFIG.ignitionMaxPotAlpha))),
            h("dd", { class: "sub" }, "50% of Day-30 vault · 30d entry")
          ),
          h("div", { class: "count-cell" },
            h("dt", null, "REDISTRIBUTED TO SURVIVORS"),
            h("dd", null, kpi3ValueNode),
            h("dd", { class: "sub" }, kpi3SubText)
          ),
          h("div", {
            class: "count-cell",
            title: "101 spot coldkeys (>= 50 α) + 24 Genesis Bitstarter wallets (1 overlap = 124 unique wallets). Team, escrow, treasury, exchanges, validator operators, and smart contracts excluded; mined Crown α graduates at Day 90 after its 30d Miner Hold Bonus window."
          },
            h("dt", null, "QUALIFYING HOLDERS"),
            h("dd", null, fmtInt(state.qualifyingWallets) + " wallets"),
            h("dd", { class: "sub" }, alphaQty(fmtInt(state.eligiblePrincipalNum), " · Retail & Bitstarter"))
          )
        ),

        // 2. Hero Duo Cards (balanced visual height + progressive disclosure footer links)
        h("div", { class: "duo" },
          // Left Hero Card: The 90-day holder edge
          h("div", { class: "card card-hero" },
            h("div", { class: "card-head" },
              h("span", { class: "eyebrow" }, "PERMANENT LOYALTY"),
              h("span", { class: "chip chip-label" }, "100% SELF-CUSTODY")
            ),
            h("h2", null, "The 90-day holder edge"),
            h("div", { class: "hero-yield-box" },
              h("div", { class: "hero-mult-col" },
                h("span", { class: "eyebrow" }, "UP TO"),
                h("div", { class: "hero-mult-num" }, multRatio + "×"),
                h("span", { class: "hero-mult-sub" }, "BASE STAKING YIELD")
              ),
              h("div", { class: "hero-rates-col" },
                h("div", { class: "hero-rate-rows" },
                  h("div", { class: "hero-rate-row is-primary" },
                    h("span", null, "90-Day Holder"),
                    h("span", { class: "hero-rate-val" }, alphaQty("Up to " + fmtDec(heroRates.totalHolderMaxPer1k, 1), "/d"))
                  ),
                  h("div", { class: "hero-rate-row is-base" },
                    h("span", null, "Under 90 Days (Base)"),
                    h("span", { class: "hero-rate-val" }, alphaQty(fmtDec(heroRates.basePer1k, 1), "/d"))
                  )
                ),
                h("div", { class: "hero-rate-caption" }, "Per 1,000 ", alphaSym(), " staked · Variable on-chain rate")
              )
            ),
            h("ul", { class: "perk-row", "aria-label": "Holder custody perks" },
              h("li", null, "Zero lockups"),
              h("li", { class: "perk-sep", "aria-hidden": "true" }, "◆"),
              h("li", null, "Auto-staked (>= 2 ", alphaSym(), ")"),
              h("li", { class: "perk-sep", "aria-hidden": "true" }, "◆"),
              h("li", null, "Switch validators freely")
            ),
            h("div", { class: "card-foot-row" },
              h("button", {
                type: "button",
                class: "rules-link-btn",
                onclick: function () { openRulesModal("loyalty", state); }
              }, "Full rules & math (50 ", alphaSym(), " min · LIFO · Bitstarter) ↗")
            )
          ),

          // Right Hero Card: The Ignition Pool
          h("div", { class: "card card-leader" },
            h("div", { class: "card-head" },
              h("span", { class: "eyebrow" }, "LAUNCH CAMPAIGN"),
              heroCountdownBadge
            ),
            h("div", { class: "hero-intro" },
              h("h2", null, "The Ignition Pool"),
              h("p", { class: "hint" }, "Enter in the first 30 days for a share of up to 30,000 ", alphaSym(), ". Early exits pay those who stay.")
            ),
            h("ol", { class: "stages" },
              h("li", { class: "stage-item is-now" },
                h("div", { class: "stage-top" }, h("span", null, "DAYS 1-30"), h("b", null, "◆ OPEN")),
                h("div", { class: "stage-title" }, "1. Lock seat"),
                h("div", { class: "stage-desc" }, "Hold 50+ ", alphaSym(), " before Day 30")
              ),
              h("li", { class: "stage-item" },
                h("div", { class: "stage-top" }, h("span", null, "DAYS 31-90"), h("span", null, "HOLD")),
                h("div", { class: "stage-title" }, "2. Hold 90 days"),
                h("div", { class: "stage-desc" }, "Keep principal intact")
              ),
              h("li", { class: "stage-item" },
                h("div", { class: "stage-top" }, h("span", null, "DAYS 91-180"), h("span", null, "STREAM")),
                h("div", { class: "stage-title" }, "3. Earn daily"),
                h("div", { class: "stage-desc" }, "Bonus streams over 90d")
              )
            ),
            h("p", { class: "notice" },
              h("strong", null, "Last Holders Standing: "),
              "Dip below your Day-30 balance (beyond a 10 ", alphaSym(), " gas/dust buffer) and 100% of your unpaid Ignition share routes to remaining holders."
            ),
            h("div", { class: "card-foot-row" },
              h("button", {
                type: "button",
                class: "rules-link-btn",
                onclick: function () { openRulesModal("ignition", state); }
              }, "Ignition weighting & exit rules ↗")
            )
          )
        )
      ),

      // SECTION 2: WALLET INSPECTOR + POSITION SIMULATOR (#streak)
      h("section", { id: "streak", class: "block" },
        h("div", { class: "block-head" },
          h("h2", { class: "section-label" }, "Wallet inspector & reward simulator"),
          h("div", { class: "seg-group", role: "tablist", "aria-label": "Wallet inspector or reward simulator" },
            modeTabWallet,
            modeTabSim
          )
        ),
        inspectorBodyHost
      ),

      // SECTION 3: GAMIFIED LEADERBOARD (#holders)
      h("section", { id: "holders", class: "block" },
        h("div", { class: "block-head" },
          h("h2", { class: "section-label" }, "Qualifying holder leaderboard"),
          h("div", { class: "chips" },
            h("span", { class: "chip chip-label" }, fmtInt(state.qualifyingWallets) + " QUALIFYING WALLETS"),
            h("span", { class: "chip" }, "CLICK ROW TO INSPECT & SHARE")
          )
        ),
        h("div", { class: "board-controls" },
          h("div", { class: "toolbar", role: "group", "aria-label": "Filter by holder cohort" }, cohortButtons),
          h("div", { class: "seg-group seg-group-compact", role: "group", "aria-label": "Sort leaderboard" }, sortButtons)
        ),
        pinnedRowHost,
        h("div", { class: "table-wrap" },
          h("table", null,
            h("thead", null,
              h("tr", null,
                h("th", null, "Rank"),
                h("th", null, "Coldkey"),
                h("th", null, "Cohort"),
                h("th", { class: "num" }, "Eligible principal"),
                h("th", null, "90-day streak & status"),
                h("th", { class: "num" }, "Daily Loyalty"),
                h("th", { class: "num" }, "Ignition bonus")
              )
            ),
            tableBody
          )
        ),
        pagerHost,
        h("p", { class: "table-footnote" }, "Daily Loyalty rates reflect the current variable on-chain rate at active/Day-90 weight (scaling to 1.5× by Day 180 where applicable). Rates are variable and not a fixed return.")
      ),

      // SECTION 4: WHERE HOLDER REWARDS COME FROM (#routing)
      h("section", { id: "routing", class: "block" },
        h("div", { class: "card flow-strip" },
          h("div", { class: "card-head" },
            h("h2", null, "Where holder rewards come from"),
            h("a", { class: "btn btn-sm", href: "https://dashboard.carbonphysics.ai/#/waterfall", rel: "noopener" }, "Technical miner waterfall ↗")
          ),
          h("p", { class: "hint" }, "Unclaimed Challenge decay and unopened slots never burn. For launch, 100% of all post-bonus overflow and 100% of the January 3 emission expansion route straight into the non-custodial Holder Loyalty Vault to fill The Ignition Pool and fund uncapped daily holder participation (Council Treasury holds ~11.7k ", alphaSym(), " and stays dialed to 0% during launch)."),
          flowBarSvg(HOLDERNOMICS_CONFIG.flowSplit.miners, HOLDERNOMICS_CONFIG.flowSplit.treasury),
          h("div", { class: "flow-legend" },
            h("span", null, h("span", { class: "swatch seg-miners" }), "Active Physics Miners (" + HOLDERNOMICS_CONFIG.flowSplit.miners + "%)"),
            h("span", null, h("span", { class: "swatch seg-treasury" }), "Council Treasury (" + HOLDERNOMICS_CONFIG.flowSplit.treasury + "% during launch · 50k ", alphaSym(), " cap)"),
            h("span", null, h("span", { class: "swatch seg-holders" }), "Holder Loyalty Vault (" + HOLDERNOMICS_CONFIG.flowSplit.holders + "% -> 87%+ · 100% Overflow · 0% Burn)")
          )
        )
      )
    );

    drawInspector();
    drawLeaderboard();
    app.textContent = "";
    app.appendChild(page);
  }

  function boot() {
    initTheme();
    fetch("data/loyalty.json", { headers: { Accept: "application/json" } })
      .then(function (res) {
        if (!res.ok) throw new Error("no_live_feed");
        return res.json();
      })
      .then(function (doc) {
        if (!doc || doc.schema !== "carbon.loyalty.dashboard.v2") throw new Error("bad_schema");
        renderApp(buildInitialState(doc));
      })
      .catch(function () {
        renderApp(buildInitialState(null));
      });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
