"use strict";
// Carbon Leaderboard (DASHBOARD-02 S2): the per-Challenge pages, drawn from
// board.v2 (`data/v2/<slug>.json`, carbon/dashboard/board_v2.py).
//
// The page renders board.v2 fields only. It computes no rank, king, margin,
// target or rule value of its own: every number is copied as the board gives
// it. A null field is not drawn (its reason stays in the JSON); a section
// with one shows a single muted line (MORE). Rule statements appear only
// while the rules card's status is OK, else one RULES_LINE stands in their
// place (in the target panel on a live board). No per-case, input or
// prediction value is drawn. The target's margins and noise guard, from the
// signed feed (VALIDATOR-33 A), are rule statements too: drawn only with an OK
// rules card (the Test Lead, #1144).
//
// Pages are pure functions from a board to a node tree ({tag, attrs,
// children}); `mount` turns a tree into DOM with createElement and text nodes,
// never HTML parsing. The pure part is exported for the Node checks
// (tests/cpu/dashboard_check.cjs); the DOM part runs only in a browser.
(function (root) {
  const SVG_NS = "http://www.w3.org/2000/svg";
  const REPO = "https://github.com/carbonphysicsai/Carbon";
  // Deploy-time display names, keyed by Challenge id (data/names.json); the fallback is the id in
  // title case. A value is a plain label (at most 40 characters), or {name, status, door, about, order}: a
  // status line and https door link for the card while it has no board, a one-line description, and its
  // place on the home page (1 is first). Plain text only.
  let NAMES = {};
  let DETAILS = {};
  const NAME_OK = /^[A-Za-z0-9][A-Za-z0-9 ._&'+-]{0,39}$/;
  const STATUS_OK = /^[A-Za-z0-9][A-Za-z0-9 ._&'+:,-]{0,59}$/;
  const ABOUT_OK = /^[A-Za-z0-9][A-Za-z0-9 ._&'+:,()\/-]{0,89}$/;
  const DOOR_OK = /^https:\/\/[A-Za-z0-9.-]+(:\d{1,5})?(\/[A-Za-z0-9._~\/-]*)?$/;
  const isObject = v => Boolean(v) && typeof v === "object" && !Array.isArray(v);
  function setNames(doc) {
    const given = isObject(doc) && isObject(doc.names) ? doc.names : {};
    NAMES = {};
    DETAILS = {};
    for (const [id, value] of Object.entries(given)) {
      const name = isObject(value) ? value.name : value;
      if (typeof name !== "string" || !NAME_OK.test(name)) continue;
      NAMES[id] = name;
      if (!isObject(value)) continue;
      const detail = {};
      if (typeof value.status === "string" && STATUS_OK.test(value.status)) detail.status = value.status;
      if (typeof value.door === "string" && DOOR_OK.test(value.door)) detail.door = value.door;
      if (typeof value.about === "string" && ABOUT_OK.test(value.about)) detail.about = value.about;
      if (Number.isSafeInteger(value.order) && value.order >= 1 && value.order <= 99) detail.order = value.order;
      if (detail.status || detail.door || detail.about || detail.order) DETAILS[id] = detail;
    }
  }
  function nameOf(id) {
    const key = String(id);
    if (Object.prototype.hasOwnProperty.call(NAMES, key)) return NAMES[key];
    return key.split(/[-_]+/).filter(Boolean).map(t => /^[a-z]\d+$/.test(t) ? t.toUpperCase() : t.charAt(0).toUpperCase() + t.slice(1)).join(" ");
  }
  const LINKS = {
    launchpad: REPO + "/blob/main/carbon/miner_mcp/README.md",
    guide: REPO + "/blob/main/docs/MINING.md",
    journey: REPO + "/blob/main/docs/development/FRESH_MINER_JOURNEY.md",
    source: REPO + "/tree/main/carbon/dashboard",
  };
  const ELIGIBLE = "Eligible for the championship";
  const RULES_LINE = "Rules unavailable";
  const MORE = "More coming as the Validator publishes it";
  const EMPTY_EPOCH = "no contenders: king paid";
  const PHASES = {
    LIVE: ["Live", "chip-live"],
    PRE_FIRST_RELEASE: ["Before first release", "chip-pre"],
    STALE: ["Stale", "chip-warn"],
  };
  const LADDER = {
    SHOWN: ["Shown", "chip-ok"],
    NO_IMPROVEMENT_BEYOND_GRAIN: ["no improvement beyond the grain", "chip-muted"],
    SEALED_UNTIL_GRAIN: ["sealed until the grain is posted", "chip-sealed"],
  };
  const REFUSALS = {
    malformed_submission: "Malformed submission",
    contract_digest_malformed: "Malformed contract digest",
    development_variant_not_served: "Development variant not served",
    contract_not_served: "Contract not served",
    challenge_mismatch: "Challenge mismatch",
    oversized_submission: "Submission too large",
    strategy_not_utf8: "Strategy is not UTF-8",
    strategy_bom: "Strategy has a byte-order mark",
    strategy_nesting_too_deep: "Strategy nesting too deep",
    strategy_not_json: "Strategy is not JSON",
    strategy_not_object: "Strategy must be an object",
    non_finite_value: "Non-finite value",
    duplicate_key: "Duplicate key",
    integer_out_of_range: "Integer out of range",
    hotkey_window_used: "Hotkey already used",
    receipt_block_missing: "Receipt block missing",
    level4_envelope_incomplete: "Level 4 submission incomplete",
    unclassified_refusal: "Other",
    other: "Other",
  };
  const SEALED_GRAIN = "Scores sealed until the screening grain is set";
  const ENTRANT_COLUMNS = [
    ["est_improvement_pct", "Estimate", "%"],
    ["lower_bound_pct", "Lower bound", "%"],
    ["guard_bar_pct", "Guard bar", "%"],
    ["gap_to_win_pct", "Gap to win", "%"],
    ["safety", "Safety", ""],
    ["outcome", "Outcome", ""],
  ];
  const STOPS = {efficacy: "stopped early: efficacy", futility: "stopped early: futility", max: "ran to the maximum"};
  const NETWORK_FIELDS = [["uids", "UIDs"], ["validators", "Validators"], ["emission", "Emission"]];

  // ---- Node trees ----
  function h(tag, attrs, ...kids) {
    const children = [];
    (function push(list) {
      for (const k of list) {
        if (k === null || k === undefined || k === false) continue;
        if (Array.isArray(k)) push(k);
        else if (typeof k === "object") children.push(k);
        else children.push({tag: "#text", attrs: {}, children: [], text: String(k)});
      }
    })(kids);
    return {tag, attrs: attrs || {}, children};
  }
  function walk(node, visit) { visit(node); for (const c of node.children) walk(c, visit); }
  function textOf(node) {
    const out = [];
    walk(node, n => { if (n.tag === "#text") out.push(n.text); });
    return out.join(" ").replace(/\s+/g, " ").trim();
  }
  function mount(node, doc, inSvg) {
    if (node.tag === "#text") return doc.createTextNode(node.text);
    const svg = inSvg || node.tag === "svg";
    const e = svg ? doc.createElementNS(SVG_NS, node.tag) : doc.createElement(node.tag);
    for (const [k, v] of Object.entries(node.attrs)) {
      if (v === null || v === undefined || v === false) continue;
      e.setAttribute(k, v === true ? "" : String(v));
    }
    for (const c of node.children) e.appendChild(mount(c, doc, svg));
    return e;
  }

  // ---- Formatting (display only) ----
  function isNum(v) { return typeof v === "number" && Number.isFinite(v); }
  function places(values) {
    let most = 0;
    for (const v of values) {
      if (!isNum(v)) continue;
      const text = String(v);
      if (text.includes("e")) return 6;
      const dot = text.indexOf(".");
      if (dot >= 0) most = Math.max(most, text.length - dot - 1);
    }
    return Math.min(6, most);
  }
  function fmt(v, digits) {
    if (!isNum(v)) return "—";
    return v.toFixed(digits === undefined ? places([v]) : digits);
  }
  // Totals show 3 decimals, or 2 where the board's unit says so (set per page).
  let PLACES = 3;
  const unitOf = board => board && board.ranking_section && board.ranking_section.unit || "";
  function setPlaces(board) { PLACES = / 2 dec/.test(unitOf(board)) ? 2 : 3; }
  const atPlaces = (round, v) => isNum(v) ? (round(v * 10 ** PLACES) / 10 ** PLACES).toFixed(PLACES) : "—";
  // ROUNDED UP, never below the real bar; a total is TRUNCATED. 1e-9 absorbs float noise.
  function toBeat(v) { return atPlaces(x => Math.ceil(x - 1e-9), v); }
  function total(v) { return atPlaces(x => Math.floor(x + 1e-9), v); }
  // The device-class chip shows only when the feed carries more than one class.
  function classChipShown(classes) {
    return new Set((classes || []).filter(Boolean)).size > 1;
  }
  function signed(v, digits) {
    if (!isNum(v)) return "—";
    return (v > 0 ? "+" : v < 0 ? "−" : "±") + Math.abs(v).toFixed(digits === undefined ? places([v]) : digits);
  }
  function plain(v) {
    if (v === null || v === undefined) return null;
    if (isNum(v)) return fmt(v);
    if (typeof v === "string" || typeof v === "boolean") return String(v);
    return null;
  }
  function shortKey(key) {
    const text = String(key);
    return text.length > 14 ? text.slice(0, 6) + "…" + text.slice(-4) : text;
  }
  function shortDigest(digest) {
    const text = String(digest || "");
    return text.startsWith("sha256:") ? text.slice(7, 15) : text.slice(0, 8);
  }
  function block(n) { return isNum(n) ? "#" + n.toLocaleString("en-US") : "—"; }
  function words(v) { return String(v ?? "").replaceAll("_", " ").toLowerCase(); }
  function utcSeconds(text) {
    const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})Z$/.exec(String(text || ""));
    if (!m) return null;
    const ms = Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6]);
    return Number.isFinite(ms) ? Math.floor(ms / 1000) : null;
  }
  function utc(seconds) {
    if (!isNum(seconds)) return "—";
    return new Date(seconds * 1000).toISOString().replace("T", " ").slice(0, 16) + " UTC";
  }
  function span(seconds) {
    if (!isNum(seconds)) return "—";
    const s = Math.max(0, Math.round(seconds));
    const d = Math.floor(s / 86400), hr = Math.floor(s % 86400 / 3600), mi = Math.floor(s % 3600 / 60);
    if (d) return d + " d" + (hr ? " " + hr + " h" : "");
    if (hr) return hr + " h" + (mi ? " " + mi + " min" : "");
    if (mi) return mi + " min";
    return s + " s";
  }
  function countdown(seconds) {
    if (!isNum(seconds)) return "—";
    if (seconds <= 0) return "due now";
    const s = Math.floor(seconds);
    const d = Math.floor(s / 86400);
    const clock = [Math.floor(s % 86400 / 3600), Math.floor(s % 3600 / 60), s % 60].map(x => String(x).padStart(2, "0")).join(":");
    return (d ? d + " d " : "") + clock;
  }
  function rulesOk(board) { return !!board.rules && board.rules.status === "OK"; }
  function sectionShort(board) {
    const s = board.ranking_section;
    return s ? s.display || s.name : "Score";
  }
  function sectionLabel(board) {
    const s = board.ranking_section;
    if (!s) return "screening value";
    return s.label || s.display || s.name;
  }

  // ---- Routes ----
  function parseRoute(hash) {
    const parts = String(hash || "").replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
    if (parts[0] === "b" && parts[1] && parts[2] === "m" && parts[3]) return {view: "miner", slug: parts[1], hotkey: parts[3]};
    if (parts[0] === "b" && parts[1]) return {view: "board", slug: parts[1]};
    if (parts[0] === "mine") return {view: "mine"};
    if (parts[0] === "miner-bonus" || parts[0] === "waterfall") return {view: "miner-bonus"};
    if (parts[0] === "updates") return {view: "updates"};
    if (parts[0] === "showcase") return {view: "showcase", file: parts[1] || null};
    if (parts[0] === "cooling") return {view: "home", sys: "cooling"};
    if (parts[0] === "actuator" || parts[0] === "robotics") return {view: "home", sys: "actuator"};
    return {view: "home"};
  }
  function boardHref(slug) { return "#/b/" + encodeURIComponent(slug); }
  // A link made before the version was in the slug (`<id>--<class>`, Lead audit #3) names the NEWEST live version of that
  // Challenge and class, as the Worker's alias does (feed.mjs aliasSlugs): the index entry it opens, or null.
  function aliasEntry(boards, slug) {
    const bare = e => (e.challenge.id + "--" + (e.device_class || "no-class")).toLowerCase().replace(/[^a-z0-9.-]+/g, "-").replace(/^-+|-+$/g, "");
    const order = v => String(v).split(".").map(p => (/^[0-9]+$/.test(p) ? Number(p) : NaN));
    const newer = (a, b) => { const [x, y] = [order(a), order(b)]; for (let i = 0; i < Math.max(x.length, y.length); i++) { if ((x[i] ?? -1) !== (y[i] ?? -1)) return (x[i] ?? -1) > (y[i] ?? -1); } return false; };
    let best = null;
    for (const e of boards || []) if (e.slug && e.challenge && bare(e) === slug && (!best || newer(e.challenge.version, best.challenge.version))) best = e;
    return best;
  }
  function minerHref(slug, hotkey) { return boardHref(slug) + "/m/" + encodeURIComponent(hotkey); }
  function labelsOf(board, full) {
    const labels = Array.isArray(board && board.labels) ? board.labels.slice() : [];
    if (!labels.includes("DEVELOPMENT")) labels.unshift("DEVELOPMENT");
    const l = (full || board || {}).launch;
    if (l && l.network === "mainnet") labels.push("MAINNET");
    return labels;
  }

  // ---- Small parts ----
  function chip(text, cls) { return h("span", {class: "chip " + (cls || "")}, text); }
  function eyebrow(text) { return h("p", {class: "eyebrow"}, text); }
  function copyButton(value, label) {
    return h("button", {type: "button", class: "copy", "data-copy": value, "aria-label": "Copy " + label, title: "Copy " + label}, "Copy");
  }
  function hotkey(value, opts) {
    const o = opts || {};
    return h("span", {class: "hotkey"}, o.href ? h("a", {href: o.href, class: "key", title: value}, shortKey(value)) : h("span", {class: "key", title: value}, shortKey(value)),
      o.copy ? copyButton(value, o.label || "hotkey") : null);
  }
  function stat(label, value, note, cls) {
    return h("div", {class: "stat " + (cls || "")}, h("dt", null, label), h("dd", null, value), note ? h("dd", {class: "note"}, note) : null);
  }
  function crown(label) {
    return h("svg", {viewBox: "0 0 24 16", class: label ? "crown crown-in" : "crown", ...(label ? {role: "img", "aria-label": label} : {"aria-hidden": "true"}), focusable: "false"},
      h("path", {d: "M2 14h20L20 4l-5 5-3-7-3 7-5-5z"}));
  }
  function table(caption, head, rows, opts) {
    // Never an empty table: callers draw a sentence instead.
    if (!rows.length) return null;
    const o = opts || {};
    return h("div", {class: "table-wrap"},
      h("table", {id: o.id || null},
        h("caption", {class: "sr-only"}, caption),
        h("thead", null, h("tr", null, head.map(([text, cls]) => h("th", {scope: "col", class: cls || null}, text)))),
        h("tbody", null, rows)));
  }

  // ---- Sparkline (pure layout) ----
  function niceRange(lo, hi) {
    if (lo === hi) { const pad = Math.abs(lo) * 0.05 || 0.05; return [lo - pad, hi + pad]; }
    const pad = (hi - lo) * 0.08;
    return [lo - pad, hi + pad];
  }
  function sparkline(spec) {
    const W = 900, H = 220, L = 8, R = 8, T = 22, B = 10;
    const main = spec.main || [], others = spec.others || [];
    const all = main.concat(others);
    const svg = h("svg", {viewBox: `0 0 ${W} ${H}`, class: "spark", role: "img", "aria-label": spec.title});
    svg.children.push(h("title", null, spec.title));
    if (!all.length) return svg;
    const [y0, y1] = niceRange(Math.min(...all.map(p => p.y)), Math.max(...all.map(p => p.y)));
    let x0 = Math.min(...all.map(p => p.x)), x1 = Math.max(...all.map(p => p.x));
    if (x0 === x1) { x0 -= 1; x1 += 1; }
    const sx = x => L + (x - x0) / (x1 - x0) * (W - L - R);
    const sy = y => T + (1 - (y - y0) / (y1 - y0)) * (H - T - B);
    for (const t of [y0, (y0 + y1) / 2, y1]) {
      svg.children.push(h("line", {x1: L, x2: W - R, y1: sy(t).toFixed(1), y2: sy(t).toFixed(1), class: "grid"}));
    }
    for (const x of spec.handovers || []) {
      svg.children.push(h("line", {x1: sx(x).toFixed(1), x2: sx(x).toFixed(1), y1: T, y2: H - B, class: "handover"}));
      svg.children.push(h("text", {x: (sx(x) + 4).toFixed(1), y: T + 10, class: "axis handover-label"}, "new king"));
    }
    for (const p of others) svg.children.push(h("circle", {cx: sx(p.x).toFixed(1), cy: sy(p.y).toFixed(1), r: 2.5, class: "ghost"}));
    if (main.length) {
      const d = main.map((p, i) => (i ? "L" : "M") + sx(p.x).toFixed(1) + " " + sy(p.y).toFixed(1)).join(" ");
      svg.children.push(h("path", {d, class: "line"}));
      main.forEach((p, i) => svg.children.push(h("circle", {cx: sx(p.x).toFixed(1), cy: sy(p.y).toFixed(1), r: i === main.length - 1 ? 4.5 : 3, class: i === main.length - 1 ? "dot last" : "dot"})));
    }
    return svg;
  }
  // The chart with its axis labels as page text, so they stay readable at
  // every width (SVG text would scale with the chart).
  function sparkFigure(spec, caption) {
    const all = spec.main.concat(spec.others || []);
    const ys = all.map(p => p.y), xs = all.map(p => p.x);
    return h("figure", {class: "card chart"},
      h("div", {class: "spark-y"}, h("span", null, "high " + total(Math.max(...ys)))),
      sparkline(spec),
      h("div", {class: "spark-x"}, h("span", null, "low " + total(Math.min(...ys))), h("span", null, "blocks " + block(Math.min(...xs)) + " to " + block(Math.max(...xs)))),
      h("figcaption", {class: "hint"}, caption));
  }
  function historySpec(board) {
    const hist = board.history || {};
    const points = hist.points || {};
    const king = board.king && board.king.hotkey;
    const label = sectionLabel(board);
    // A king series with values; the feed's reigns (VALIDATOR-33 A) carry none
    // and are listed as handovers instead.
    if (Array.isArray(hist.kings) && hist.kings.some(k => isNum(k.value))) {
      const main = [], handovers = [];
      let previous = null;
      hist.kings.forEach((k, i) => {
        const x = [k.receipt_block, k.block, k.epoch].find(isNum);
        if (!isNum(k.value)) return;
        const at = isNum(x) ? x : i;
        if (previous !== null && k.hotkey !== previous) handovers.push(at);
        previous = k.hotkey;
        main.push({x: at, y: k.value, hotkey: k.hotkey});
      });
      return {kind: "kings", main, others: [], handovers, title: "King's " + label + " over released windows"};
    }
    const main = king && points[king] ? points[king].map(p => ({x: p.receipt_block, y: p.value, hotkey: king})) : [];
    const others = [];
    for (const [key, series] of Object.entries(points)) if (key !== king) for (const p of series) others.push({x: p.receipt_block, y: p.value, hotkey: key});
    return {kind: "points", main, others, handovers: [], title: "Current king's " + label + " over released windows, other eligible miners in grey"};
  }

  // ---- Page sections ----
  // A null field is never drawn: its reason stays in the board.v2 JSON. A
  // section with a null field shows one muted line (MORE) instead.
  function anyNull(obj, keys) { return !obj || keys.some(k => obj[k] === null || obj[k] === undefined); }
  function moreLine(show) { return show ? h("p", {class: "more-line"}, MORE) : null; }
  function section(name, attrs, ...kids) { return h("section", Object.assign({"data-section": name}, attrs), ...kids); }

  function boardBanners(board, ctx) {
    const out = [];
    if (board.feed_state && board.feed_state.state === "REFUSED" && board.feed_state.code === "version_closed") {
      out.push(h("div", {class: "notice", role: "status"}, h("strong", null, "Closed to new submissions. "),
        "This is the final board of this version. Its King stays paid until the first crown on the new version."));
    } else if (board.feed_state && board.feed_state.state === "REFUSED") {
      out.push(h("div", {class: "alert", role: "alert"}, h("strong", null, "Newest feed refused (" + words(board.feed_state.code) + "). "),
        "Showing the last accepted version."));
    }
    if (board.phase === "STALE") {
      const age = board.freshness && board.freshness.age_seconds;
      const after = board.freshness && board.freshness.stale_after_seconds;
      const read = board.freshness && board.freshness.basis === "as_of_block" ? "The feed's chain time is " + span(age) + " old" : "The feed was generated " + span(age) + " ago";
      out.push(h("div", {class: "alert", role: "alert"}, h("strong", null, "Stale feed. "),
        isNum(age) ? read + (isNum(after) ? " (stale after " + span(after) + "). " : ". ") : "",
        "Values may be out of date."));
    }
    if (ctx.eraBefore && ctx.eraBefore !== board.era && board.launch) {
      out.push(h("div", {class: "alert alert-era", role: "note"}, h("strong", null, "New exam. "),
        "This board moved to " + board.launch.exam_version_label + " since your last visit. The ladder starts fresh in each exam."));
    } else if (ctx.eraBefore && ctx.eraBefore !== board.era) {
      out.push(h("div", {class: "alert alert-era", role: "note"}, h("strong", null, "New rule era. "),
        "This board moved from rule " + shortDigest(ctx.eraBefore) + " to " + shortDigest(board.era) + " since your last visit. History starts fresh in each era."));
    }
    return out;
  }

  function rulesLine() { return h("p", {class: "rules-line"}, RULES_LINE); }
  // ---- Submission buyback & burn panels (All-Time default, live spot MTM, paid on-chain burns only) ----
  let BURN_SCOPE = "all_time";
  let BURN_VIEW = "systems";
  const burnBoardName = id => NAMES[id] ? NAMES[id] : nameOf(id).replace(/\bAi\b/g, "AI").replace(/\bQdd\b/g, "QDD").replace(/\bTim\b/g, "TIM").replace(/\bCowos\b/g, "CoWoS");
  const validFeeBucket = b => isObject(b) && ["paid_burns", "unique_miners", "tao_burned_rao", "alpha_burned_rao"].every(k => Number.isSafeInteger(b[k]) && b[k] >= 0) && b.unique_miners <= b.paid_burns;
  const validDoorFees = f => isObject(f) && Number.isSafeInteger(f.netuid) && f.netuid >= 1 && typeof f.challenge_id === "string" && typeof f.challenge_version === "string" && validFeeBucket(f.all_time) && validFeeBucket(f.exam);
  const fmtTao = rao => (rao / 1e9).toLocaleString("en-US", {minimumFractionDigits: 3, maximumFractionDigits: 3});
  const fmtTaoShort = rao => (rao / 1e9).toLocaleString("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const fmtAlpha = rao => (rao / 1e9).toLocaleString("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const fmtUsd = (usd, compact) => "$" + (compact && usd >= 100 ? Math.round(usd).toLocaleString("en-US") : usd.toLocaleString("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2}));
  const taoUsdOf = doc => isObject(doc) && isNum(doc.tao_usd) && doc.tao_usd > 0 ? doc.tao_usd : null;

  // ---- Two-System Hardware Design Catalog (AI Chip & CoWoS Cooling + Robotic QDD Actuator & Motor) ----
  const SYSTEM_DEFS = {
    cooling: {
      key: "cooling",
      domId: "sys-cooling",
      num: "01",
      tabLabel: "AI Chip Cooling System",
      eyebrow: "System 01 · AI Chip & CoWoS Cooling Design",
      title: "AI Chip & CoWoS Liquid-Cooling Stack",
      shortTitle: "AI Chip & CoWoS Cooling",
      summary: "Models heat extraction from multi-kilowatt Logic + HBM4 silicon through a bolt-clamped compliant TIM bondline into a two-phase microchannel cold-plate, fed by a rack CDU manifold and a refrigerant impeller pump.",
      diagramLeft: "Physical Stack Cross-Section",
      diagramRight: "PG25 Jet → Cu Pin-Fin → TIM → CoWoS",
      flowLeft: "Where Each Challenge Fits · Typed MoE Port Chain",
      retiredIds: ["ai-chip-cooling", "chiplet-qdeim-thermal-pump-policy", "cowos-pinfin-jet-coldplate", "ai-coldplate-nextstate-twin"],
      cardOrderIds: ["high-speed-centrifugal-refrigerant-impeller", "dripless-quick-disconnect-poppet-cavitation", "ai-coldplate-nextstate-twin", "package-warpage-tim-mechanics", "cowos-pinfin-jet-coldplate", "two-phase-microchannel-boiling-coldplate", "two-phase-vapor-chamber-wick-spreader", "thermo-elastic-wafer-chuck-and-laser-optics", "rack-cdu-manifold-uqd-maldistribution"],
    },
    actuator: {
      key: "actuator",
      domId: "sys-actuator",
      num: "02",
      tabLabel: "Robotic Actuator & Motor System",
      eyebrow: "System 02 · Actuator & Motor System Design",
      title: "Robotic QDD Actuator & Motor Drivetrain",
      shortTitle: "QDD Actuator & Motor",
      summary: "Models a high-torque-density robotic joint from 3-phase inverter excitation through the 8p/24s PM core, 3D potted end-windings, cup strain-wave gearbox, and cantilevered ribbed chassis mount.",
      diagramLeft: "Drivetrain & Structural Load-Path Schematic",
      diagramRight: "Mount ← Stator/EM → Flexspline → Out",
      flowLeft: "Where Each Challenge Fits · Power, Thermal & Wrench Chain",
      retiredIds: ["coupled-actuator-nextstate-twin", "qdd-3d-endwinding-and-ac-slot-eddy", "f08-ribbed-bracket", "strainwave-flexspline-mechanics", "sic-power-inverter-electrothermal-busbar", "electric-motor-magnetics", "qdd-active-notch-thermal-simplex-policy"],
      cardOrderIds: ["sintered-ag-sic-die-attach-delamination", "sic-power-inverter-electrothermal-busbar", "evtol-dclink-film-capacitor-ripple-thermal", "coupled-actuator-nextstate-twin", "electric-motor-magnetics", "qdd-3d-endwinding-and-ac-slot-eddy", "strainwave-flexspline-mechanics", "cycloidal-gear-tooth-elastohydrodynamic-contact", "f08-ribbed-bracket", "bolted-flange-contact-fretting-mechanics", "cross-roller-bearing-tilt-contact", "qdd-active-notch-thermal-simplex-policy"],
    },
  };
  const STAGE_CATALOG = {
    "sintered-ag-sic-die-attach-delamination": {
      sys: "actuator", pin: "[02]", flowPin: "[02] AGD", isTwin: false, short: "Sintered-Ag SiC", spec: "ComponentSpec",
      role: "Stage 2 - Sintered-Ag SiC Die-Attach & Delamination",
      cardDesc: "3D Kelvin-gate PEEC, delamination-barrier FVM & CalculiX C3D10 Anand creep, 3D eigen-taus & POD.",
      fitTitle: "Where it fits - 800V-1200V Sintered-Ag SiC AMB Module",
      fitText: "Couples continuous constitutive Ag/ceramic properties, Kelvin skew, crack barrier & 3D eigen-taus.",
      flowDesc: "3D PEEC & CalculiX C3D10 constriction Rth, G_delam, 3D eigen-taus & Boltzmann peaks.",
      ctxStage: "Stage [02] - Sintered-Ag SiC Die-Attach",
      ctxDesc: "Resolves parallel-die Kelvin-loop skew, porous sintered-Ag crack crowding and CalculiX C3D10 stress.",
    },
    "thermo-elastic-wafer-chuck-and-laser-optics": {
      sys: "cooling", pin: "[04]", flowPin: "[04] CHK", isTwin: false, short: "Wafer Chuck", spec: "ComponentSpec",
      role: "Stage 4 - Thermo-Elastic Wafer Chuck & Laser Optics",
      cardDesc: "3D dual-zone spiral CHT, Knudsen He backside FVM & CalculiX C3D10 optical bow and 3D eigen-taus.",
      fitTitle: "Where it fits - EUV/DUV Electrostatic Chuck & Laser Mirror",
      fitText: "Couples continuous ceramic/coolant constitutive inputs, Knudsen He gap, 3D eigen-taus & wavefront bow.",
      flowDesc: "3D spiral CHT & CalculiX C3D10 Knudsen He conductance, 3D eigen-taus & PV/RMS optical bow.",
      ctxStage: "Stage [04] - Wafer Chuck & Laser Optics",
      ctxDesc: "Resolves Gaussian beam heating, Knudsen He accommodation, dechuck leakage and C3D10 optical bow.",
    },
    "two-phase-vapor-chamber-wick-spreader": {
      sys: "cooling", pin: "[09]", flowPin: "[09] VAP", isTwin: false, short: "Vapor Chamber", spec: "ComponentSpec",
      role: "Stage 9 - Two-Phase Vapor-Chamber Wick Spreader",
      cardDesc: "3D Darcy-Forchheimer bi-porous wick PDE, vapor-core FVM & CalculiX C3D10 pillar bow and 3D eigen-taus.",
      fitTitle: "Where it fits - CoWoS Multi-Chiplet Vapor-Chamber Spreader",
      fitText: "Couples continuous fluid/shell constitutive inputs, Darcy wick dryout, NCG blanketing & 3D eigen-taus.",
      flowDesc: "3D Darcy wick & CalculiX C3D10 capillary utilization, 3D eigen-taus, CHF margin & pillar stress.",
      ctxStage: "Stage [09] - Vapor-Chamber Wick Spreader",
      ctxDesc: "Resolves bi-porous liquid return, Clausius-Clapeyron vapor pressure and sintered pillar stress.",
    },
    "dripless-quick-disconnect-poppet-cavitation": {
      sys: "cooling", pin: "[06]", flowPin: "[06] UQD", isTwin: false, short: "Dripless UQD", spec: "ComponentSpec",
      role: "Stage 6 · Dripless Quick-Disconnect Poppet & Cavitation",
      cardDesc: "3D CalculiX C3D10 & 2D FVM dripless UQD poppet lift, vena-contracta cavitation, seal squeeze and Q-DEIM.",
      fitTitle: "Where it fits · Rack Blind-Mate Dripless UQD Valve",
      fitText: "Couples blind-mate hose bending cocking, annular poppet cavitation, flat-face inclusion and 4-pin Q-DEIM strain.",
      flowDesc: "3D CalculiX C3D10 & 2D FVM UQD pressure drop, cavitation void peak, seal contact & 4-pin Q-DEIM.",
      ctxStage: "Stage [06] · Dripless UQD Poppet & Cavitation",
      ctxDesc: "Resolves 3D CalculiX C3D10 off-axis hose cocking, locking raceway stress, Schnerr-Sauer throat cavitation and 4 Q-DEIM pins.",
    },
    "evtol-dclink-film-capacitor-ripple-thermal": {
      sys: "actuator", pin: "[07]", flowPin: "[07] DCL", isTwin: false, short: "eVTOL DC-Link", spec: "ComponentSpec",
      role: "Stage 7 - eVTOL DC-Link Film Capacitor Ripple & Thermal",
      cardDesc: "3D perforated-busbar Helmholtz, orthotropic FVM & CalculiX C3D10 DC-link hotspot, eigen-taus & delam.",
      fitTitle: "Where it fits - 800V-1150V eVTOL Propulsion DC-Link Bank",
      fitText: "Couples continuous dielectric constitutive inputs, Helmholtz aperture crowding, 3D eigen-taus & delam.",
      flowDesc: "3D Helmholtz & CalculiX C3D10 DC-link ESL/ESR, 3D eigen-taus, schoopage stress & delamination.",
      ctxStage: "Stage [07] - eVTOL DC-Link Film Capacitor",
      ctxDesc: "Couples 16-72 kHz perforated-busbar Helmholtz eddy crowding, 3D electrothermal eigen-taus and C3D10 delam.",
    },
    "high-speed-centrifugal-refrigerant-impeller": {
      sys: "cooling", pin: "[05]", flowPin: "[05] IMP", isTwin: false, short: "Refrigerant Impeller", spec: "ComponentSpec",
      role: "Stage 5 · High-Speed Centrifugal Refrigerant Impeller",
      cardDesc: "3D OpenFOAM & CalculiX 80-120k RPM impeller aero-hydraulics, NPSH cavitation, blade stress, labyrinth seal and Q-DEIM.",
      fitTitle: "Where it fits · CDU Refrigerant Chiller Pump Impeller",
      fitText: "Drives two-phase refrigerant circulation at 80k-120k RPM; couples MRF impeller pressure rise, cavitation margin, centrifugal stress, seal leakage and Q-DEIM.",
      flowDesc: "3D OpenFOAM MRF & CalculiX C3D10 impeller head, NPSH cavitation margin, blade stress, seal leakage & 4-pin Q-DEIM.",
      ctxStage: "Stage [05] · Centrifugal Refrigerant Impeller",
      ctxDesc: "Circulates dense two-phase refrigerant at 80k-120k RPM through the CDU pump loop, coupling cavitation inception, blade stress, labyrinth leakage and 4 casing Q-DEIM pins.",
    },
    "bolted-flange-contact-fretting-mechanics": {
      sys: "actuator", pin: "[08]", flowPin: "[08] FLG", isTwin: false, short: "Bolted Flange", spec: "ComponentSpec",
      role: "Stage 8 · Bolted Flange Contact & Fretting Mechanics",
      cardDesc: "3D CalculiX C3D10 multi-bolt joint prying, flange liftoff gap, micro-slip fretting damping, preload loss and 4-pin Q-DEIM.",
      fitTitle: "Where it fits · Structural Joint & Bolted Flange Interface",
      fitText: "Secures housing sections under wrench and cyclic shear; solves 3D unilateral contact prying, liftoff, Cattaneo-Mindlin fretting loss and Q-DEIM.",
      flowDesc: "3D CalculiX C3D10 bolted flange prying, liftoff gap, micro-slip fretting damping, preload loss & 4-pin Q-DEIM.",
      ctxStage: "Stage [08] · Bolted Flange Contact & Fretting",
      ctxDesc: "Couples 3D CalculiX C3D10 multi-bolt preload, external axial/bending/shear loads, unilateral liftoff, interfacial fretting slip and 4 exterior Q-DEIM strain pins.",
    },
    "sic-power-inverter-electrothermal-busbar": {
      sys: "actuator", pin: "[06]", flowPin: "[06] SIC", isTwin: false, short: "800V SiC Inverter", spec: "ComponentSpec",
      role: "Stage 6 · 800V SiC Power Inverter & Busbar",
      cardDesc: "3D CalculiX 800V SiC 6-die electro-thermals, PEEC laminated-busbar stray inductance, sintered-Ag stress and 4-pin Q-DEIM.",
      fitTitle: "Where it fits · 800V Propulsion Inverter & DC-Link Busbar",
      fitText: "Drives 3-phase propulsion phase legs; couples 3D PEEC laminated-busbar commutation overshoot, altitude Paschen PD, sintered-Ag peel stress, and 4-pin Q-DEIM sensing.",
      flowDesc: "3D CalculiX C3D10 6-die SiC electro-thermals, PEEC busbar stray inductance, sintered-Ag shear & 4-pin Q-DEIM.",
      ctxStage: "Stage [06] · 800V SiC Power Inverter & Busbar",
      ctxDesc: "Supplies high-frequency 800V-1000V PWM phase currents from a laminated DC-link busbar across 6 SiC MOSFET dies on a pin-fin cold-plate with 4 exterior Q-DEIM flange pins.",
    },
    "two-phase-microchannel-boiling-coldplate": {
      sys: "cooling", pin: "[04]", flowPin: "[04] BOIL", isTwin: false, short: "Two-Phase Boiling", spec: "ComponentSpec",
      role: "Stage 4 · Two-Phase Microchannel Boiling Cold-Plate",
      cardDesc: "3D CalculiX conjugate two-phase flow-boiling, CHF vapor-film dryout, Ledinegg maldistribution and 4-pin Q-DEIM sensing.",
      fitTitle: "Where it fits · Multi-kW Evaporator & CHF Dryout Guard",
      fitText: "Couples 3D anisotropic baseplate heat spreading with parallel-channel two-phase boiling, orifice-stabilized Ledinegg flow excursion, and 4 exterior Q-DEIM flange pins.",
      flowDesc: "3D CalculiX C3D10 two-phase microchannel boiling, CHF dryout, Ledinegg maldistribution & 4-pin exterior Q-DEIM.",
      ctxStage: "Stage [04] · Two-Phase Microchannel Boiling Cold-Plate",
      ctxDesc: "Extracts multi-kilowatt asymmetric logic + HBM4 heat via pumped two-phase flow boiling with inlet-orifice Ledinegg stabilization and 4-pin Q-DEIM virtual sensing.",
    },
    "chiplet-qdeim-thermal-pump-policy": {
      sys: "cooling", pin: "[POLICY]", flowPin: "[POLICY]", isTwin: true, short: "Cooling Supervisor", spec: "PolicySpec",
      role: "Rack CDU Pump & Valve Supervisor",
      cardDesc: "Closed-loop policy setting rack CDU pump speed and a 4-sled valve split every 5 s from noisy sled temperatures, header telemetry and a 35 s power forecast.",
      fitTitle: "Where it fits · Rack Cooling Supervisor",
      fitText: "Closes the 5 s supervisory loop over pump speed and four zone valves while the sleds' workloads change.",
      flowDesc: "Closed-loop policy setting rack CDU pump speed and the 4-sled valve split.",
      ctxStage: "Rack Cooling Supervisory Policy",
      ctxDesc: "Sets rack CDU pump speed and the split between four sled valves every 5 s over an 8-minute episode.",
    },
    "rack-cdu-manifold-uqd-maldistribution": {
      sys: "cooling", pin: "[03]", flowPin: "[03] RACK", isTwin: false, short: "Rack CDU Manifold", spec: "ComponentSpec",
      role: "Rack Header & Blind-Mate UQD Network",
      cardDesc: "3D OpenFOAM 8-sled AI-rack supply header predicting branch flow maldistribution, fouled UQD starvation, and NPSHa.",
      fitTitle: "Where it fits · Rack-Scale Coolant Delivery",
      fitText: "Solves 3D tapered rack header static recovery, hydrostatic head, partial blind-mate UQD fouling, and cavitation margin feeding all 8 sled cold-plates.",
      flowDesc: "3D OpenFOAM 8-sled vertical rack supply header, fouled blind-mate UQD maldistribution and NPSHa cavitation margin.",
      ctxStage: "Stage [03] · Rack CDU Header & UQD Network",
      ctxDesc: "Feeds coolant from the rack CDU header across 8 parallel AI sleds through blind-mate UQD couplings under partial clogging and top-of-rack heat skew.",
    },
    "qdd-active-notch-thermal-simplex-policy": {
      sys: "actuator", pin: "[POLICY]", flowPin: "[POLICY]", isTwin: true, short: "QDD Simplex Policy", spec: "PolicySpec",
      role: "1 kHz Active-Notch & Demag Simplex Controller",
      cardDesc: "1 kHz closed-loop d-q current policy damping structural mount resonance while guarding NdFeB magnets against demagnetization.",
      fitTitle: "Where it fits · 1 kHz Embedded Joint Controller",
      fitText: "Runs at 1 kHz with 1 ms transport delay, damping flexible shaft twist and bracket resonance while enforcing the irreversible NdFeB demagnetization Simplex barrier.",
      flowDesc: "1 kHz closed-loop (i_q, i_d) tracking, active structural-notch damping and NdFeB thermal/demag Simplex controller.",
      ctxStage: "1 kHz Closed-Loop Joint Simplex Policy",
      ctxDesc: "Closes the 1 kHz embedded servo loop across the 2-mass harmonic joint, notched mounting bracket, and saturating 48 V PM motor with active i_d flux protection.",
    },
    "cross-roller-bearing-tilt-contact": {
      sys: "actuator", pin: "[05]", flowPin: "[05] BRG", isTwin: false, short: "Cross-Roller Bearing", spec: "ComponentSpec",
      role: "Stage 5 · Output Cross-Roller Bearing",
      cardDesc: "3D CalculiX scalloped 4-bolt housing and sliced Hertzian contact predicting overturning tilt, CTE preload liftoff, and L10 life.",
      fitTitle: "Where it fits · Output Joint Moment Support",
      fitText: "Supports external limb overturning moments between the harmonic flexspline output and scalloped 4-bolt actuator housing under differential Al/Steel CTE thermal preload.",
      flowDesc: "3D CalculiX scalloped 4-bolt housing + ISO-16281 sliced Hertzian crossed-roller tilt, edge truncation and L10 fatigue.",
      ctxStage: "Stage [05] · Output Cross-Roller Bearing",
      ctxDesc: "Couples 3D CalculiX scalloped 4-bolt housing ovalization with sliced nonlinear Hertzian roller contact, differential CTE preload liftoff, and subsurface L10 fatigue life.",
    },
    "ai-coldplate-nextstate-twin": {
      sys: "cooling", pin: "[TWIN]", flowPin: "[TWIN]", isTwin: true, short: "AI Cold-Plate Twin", spec: "StateSpaceSpec",
      role: "Full-Stack Transient Twin",
      cardDesc: "5.0 s full-stack thermal twin inferring chip and coolant temperatures from perimeter diode sensors.",
      fitTitle: "Where it fits · System Integrator",
      fitText: "Evolves the coupled 4-rail package, clamped TIM and split-flow cold-plate over 5.0 s (50 × 0.10 s) from sparse perimeter diode telemetry.",
      flowDesc: "Full-stack 5.0 s transient twin inferring 4-rail die temperatures, leakage and split-flow advection from perimeter diode obs_0.",
      ctxStage: "Full-Stack State-Space Integrator",
      ctxDesc: "Wraps the 4-rail CoWoS package, clamped TIM and split-flow cold-plate in a 50-step (5.0 s) transient state-space loop, inferring unobserved die temperatures and coolant advection from sparse perimeter diode obs_0.",
    },
    "package-warpage-tim-mechanics": {
      sys: "cooling", pin: "[01]", flowPin: "[01] TIM", isTwin: false, short: "Warpage & TIM", spec: "ComponentSpec",
      role: "Die-to-Cold-Plate Interface",
      cardDesc: "Predicts CoWoS silicon bowing, bolt preload, and thermal contact resistance across the bondline.",
      fitTitle: "Where it fits · Bottom Interface Layer",
      fitText: "Sits between CoWoS silicon and Cu baseplate; solves CTE bow, bolt preload and lift-off, feeding contact resistance r_contact to the cold-plate.",
      flowDesc: "Thermo-elastic CoWoS CTE bow, bolt preload and micro-voiding across the die-to-cold-plate bondline.",
      ctxStage: "Stage [01] of 3 · Die-to-Cold-Plate Interface",
      ctxDesc: "Sits at the silicon-to-cooler interface: solves thermo-elastic CoWoS CTE bow, bolt preload compression and bondline micro-voiding, exporting contact thermal resistance tim_contact_out: r_contact (K·m²/W) into CoWoS Pin-Fin Cold-Plate.",
    },
    "cowos-pinfin-jet-coldplate": {
      sys: "cooling", pin: "[02]", flowPin: "[02] CHT", isTwin: false, short: "CoWoS Pin-Fin", spec: "ComponentSpec",
      role: "Micro-Jet Pin-Fin Cooler",
      cardDesc: "Predicts micro-jet coolant pressure drop, thermal resistance, and 2D Logic/HBM4 die hotspots.",
      fitTitle: "Where it fits · Active Heat-Sink Core",
      fitText: "Receives r_contact via die_thermal_in; solves PG25 jet-impingement ΔP, thermal resistance and 21×21 Logic/HBM4 DieTop hotspot modes.",
      flowDesc: "3D top-inlet PG25 micro-jets + staggered Cu pin-fin bank solving ΔP, K/W and 21×21 Logic/HBM4 DieTop POD modes.",
      ctxStage: "Stage [02] of 3 · Micro-Jet Pin-Fin Cooler",
      ctxDesc: "Receives contact thermal resistance r_contact (K·m²/W) from Package Warpage & TIM via die_thermal_in to solve 3D PG25 micro-jet pin-fin CHT (ΔP, K/W) and 21×21 Logic/HBM4 DieTop POD hotspot modes.",
    },
    "coupled-actuator-nextstate-twin": {
      sys: "actuator", pin: "[TWIN]", flowPin: "[TWIN]", isTwin: true, isBanner: true, short: "Actuator Twin", spec: "StateSpaceSpec",
      role: "End-to-End Coupled System Twin",
      cardDesc: "5.0 s full-joint dynamic twin coupling PM motor magnetics, harmonic gearing, and bracket vibration from 5 sensors.",
      fitTitle: "Where it fits · Full-Assembly Transient State-Space Integrator",
      fitText: "Couples the 8p/24s PM actuator, compliant QDD harmonic stage and root-notched ribbed bracket over a 50-step (5.0 s) trajectory, inferring unobserved notch strain, tip acceleration and back-EMF from 5 initial sensors.",
      flowDesc: "End-to-end 5.0 s rollout coupling SPM motor EM-thermal, compliant QDD stage and notched bracket strain/vibration.",
      ctxStage: "Full-Assembly State-Space Integrator",
      ctxDesc: "Integrates Stages [01]–[04] in a 50-step (5.0 s) state-space rollout, coupling 8p/24s PM motor EM-thermal dynamics, compliant QDD harmonic gearing and root-notched bracket vibration from 5 sparse initial sensors.",
    },
    "electric-motor-magnetics": {
      sys: "actuator", pin: "[01]", flowPin: "[01] EM", isTwin: false, short: "Motor", spec: "ComponentSpec",
      role: "Stage 1 · Electromagnetic Core",
      cardDesc: "Predicts 8-pole PM motor torque, 60-angle ripple, and stator core loss under nonlinear saturation.",
      fitTitle: "Where it fits · Airgap Torque & Core Loss",
      fitText: "8-pole / 24-slot PM rotor-stator core generating torque across 60 angles under nonlinear (I_d, I_q) saturation and axial fringing.",
      flowDesc: "2D nonlinear (I_d, I_q) torque/ripple core paired with 3D high-freq AC slot Helmholtz eddy loss and potted overhang modes.",
      ctxStage: "Stage [01] of 5 · Electromagnetic Core",
      ctxDesc: "Forms Stage [01] of the robotic joint: solves 8-pole / 24-slot PM rotor-stator electromagnetic torque, 60-angle ripple and iron core loss under nonlinear (I_d, I_q) saturation, driving the harmonic wave-generator shaft.",
    },
    "cycloidal-gear-tooth-elastohydrodynamic-contact": {
      sys: "actuator", pin: "[07]", flowPin: "[07] CYC", isTwin: false, short: "Cycloidal EHD Contact", spec: "ComponentSpec",
      role: "Stage 7 · Cycloidal Gear Tooth Contact",
      cardDesc: "Predicts cycloid-pin tooth contact pressure, EHD film, flash temperature and subsurface shear.",
      fitTitle: "Where it fits · Cycloidal Reducer Tooth Contact",
      fitText: "Takes drive wrench, bearing tilt and thermal state; bounds tooth contact pressure, film, flash temperature and fatigue.",
      flowDesc: "3D multi-tooth cycloid-pin Signorini contact with starved thermal-EHD film, mixed lubrication and subsurface shear.",
      ctxStage: "Stage [07] · Cycloidal Gear Tooth Contact",
      ctxDesc: "Sits between drive and joint output: multi-tooth cycloid-pin contact, starved thermal-EHD film and subsurface shear.",
    },
    "strainwave-flexspline-mechanics": {
      sys: "actuator", pin: "[03]", flowPin: "[03] GEAR", isTwin: false, short: "Flexspline", spec: "ComponentSpec",
      role: "Stage 3 · Harmonic Gearbox Stage",
      cardDesc: "Predicts harmonic-drive gear cup buckling, tooth-root fatigue, and torsional windup under joint load.",
      fitTitle: "Where it fits · Rotor-to-Joint Torque Reduction",
      fitText: "Driven by rotor wave-generator cam (wavegen_wrench_in); bounds cup shell buckling, Crossland tooth-root fatigue and torsional windup.",
      flowDesc: "Harmonic-drive cup shell buckling, Crossland tooth-root fatigue and torsional windup transmitting 6-axis joint wrench.",
      ctxStage: "Stage [03] of 5 · Harmonic Gearbox Stage",
      ctxDesc: "Sits between the PM rotor shaft (wavegen_wrench_in) and output joint flange: solves cup flexspline shell buckling, Crossland biaxial tooth-root fatigue and torsional windup, exporting reaction loads via flexspline_wrench_out.",
    },
    "f08-ribbed-bracket": {
      sys: "actuator", pin: "[04]", flowPin: "[04] MOUNT", isTwin: false, short: "Ribbed Bracket", spec: "ComponentSpec",
      role: "Stage 4 · Structural Chassis Mount",
      cardDesc: "Predicts cantilevered 3-rib chassis mount stiffness, vibration modes, warping, and notch strain.",
      fitTitle: "Where it fits · Actuator-to-Frame Load Anchor",
      fitText: "Root-notched 3-rib cantilever mount absorbing joint reaction wrenches; solves static stiffness, modal eigenfrequencies, warping and strain gauges.",
      flowDesc: "Root-notched 3-rib cantilever mount static stiffness, modal eigenfrequencies, Vlasov warping and virtual strain gauges.",
      ctxStage: "Stage [04] of 5 · Structural Chassis Mount",
      ctxDesc: "Anchors the QDD actuator housing to the robot frame, absorbing 6-axis joint reaction wrenches (flexspline_wrench_out) across a root-notched 3-rib cantilever mount to bound modal resonance, Vlasov warping and notch strain.",
    },
  };
  function stageMetaOf(id) {
    const key = String(id || "");
    if (!key) return null;
    if (Object.prototype.hasOwnProperty.call(STAGE_CATALOG, key)) return STAGE_CATALOG[key];
    if (key === "ai-chip-cooling") return {sys: "cooling", pin: "[RET]", isTwin: false, short: "AI Chip Cooling", spec: "ComponentSpec", role: "Retired Cooling Board"};
    const d = DETAILS[key];
    const about = d && d.about ? d.about : "";
    if (/coldplate|cooling|cowos|warpage|tim|thermal|chip|hbm|heatsink/i.test(key)) {
      return {sys: "cooling", pin: "[MOD]", flowPin: "[MOD]", isTwin: /twin|nextstate/i.test(key), short: nameOf(key), spec: /twin|nextstate/i.test(key) ? "StateSpaceSpec" : "ComponentSpec",
        role: "Cooling System Challenge", fitTitle: "Where it fits · Cooling Stack Module", fitText: about || "Coupled module in the AI Chip & CoWoS liquid-cooling design program.",
        flowDesc: about || "Coupled module in the AI Chip & CoWoS liquid-cooling stack.", ctxStage: "Cooling Stack Module", ctxDesc: about || "Active challenge in the AI Chip & CoWoS liquid-cooling design program."};
    }
    if (/motor|actuator|qdd|flexspline|gear|bracket|endwinding|stator|rotor|drivetrain/i.test(key)) {
      return {sys: "actuator", pin: "[MOD]", flowPin: "[MOD]", isTwin: /twin|nextstate/i.test(key), short: nameOf(key), spec: /twin|nextstate/i.test(key) ? "StateSpaceSpec" : "ComponentSpec",
        role: "Drivetrain System Challenge", fitTitle: "Where it fits · Actuator Drivetrain Module", fitText: about || "Coupled module in the robotic QDD actuator & motor design program.",
        flowDesc: about || "Coupled module in the robotic QDD actuator & motor drivetrain.", ctxStage: "Actuator Drivetrain Module", ctxDesc: about || "Active challenge in the robotic QDD actuator & motor design program."};
    }
    return null;
  }
  const systemKeyOf = id => { const m = stageMetaOf(id); return m ? m.sys : null; };

  function burnHead(title, secondLabel, asOf, nowSec) {
    const at = utcSeconds(asOf);
    const age = at !== null && isNum(nowSec) ? Math.max(0, Math.floor(nowSec - at)) : null;
    const tab = (key, label) => {
      const on = BURN_SCOPE === key;
      return h("button", {type: "button", class: on ? "burn-tab is-on" : "burn-tab", "data-burn-scope": key, "aria-pressed": on ? "true" : "false"}, label);
    };
    return h("div", {class: "burn-head"},
      h("span", {class: "burn-title"}, title),
      h("div", {class: "burn-meta"},
        h("div", {class: "burn-tabs", role: "group", "aria-label": "Burn window"}, tab("all_time", "All-Time"), tab("exam", secondLabel)),
        h("span", {class: "burn-live"},
          h("span", {class: "burn-dot", "aria-hidden": "true"}),
          h("span", at !== null ? {"data-since": String(at)} : null, age !== null ? "Live · " + span(age) + " ago" : "Live"))));
  }

  function burnStat(label, mainNode, subText) {
    return h("div", {class: "burn-stat"},
      h("dt", null, label),
      h("dd", {class: "burn-val"}, mainNode),
      h("dd", {class: "burn-sub"}, subText));
  }

  function challengeBurnPanel(board, feesDoc, ctx) {
    if (!board || !labelsOf(board).includes("MAINNET") || !isObject(feesDoc)) return null;
    const panel = isObject(feesDoc.panel) ? feesDoc.panel : (isObject(feesDoc.boards) && board.slug ? feesDoc.boards[board.slug] : null);
    if (!isObject(panel) || panel.state !== "ACCEPTED" || !validDoorFees(panel.fees)) return null;
    const f = panel.fees;
    const taoUsd = taoUsdOf(feesDoc);
    const isAll = BURN_SCOPE !== "exam";
    const active = isAll ? f.all_time : f.exam;
    const other = isAll ? f.exam : f.all_time;
    const ver = (board.challenge && board.challenge.version) || f.challenge_version;
    const minersWord = active.unique_miners.toLocaleString("en-US") + (active.unique_miners === 1 ? " miner" : " miners");
    const sub1 = (isAll ? other.paid_burns.toLocaleString("en-US") + " in v" + ver : other.paid_burns.toLocaleString("en-US") + " all-time") + " · " + minersWord;
    const sub2 = isAll ? fmtTao(other.tao_burned_rao) + " τ in Exam " + ver : fmtTao(other.tao_burned_rao) + " τ all-time";
    const usdActive = taoUsd !== null ? (active.tao_burned_rao / 1e9) * taoUsd : null;
    const third = usdActive !== null
      ? burnStat("Bought & Burned", fmtUsd(usdActive, true), fmtAlpha(active.alpha_burned_rao) + " α burned · $" + taoUsd.toFixed(2) + "/τ")
      : burnStat("Alpha Burned", [fmtAlpha(active.alpha_burned_rao), h("span", {class: "burn-unit"}, "α")], "100% Subtensor burn");
    const perSub = "On-chain burns · 2.25 γ ($2.25) or 0.0125 τ" + (taoUsd !== null ? " ($" + (0.0125 * taoUsd).toFixed(2) + ")" : "") + " / try → 100% α burn";
    const rightFoot = Number.isSafeInteger(f.latest_burn_block) && f.latest_burn_block > 0
      ? ["Latest burn: ", h("strong", null, "block " + f.latest_burn_block.toLocaleString("en-US"))]
      : "Subtensor SN" + f.netuid;
    return h("aside", {class: "burn-panel", "aria-label": nameOf(board.challenge.id) + " submission buyback and burn"},
      burnHead(nameOf(board.challenge.id) + " · Buyback & Burn", "Exam " + ver, f.as_of, (ctx || {}).now),
      h("dl", {class: "burn-totals"},
        burnStat("Paid Submissions", active.paid_burns.toLocaleString("en-US"), sub1),
        burnStat("Fee Volume", [fmtTao(active.tao_burned_rao), h("span", {class: "burn-unit"}, "τ")], sub2),
        third),
      h("div", {class: "burn-foot"}, h("span", null, perSub), h("span", null, rightFoot)));
  }

  function subnetBurnPanel(index, boards, feesDoc, ctx) {
    const c = ctx || {};
    if (c.net === "testnet" || !isObject(feesDoc) || !isObject(feesDoc.subnet)) return null;
    const sub = feesDoc.subnet;
    if (!isObject(sub.all_time) || !isObject(sub.exam)) return null;
    const okSum = b => ["paid_burns", "tao_burned_rao", "alpha_burned_rao"].every(k => Number.isSafeInteger(b[k]) && b[k] >= 0);
    if (!okSum(sub.all_time) || !okSum(sub.exam)) return null;
    const taoUsd = taoUsdOf(feesDoc);
    const isAll = BURN_SCOPE !== "exam";
    const active = isAll ? sub.all_time : sub.exam;
    const other = isAll ? sub.exam : sub.all_time;
    const nBoards = Number.isSafeInteger(sub.boards_counted) && sub.boards_counted > 0 ? sub.boards_counted : 0;
    const boardsWord = nBoards ? " · " + nBoards + (nBoards === 1 ? " board" : " boards") : "";
    const sub1 = (isAll ? other.paid_burns.toLocaleString("en-US") + " in current exams" : other.paid_burns.toLocaleString("en-US") + " all-time") + boardsWord;
    const sub2 = isAll ? fmtTao(other.tao_burned_rao) + " τ in current exams" : fmtTao(other.tao_burned_rao) + " τ all-time";
    const usdActive = taoUsd !== null ? (active.tao_burned_rao / 1e9) * taoUsd : null;
    const third = usdActive !== null
      ? burnStat("Bought & Burned", fmtUsd(usdActive, true), fmtAlpha(active.alpha_burned_rao) + " α burned · $" + taoUsd.toFixed(2) + "/τ")
      : burnStat("Alpha Burned", [fmtAlpha(active.alpha_burned_rao), h("span", {class: "burn-unit"}, "α")], "100% Subtensor burn");

    const rowItems = [];
    const seen = new Set();
    const bySlug = isObject(feesDoc.boards) ? feesDoc.boards : {};
    for (const e of (index && index.boards) || []) {
      if (!e.slug || !e.challenge) continue;
      const p = bySlug[e.slug];
      if (!isObject(p) || p.state !== "ACCEPTED" || !validDoorFees(p.fees) || p.fees.netuid !== 116) continue;
      if (seen.has(p.fees.challenge_id)) continue;
      seen.add(p.fees.challenge_id);
      const bk = isAll ? p.fees.all_time : p.fees.exam;
      const ver = e.challenge.version || p.fees.challenge_version;
      rowItems.push({slug: e.slug, live: true, id: p.fees.challenge_id, ver, bk});
    }
    for (const [slug, p] of Object.entries(bySlug)) {
      if (!isObject(p) || p.state !== "ACCEPTED" || !validDoorFees(p.fees) || p.fees.netuid !== 116) continue;
      if (seen.has(p.fees.challenge_id)) continue;
      seen.add(p.fees.challenge_id);
      const bk = isAll ? p.fees.all_time : p.fees.exam;
      rowItems.push({slug, live: false, id: p.fees.challenge_id, ver: p.fees.challenge_version, bk});
    }
    const gPool = isObject(feesDoc.gamma) ? feesDoc.gamma : null;
    const gPoolTao = gPool && Number.isSafeInteger(gPool.tao_burned_rao) && gPool.tao_burned_rao > 0 ? gPool.tao_burned_rao : 0;
    const gPoolAlpha = gPool && Number.isSafeInteger(gPool.alpha_burned_rao) && gPool.alpha_burned_rao > 0 ? gPool.alpha_burned_rao : 0;
    const gPoolSpends = gPool && Number.isSafeInteger(gPool.paid_spends) && gPool.paid_spends > 0 ? gPool.paid_spends : 0;
    if (gPoolTao > 0 || gPoolSpends > 0) {
      rowItems.push({
        slug: "gamma-prepaid-pool",
        live: false,
        isGammaPool: true,
        id: "gamma-prepaid-pool",
        ver: "2.25 γ",
        bk: {paid_burns: gPoolSpends, tao_burned_rao: gPoolTao, alpha_burned_rao: gPoolAlpha},
      });
    }
    rowItems.sort((a, b) => (b.bk.paid_burns - a.bk.paid_burns) || (b.bk.tao_burned_rao - a.bk.tao_burned_rao) || (cardOrder(a.id) - cardOrder(b.id)) || burnBoardName(a.id).localeCompare(burnBoardName(b.id)));
    const hasSysRows = rowItems.some(r => systemKeyOf(r.id) !== null);
    const showSysSummary = hasSysRows && BURN_VIEW !== "boards";
    const boardRows = rowItems.map(r => h("tr", null,
      h("td", {class: "burn-cname"},
        r.isGammaPool ? "Gamma Prepaid Pool" : (r.live ? h("a", {href: boardHref(r.slug)}, burnBoardName(r.id)) : burnBoardName(r.id)),
        " ",
        h("span", {class: "burn-ver"}, r.isGammaPool ? "2.25 γ ($2.25)" : ("v" + r.ver + (r.live ? "" : " · retired")))),
      h("td", {class: "num"}, r.bk.paid_burns.toLocaleString("en-US")),
      h("td", {class: "num"}, fmtTao(r.bk.tao_burned_rao) + " τ"),
      h("td", {class: "num"}, taoUsd !== null ? fmtUsd((r.bk.tao_burned_rao / 1e9) * taoUsd, false) : fmtAlpha(r.bk.alpha_burned_rao) + " α")));

    const sysRows = [];
    if (showSysSummary) {
      const curSys = c.sys === "actuator" ? "actuator" : "cooling";
      const buckets = [
        {key: "cooling", href: "#/cooling", pin: "01", label: SYSTEM_DEFS.cooling.shortTitle, subs: 0, tao: 0, alpha: 0, liveN: 0, retN: 0},
        {key: "actuator", href: "#/actuator", pin: "02", label: SYSTEM_DEFS.actuator.shortTitle, subs: 0, tao: 0, alpha: 0, liveN: 0, retN: 0},
        {key: "gamma", href: "#/mine", pin: "γ", label: "Gamma Prepaid Pool", subs: 0, tao: 0, alpha: 0, liveN: 0, retN: 0, customMeta: "2.25 γ ($2.25)"},
        {key: "other", href: "#/", pin: "++", label: "Additional Boards", subs: 0, tao: 0, alpha: 0, liveN: 0, retN: 0},
      ];
      const byKey = Object.fromEntries(buckets.map(b => [b.key, b]));
      for (const r of rowItems) {
        const b = byKey[r.isGammaPool ? "gamma" : (systemKeyOf(r.id) || "other")];
        b.subs += r.bk.paid_burns;
        b.tao += r.bk.tao_burned_rao;
        b.alpha += r.bk.alpha_burned_rao;
        if (r.live) b.liveN += 1;
        else if (!r.isGammaPool && r.bk.paid_burns > 0) b.retN += 1;
      }
      for (const b of buckets) {
        if (!b.liveN && !b.subs && !b.tao) continue;
        const countMeta = b.customMeta || (b.liveN + " live" + (b.retN ? " + " + b.retN + " ret" : ""));
        const isCurrent = b.key === curSys;
        sysRows.push(h("tr", {class: isCurrent ? "is-sys-on" : null},
          h("td", {class: "burn-cname"},
            h("a", {class: "burn-sys-link", href: b.href},
              h("span", {class: isCurrent ? "burn-sys-pin is-red" : "burn-sys-pin"}, b.pin),
              b.label),
            " ",
            h("span", {class: "burn-ver"}, countMeta)),
          h("td", {class: "num"}, b.subs.toLocaleString("en-US")),
          h("td", {class: "num"}, fmtTao(b.tao) + " τ"),
          h("td", {class: "num"}, taoUsd !== null ? fmtUsd((b.tao / 1e9) * taoUsd, false) : fmtAlpha(b.alpha) + " α")));
      }
    }
    const rows = showSysSummary ? sysRows : boardRows;
    const vtab = (mode, label) => {
      const on = (showSysSummary ? "systems" : "boards") === mode;
      return h("button", {type: "button", class: on ? "burn-vtab is-on" : "burn-vtab", "data-burn-view": mode, "aria-pressed": on ? "true" : "false"}, label);
    };
    const firstColHead = hasSysRows
      ? h("span", {class: "burn-vtabs", role: "group", "aria-label": "Breakdown mode"},
          vtab("systems", "By System"),
          vtab("boards", "All " + rowItems.length + " Boards"))
      : "Challenge";

    const rightFoot = Number.isSafeInteger(sub.latest_burn_block) && sub.latest_burn_block > 0
      ? ["Latest burn: ", h("strong", null, "block " + sub.latest_burn_block.toLocaleString("en-US"))]
      : "Subtensor SN116";
    return h("aside", {class: "burn-panel", "aria-label": "Subnet 116 submission buyback and burn"},
      burnHead("SN116 Buyback & Burn", "Current Exams", sub.as_of, c.now),
      h("dl", {class: "burn-totals"},
        burnStat("Paid Submissions", active.paid_burns.toLocaleString("en-US"), sub1),
        burnStat("Fee Volume", [fmtTao(active.tao_burned_rao), h("span", {class: "burn-unit"}, "τ")], sub2),
        third),
      rows.length ? h("div", {class: "burn-table-wrap"}, h("table", {class: "burn-table"},
        h("thead", null, h("tr", null, h("th", null, firstColHead), h("th", {class: "num"}, "Subs"), h("th", {class: "num"}, "Fee (τ)"), h("th", {class: "num"}, taoUsd !== null ? "USD Burned" : "Alpha Burned"))),
        h("tbody", null, rows))) : null,
      h("div", {class: "burn-foot"}, h("span", null, "On-chain burns · 2.25 γ ($2.25) or 0.0125 τ fee → 100% α buyback & burn"), h("span", null, rightFoot)));
  }

  // `inTarget`: the target panel carries the page's one rules line instead.
  function boardHead(board, inTarget, ctx) {
    const c = ctx || {};
    const phase = PHASES[board.phase] || [words(board.phase), ""];
    const ok = rulesOk(board);
    const burn = challengeBurnPanel(board, c.fees, c);
    const isMainnetLaunch = Boolean(board.launch && labelsOf(board).includes("MAINNET"));
    const meta = isMainnetLaunch && board.challenge ? stageMetaOf(board.challenge.id) : null;
    const sysDef = meta ? SYSTEM_DEFS[meta.sys] : null;
    const left = h("div", {class: "board-head-main"},
      h("nav", {class: "crumbs", "aria-label": "Breadcrumb"},
        h("a", {href: "#/"}, "Boards"),
        sysDef ? [h("span", {"aria-hidden": "true"}, "/"), h("a", {href: meta.sys === "actuator" ? "#/actuator" : "#/cooling"}, sysDef.tabLabel)] : null,
        h("span", {"aria-hidden": "true"}, "/"),
        h("span", {"aria-current": "page"}, nameOf(board.challenge.id))),
      h("h1", null, nameOf(board.challenge.id)),
      h("div", {class: "chips"},
        chip(phase[0], phase[1]),
        meta ? chip(meta.pin + " " + meta.role, meta.isTwin ? "chip-sys-red" : "chip-label") : null,
        board.device_class && classChipShown(c.classes) ? chip(board.device_class, "chip-plain") : null,
        board.launch ? chip(examName(board), "chip-plain") : chip("Era " + shortDigest(board.era), "chip-plain"),
        ok && board.challenge.rule ? chip("Rule " + board.challenge.rule, "chip-plain") : null,
        chip("Version " + board.challenge.version + (meta && meta.spec ? " · " + meta.spec : ""), "chip-plain")),
      // The one place rule text would go while the rules card is not OK.
      ok || inTarget ? null : rulesLine());
    return burn ? h("header", {class: "board-head board-head-with-burn"}, left, burn) : h("header", {class: "board-head"}, left.children);
  }

  function systemContextBar(board, ctx) {
    if (!board || !board.launch || !board.challenge || !labelsOf(board).includes("MAINNET")) return null;
    const cid = board.challenge.id;
    const meta = stageMetaOf(cid);
    if (!meta || !SYSTEM_DEFS[meta.sys]) return null;
    const sysDef = SYSTEM_DEFS[meta.sys];
    const c = ctx || {};
    const slugById = {};
    for (const e of (c.index && c.index.boards) || []) {
      if (e.slug && e.challenge && e.challenge.id) slugById[e.challenge.id] = e.slug;
    }
    const nodeFor = (id, fallbackLabel) => {
      const m = stageMetaOf(id);
      const text = (m ? m.pin + " " + m.short : fallbackLabel);
      if (id === cid) return h("span", {class: "ctx-node is-here", "aria-current": "step"}, text);
      const slug = slugById[id];
      return slug
        ? h("a", {class: "ctx-node", href: boardHref(slug)}, text + " ↗")
        : h("a", {class: "ctx-node", href: "#/"}, text + " ↗");
    };
    const arr = label => h("span", {class: "ctx-arr", "aria-hidden": "true"}, label ? "── " + label + " ──▶" : "──▶");
    const waveACooling = Boolean(slugById["high-speed-centrifugal-refrigerant-impeller"] || cid === "high-speed-centrifugal-refrigerant-impeller");
    const coolingChain = [nodeFor("package-warpage-tim-mechanics", "[01] Warpage & TIM")];
    if (slugById["cowos-pinfin-jet-coldplate"] || cid === "cowos-pinfin-jet-coldplate") {
      coolingChain.push(arr("r_contact"), nodeFor("cowos-pinfin-jet-coldplate", "[02] CoWoS Pin-Fin"));
    }
    if (slugById["ai-coldplate-nextstate-twin"] || cid === "ai-coldplate-nextstate-twin" || !waveACooling) {
      coolingChain.push(arr(""), nodeFor("ai-coldplate-nextstate-twin", "[TWIN] AI Cold-Plate Twin"));
    }
    if (waveACooling) {
      coolingChain.push(arr(""), nodeFor("high-speed-centrifugal-refrigerant-impeller", "[05] Refrigerant Impeller"));
    }
    const actuatorChain = [];
    // closed challenges appear in the chain only while the page still has a board for them;
    // the chain starts at the first stage that is present, with no separator before it
    for (const [id, label, sep] of [
      ["electric-motor-magnetics", "[01] Motor", null],
      ["qdd-3d-endwinding-and-ac-slot-eddy", "[02] 3D End-Winding", h("span", {class: "ctx-arr", "aria-hidden": "true"}, "+")],
      ["strainwave-flexspline-mechanics", "[03] Flexspline", arr("")],
      ["f08-ribbed-bracket", "[04] Ribbed Bracket", arr("wrench")],
      ["coupled-actuator-nextstate-twin", "[TWIN] Actuator Twin", arr("")],
      ["bolted-flange-contact-fretting-mechanics", "[08] Bolted Flange", arr("")],
    ]) {
      if (slugById[id] || cid === id) actuatorChain.push(...(actuatorChain.length && sep ? [sep] : []), nodeFor(id, label));
    }
    const chain = meta.sys === "cooling" ? coolingChain : actuatorChain;
    if (!Object.prototype.hasOwnProperty.call(STAGE_CATALOG, cid)) {
      chain.push(arr(""), h("span", {class: "ctx-node is-here", "aria-current": "step"}, meta.pin + " " + nameOf(cid)));
    }
    return h("section", {class: "ctx-bar", "aria-label": "System position and coupled ports"},
      h("div", {class: "ctx-copy"},
        h("p", {class: "eyebrow ctx-kicker"}, "System " + sysDef.num + " · " + sysDef.title + " · " + meta.ctxStage),
        h("p", {class: "ctx-desc"}, meta.ctxDesc),
        h("p", {class: "ctx-gates"}, "Mandatory v3 exam gates: smooth pure-JAX build from scratch · physical conservation laws · out-of-distribution transfer · calibrated uncertainty · runtime speed limits")),
      h("nav", {class: "ctx-chain", "aria-label": sysDef.shortTitle + " coupled pipeline"}, chain));
  }

  function heroPre(board, ctx) {
    const lag = board.next_release && board.next_release.lag;
    const ok = rulesOk(board) && lag && isNum(lag.hours);
    const when = timingOf(board.next_release, ctx, !!board.as_of_block) || timingOf(board.next_round, ctx);
    return h("section", {class: "hero", "aria-labelledby": "hero-title"},
      eyebrow("First release"),
      h("h2", {id: "hero-title"}, ok ? "First scores publish about " + Math.round(lag.hours) + " h after the first round" : "First scores publish after the first round is released"),
      h("p", {class: "lede"}, "No window of this rule era has been released yet, so no score is shown.",
        rotationText(board) ? " " + rotationText(board) + "." : ""),
      when ? h("div", {class: "hero-count"}, when) : null,
      h("div", {class: "chips hero-labels"}, labelsOf(board).map(l => chip(l, l === "FIXTURE" ? "chip-warn" : "chip-label"))),
      h("div", {class: "actions"}, h("a", {class: "btn btn-primary", href: "#/mine"}, "How to mine"), h("a", {class: "btn", href: LINKS.launchpad}, "Launchpad docs")));
  }

  // The round period is a rule statement: shown only from a matching rules card
  // (the Test Lead, 2026-10-12; the card is the single source of public rules).
  function rotationText(board) {
    const r = board.rotation;
    return rulesOk(board) && r && isNum(r.blocks) ? "Rounds rotate every " + r.blocks.toLocaleString("en-US") + " blocks, about " + r.hours + " h" : null;
  }

  // What is scored: each section's name, sense and unit, as the feed states them.
  const SENSES = {lower_is_better: "lower is better", higher_is_better: "higher is better"};
  function scoredBlock(board) {
    const rows = (board.sections || []).map(s => h("li", {class: "scored-row"},
      h("span", {class: "scored-name"}, s.display || words(s.name)),
      h("span", {class: "scored-sense"}, s.name === "gates" ? "pass or fail" : [SENSES[s.sense], s.unit].filter(Boolean).join(" · "))));
    if (!rows.length) return null;
    return section("scored", {class: "block", "aria-labelledby": "scored-title"},
      h("div", {class: "block-head"}, h("h2", {id: "scored-title"}, "What is scored")),
      h("ul", {class: "scored"}, rows),
      rulesOk(board) ? h("p", {class: "hint"}, "A failed safety gate is never offset by a better score on another section.") : null);
  }

  // The king card's fields. Crowning and the next halving are given in UTC
  // (the feed's ledger clock) or, in an older shape, as an epoch: either fills
  // them. The coldkey and reward eligibility are drawn when present.
  const KING_FIELDS = ["uid", "value", "margin", "share_now", "next_halving_epoch", "since_block", "since_utc", "crowned_epoch", "defences"];
  const KING_EITHER = {crowned_epoch: "crowned_utc", next_halving_epoch: "next_halving_utc"};
  function kingMissing(k) {
    if (!k) return true;
    return KING_FIELDS.some(key => {
      if (key === "next_halving_epoch" && k.share_now === 0) return false; // not paid now: no halving
      const other = KING_EITHER[key];
      return (k[key] === null || k[key] === undefined) && (!other || k[other] === null || k[other] === undefined);
    });
  }
  function until(at, ctx) {
    return h("span", {class: "count-value", "data-until": at, "aria-live": "off"}, countdown(at - ctx.now));
  }
  function kingCard(board, ctx) {
    const k = board.king;
    const top = h("div", {class: "card-top"}, crown(), h("h2", {id: "king-title", class: "card-title"}, "King"),
      k && isNum(k.uid) ? chip("UID " + k.uid, "chip-plain") : null,
      k && k.challenger_state ? chip(words(k.challenger_state), "chip-muted") : null);
    if (!k) return section("king", {class: "card king", "aria-labelledby": "king-title"}, top, board.launch ? h("p", {class: "hint"}, "No king yet") : moreLine(true));
    const digits = places([k.value, k.margin]);
    const since = utcSeconds(k.since_utc);
    const crowned = utcSeconds(k.crowned_utc);
    const halving = utcSeconds(k.next_halving_utc);
    const stats = [
      isNum(k.margin) ? stat("Margin over runner-up", signed(k.margin, digits), k.runner_up ? "runner-up " + shortKey(k.runner_up) : null) : null,
      isNum(k.share_now) ? stat("Share now", fmt(k.share_now), "from the validator's reward clock") : null,
      halving !== null ? stat("Next halving", until(halving, ctx), utc(halving))
        : isNum(k.next_halving_epoch) ? stat("Next halving", "epoch " + k.next_halving_epoch) : null,
      since !== null ? stat("Held for", span(ctx.now - since), "since " + utc(since)) : null,
      since === null && isNum(k.since_block) ? stat("Held since", "block " + block(k.since_block)) : null,
      crowned !== null ? stat("Crowned", utc(crowned)) : isNum(k.crowned_epoch) ? stat("Crowned", "epoch " + k.crowned_epoch) : null,
      isNum(k.defences) ? stat("Defences", String(k.defences), "finals survived") : null,
      typeof k.eligible === "boolean" ? stat("Reward", k.eligible ? "eligible" : "not eligible", k.eligibility_reason ? words(k.eligibility_reason) : null) : null,
      k.coldkey ? stat("Coldkey", h("span", {class: "key", title: k.coldkey}, shortKey(k.coldkey))) : null,
    ].filter(Boolean);
    return section("king", {class: "card king", "aria-labelledby": "king-title"}, top,
      h("p", {class: "king-key"}, hotkey(k.hotkey, {copy: true, href: minerHref(board.slug, k.hotkey)})),
      isNum(k.value) ? h("div", {class: "metric"}, h("span", {class: "metric-value"}, total(k.value)), h("span", {class: "metric-label"}, sectionLabel(board))) : null,
      stats.length ? h("dl", {class: "stats"}, stats) : null,
      moreLine(!board.launch && kingMissing(k)));
  }

  // The target's margins, noise guard, kind, registered score and gate list
  // are rule statements (the Test Lead, #1144): drawn only while the rules
  // card is OK, though board.v2 keeps them. Otherwise the panel shows the
  // king's score and gate results from the feed and the page's one rules line.
  const TARGET_FIELDS = ["value", "posted_margin", "noise_guard"];
  const POSTED = "posted by the validator";
  function percent(v) { return isNum(v) ? (v * 100).toFixed(2) + "%" : null; }
  function guardText(g) {
    if (g === null || g === undefined) return null;
    if (typeof g !== "object") return plain(g);
    const parts = [["alpha", "alpha"], ["n_min", "n_min"], ["n_boot", "n_boot"], ["important_min", "important_min"]]
      .filter(([key]) => isNum(g[key])).map(([key, name]) => name + " " + g[key].toLocaleString("en-US"));
    return parts.length ? parts.join(", ") : null;
  }
  function targetCard(board) {
    const t = board.target_to_beat || {};
    const ok = rulesOk(board);
    const k = board.king;
    const kingGates = k && k.gates ? Object.entries(k.gates) : [];
    const kingPart = [
      k && isNum(k.value) ? h("div", {class: "metric"}, h("span", {class: "metric-value"}, total(k.value)), h("span", {class: "metric-label"}, "king's " + sectionLabel(board))) : null,
      kingGates.length ? h("p", {class: "hint"}, "King's gates: " + kingGates.map(([name, v]) => words(name) + " " + String(v).toLowerCase()).join(", ") + ".") : null,
    ];
    if (!ok) {
      return section("target", {class: "card target", "aria-labelledby": "target-title"},
        h("div", {class: "card-top"}, h("h2", {id: "target-title", class: "card-title"}, "Target to beat")),
        kingPart, rulesLine(), moreLine(anyNull(t, TARGET_FIELDS)));
    }
    const margin = (v, what) => (isNum(v) ? what + ", " + percent(v) + ", " + POSTED : POSTED);
    const bars = [
      ["Posted margin", plain(t.posted_margin), margin(t.posted_margin, "relative, final")],
      isNum(t.screening_margin) ? ["Screening margin", plain(t.screening_margin), margin(t.screening_margin, "relative, screening entry")] : null,
      ["Noise guard", guardText(t.noise_guard), typeof t.noise_guard === "object" ? "the final comparison, " + POSTED : POSTED],
    ].filter(row => row && row[1] !== null)
      .map(([name, value, note]) => h("li", {class: "bar-row"}, h("span", {class: "bar-name"}, name), h("span", {class: "bar-value"}, value), h("span", {class: "bar-note"}, note)));
    const value = plain(t.value);
    const score = t.registered_score;
    const gates = Array.isArray(t.gates) ? t.gates : [];
    return section("target", {class: "card target", "aria-labelledby": "target-title"},
      h("div", {class: "card-top"}, h("h2", {id: "target-title", class: "card-title"}, "Target to beat"),
        t.kind ? chip(words(t.kind), "chip-plain") : null),
      value !== null ? h("div", {class: "metric"}, h("span", {class: "metric-value"}, value), h("span", {class: "metric-label"}, sectionLabel(board))) : kingPart[0],
      kingPart[1],
      bars.length ? h("ul", {class: "bars", "aria-label": "Both bars"}, bars) : null,
      score && score.decision ? h("p", {class: "hint"}, "Registered score: " + score.decision + (score.registry_sha256 ? ", registry " + shortDigest(score.registry_sha256) : "") + ".") : null,
      gates.length ? h("p", {class: "hint"}, "Gates: " + gates.map(words).join(", ") + ".") : null,
      h("p", {class: "hint"}, "Two bars, the posted margin and the noise guard, as the Validator's rules card sets them."),
      moreLine(anyNull(t, TARGET_FIELDS)));
  }

  // `estimate`: the time is the feed's block estimated at the nominal block time.
  function timingOf(part, ctx, estimate) {
    if (!part) return null;
    const at = utcSeconds(part.next_utc);
    if (at !== null) {
      const where = isNum(part.next_block) ? "block " + block(part.next_block) + ", " : "";
      return h("span", {class: "count"}, until(at, ctx),
        h("span", {class: "count-note"}, where + (estimate ? "about " + utc(at) + " at 12 s per block" : utc(at))));
    }
    if (isNum(part.next_block)) return h("span", {class: "count"}, h("span", {class: "count-value"}, "block " + block(part.next_block)));
    return null;
  }
  const RELEASE_FIELDS = ["next_utc", "next_block", "lag"];
  function timingCard(board, ctx) {
    const round = board.next_round || {}, release = board.next_release || {};
    const ok = rulesOk(board);
    const every = ok && round.every ? h("p", {class: "hint"}, "Every " + round.every.blocks.toLocaleString("en-US") + " blocks (about " + round.every.hours + " h)")
      : rotationText(board) ? h("p", {class: "hint"}, rotationText(board) + ".") : null;
    const lag = ok && release.lag ? "Release lag " + release.lag.blocks.toLocaleString("en-US") + " blocks (about " + Math.round(release.lag.hours) + " h)." : "";
    const roundWhen = timingOf(round, ctx);
    return section("timing", {class: "timing-block", "aria-label": "Next round and release"},
      h("div", {class: "timing"},
        roundWhen || every ? h("div", {class: "card tick"}, eyebrow("Next round"), roundWhen, every) : null,
        h("div", {class: "card tick"}, eyebrow("Next release"), timingOf(release, ctx, !!board.as_of_block),
          h("p", {class: "hint"}, release.released_windows + " released window" + (release.released_windows === 1 ? "" : "s") + " in this era. " + lag))),
      moreLine(anyNull(round, ["next_utc", "next_block"]) || (anyNull(round, ["every"]) && anyNull(board, ["rotation"])) || anyNull(release, RELEASE_FIELDS)));
  }

  function leaderboard(board) {
    const lb = board.eligible_leaderboard;
    const label = sectionLabel(board);
    const king = board.king && board.king.hotkey;
    const parts = [];
    const coldkeys = Array.isArray(lb.coldkeys);
    const sealed = coldkeys && !isNum(lb.grain_pct) && (lb.coldkeys.some(r => r.status === "SEALED_UNTIL_GRAIN")
      || lb.reasons && lb.reasons.grain_pct === "grain_human_input");
    const notes = coldkeys ? [] : [board.launch && Array.isArray(board.launch.crown_changes)
      ? "Ranked by the board's order: the king first, then by exact score. Scores are shown " + totalsRounding(board) + ", so equal shown scores can hold different ranks."
      : "Ranked by " + label + "."];
    if (rulesOk(board) && lb.release_lag && isNum(lb.release_lag.hours)) notes.push("Scores publish about " + Math.round(lb.release_lag.hours) + " h after a window.");
    if (rulesOk(board) && isNum(lb.grain_pct)) notes.push("Grain " + fmt(lb.grain_pct) + "%.");
    if (board.launch && king && Array.isArray(lb.entries) && lb.entries.length && !lb.entries.some(r => r.hotkey === king))
      notes.push("The king's total is the validator's rebuild of his model, shown above.");
    if (notes.length) parts.push(h("p", {class: "hint"}, notes.join(" ")));
    if (sealed) parts.push(h("p", {class: "hint grain-sealed"}, SEALED_GRAIN));
    if (Array.isArray(lb.coldkeys) && lb.coldkeys.length) {
      const rows = lb.coldkeys.map(r => {
        const status = LADDER[r.status] || [words(r.status), "chip-muted"];
        const hasKing = r.hotkeys.includes(king);
        return h("tr", {"data-find": [r.coldkey].concat(r.hotkeys).join(" ").toLowerCase(), class: hasKing ? "is-king" : null},
          h("td", {class: "num rank"}, r.status !== "SEALED_UNTIL_GRAIN" && isNum(r.rank) ? r.rank : ""),
          h("td", null, h("span", {class: "key", title: r.coldkey}, shortKey(r.coldkey)), hasKing ? h("span", {class: "crown-tag"}, "king") : null),
          h("td", {class: "num"}, r.status !== "SEALED_UNTIL_GRAIN" && isNum(r.displayed_score) ? total(r.displayed_score) : ""),
          h("td", null, chip(status[0], status[1])),
          h("td", {class: "opt"}, h("details", {class: "hotkeys"}, h("summary", null, r.hotkeys.length + " hotkey" + (r.hotkeys.length === 1 ? "" : "s")),
            h("ul", null, r.hotkeys.map(k => h("li", null, h("a", {href: minerHref(board.slug, k), class: "key", title: k}, shortKey(k)), k === king ? h("span", {class: "crown-tag"}, "king") : null))))));
      });
      parts.push(finder("ladder queue-rows"), table(ELIGIBLE + ", per coldkey",
        [["Rank", "num"], ["Coldkey"], ["Displayed", "num"], ["Status"], ["Hotkeys", "opt"]], rows, {id: "ladder"}));
      parts.push(h("p", {class: "hint"}, "One pooled displayed score per coldkey; its hotkeys are listed for information."));
    } else if (!coldkeys && lb.entries.length) {
      const tied = r => lb.entries.filter(e => e.rank === r.rank).length > 1;
      const rows = lb.entries.map(r => h("tr", {"data-find": String(r.hotkey).toLowerCase(), class: r.is_king ? "is-king" : null},
        h("td", {class: "num rank"}, board.launch && tied(r) ? "=" + r.rank : r.rank),
        h("td", null, h("a", {href: minerHref(board.slug, r.hotkey), class: "key", title: r.hotkey}, shortKey(r.hotkey)), r.is_king ? h("span", {class: "crown-tag"}, "king") : null,
          isNum(r.uid) ? h("span", {class: "uid"}, "UID " + r.uid) : null),
        h("td", {class: "num"}, isNum(r.screening_value) ? total(r.screening_value) : ""),
        board.launch ? h("td", {class: "bar-col opt"}, isNum(r.screening_value) ? miniBar(r.screening_value) : null) : h("td", {class: "num opt"}, isNum(r.best_at_block) ? block(r.best_at_block) : ""),
        h("td", {class: "opt"}, r.challenger_state ? chip(words(r.challenger_state), "chip-muted") : "")));
      parts.push(finder("ladder queue-rows"), table(board.launch ? lb.label : (lb.label || ELIGIBLE) + ", per hotkey", [["Rank", "num"], ["Hotkey"], [sectionShort(board), "num"], board.launch ? ["", "bar-col opt"] : ["Best at block", "num opt"], [board.launch ? "Latest result" : "Challenge", "opt"]].filter(Boolean), rows, {id: "ladder"}));
    } else {
      parts.push(h("p", {class: "empty"}, "No eligible entries in this release yet."));
    }
    return section("leaderboard", {class: "block", "aria-labelledby": "lb-title"},
      h("div", {class: "block-head"}, h("h2", {id: "lb-title"}, lb.label || ELIGIBLE)),
      parts);
  }
  // A row's lowercased find text matches a query; a full hotkey also finds its queue row (first 4 + "…" + last 4).
  function finds(find, query) {
    return !query || find.includes(query) || (query.length > 12 && find === query.slice(0, 4) + "…" + query.slice(-4));
  }
  // Queue rows show QUEUE_PAGE at a time; a find shows its matches from every page.
  const QUEUE_PAGE = 50;
  const rowShown = (page, at, find, query) => query ? finds(find, query) : page === null || page === at;
  const pagerText = (at, total, found) => found !== null ? found + " found of " + total : "Rows " + (at * QUEUE_PAGE + 1) + "–" + Math.min(total, (at + 1) * QUEUE_PAGE) + " of " + total;
  function showRows(table, query) {
    const at = +table.getAttribute("data-at"), rows = table.querySelectorAll("tbody tr"), pager = document.getElementById(table.id + "-pager");
    let found = 0;
    table.setAttribute("data-query", query);
    rows.forEach((row, i) => { if (!(row.hidden = !rowShown(pager ? Math.floor(i / QUEUE_PAGE) : null, at, row.getAttribute("data-find") || "", query))) found++; });
    if (!pager) return;
    const [back, label, next] = pager.children;
    label.textContent = pagerText(at, rows.length, query ? found : null);
    back.disabled = !!query || !at;
    next.disabled = !!query || (at + 1) * QUEUE_PAGE >= rows.length;
  }
  // One box filters every listed table (the ladder and the door's queue rows); its id is the first one's.
  function finder(targets) {
    const id = "find-" + targets.split(" ")[0];
    return h("div", {class: "finder"},
      h("label", {for: id, class: "sr-only"}, "Find a hotkey or coldkey"),
      h("input", {id, type: "search", placeholder: "Find a hotkey or coldkey", autocomplete: "off", spellcheck: "false", "data-filter": targets}));
  }

  function historyBlock(board) {
    const spec = historySpec(board);
    const label = sectionLabel(board);
    const has = spec.main.length || spec.others.length;
    const caption = spec.kind === "kings"
      ? "The king's " + label + " at each released window. A dashed line marks a new king."
      : "Each point is a released, scored submission in this era. The line is the current king's; grey points are other eligible miners.";
    const rows = spec.main.map(p => h("tr", null, h("td", {class: "num"}, block(p.x)), h("td", {class: "key"}, shortKey(p.hotkey)), h("td", {class: "num"}, total(p.y))));
    return section("history", {class: "block", "aria-labelledby": "hist-title"},
      h("div", {class: "block-head"}, h("h2", {id: "hist-title"}, "History"), chip("Era " + shortDigest(board.history && board.history.era), "chip-plain")),
      has ? sparkFigure(spec, caption) : h("p", {class: "empty"}, "No released windows in this rule era yet. Each rule digest is its own era; history never crosses eras."),
      rows.length ? h("details", {class: "more"}, h("summary", null, "Show the line as a table"),
        table("King history values", [["Block", "num"], ["Hotkey"], [label, "num"]], rows)) : null,
      handoverTable(board));
  }
  // Each change of king, newest first, from the validator's winner ledger. A
  // hotkey the feed does not name stays blank.
  function handoverTable(board) {
    const list = board.history && Array.isArray(board.history.handovers) ? board.history.handovers.slice().reverse() : [];
    const key = k => (k ? h("a", {href: minerHref(board.slug, k), class: "key", title: k}, shortKey(k)) : "");
    const rows = list.map(x => h("tr", null,
      h("td", null, x.utc ? utc(utcSeconds(x.utc)) : ""),
      h("td", null, key(x.to_hotkey)),
      h("td", {class: "opt"}, key(x.from_hotkey)),
      h("td", {class: "opt"}, x.kind ? words(x.kind) : ""),
      h("td", null, typeof x.eligible === "boolean" ? (x.eligible ? "eligible" : "not eligible") + (x.eligibility_reason ? ": " + words(x.eligibility_reason) : "") : "")));
    if (!rows.length) return null;
    return h("div", {class: "handovers"}, h("h3", null, "Handovers"),
      table("Handovers, newest first", [["When (UTC)"], ["New king"], ["Previous", "opt"], ["Kind", "opt"], ["Reward"]], rows));
  }

  const ENTRY_FIELDS = ["trigger_bar", "king_screening_display", "coldkeys"];
  function championshipBlock(board) {
    const c = board.championship || {};
    const ok = rulesOk(board);
    const columns = ENTRANT_COLUMNS.filter(([key]) => ok || !["guard_bar_pct", "gap_to_win_pct"].includes(key));
    const entry = c.entry || null;
    const head = h("div", {class: "block-head"}, h("h2", {id: "champ-title"}, "Championship"));
    const rounds = (Array.isArray(c.rounds) ? c.rounds : []).slice().sort((a, b) => (b.epoch ?? 0) - (a.epoch ?? 0)).map(r => {
      const entrants = Array.isArray(r.entrants) ? r.entrants : [];
      const facts = h("div", {class: "chips"},
        isNum(r.chunks_used) ? chip(r.chunks_used + " chunk" + (r.chunks_used === 1 ? "" : "s"), "chip-plain") : null,
        r.stopped ? chip(STOPS[r.stopped] || words(r.stopped), "chip-plain") : null,
        isNum(r.n_solved) ? chip(r.n_solved + " solved", "chip-plain") : null,
        ok && isNum(r.margin_pct) ? chip("margin " + fmt(r.margin_pct) + "%", "chip-plain") : null);
      const body = entrants.length
        ? table("Entrants, epoch " + r.epoch, [["Entrant"]].concat(columns.map(([, name, unit]) => [name, unit ? "num" : null])),
          entrants.map(e => h("tr", null, h("td", {class: "key", title: e.hotkey || e.coldkey || ""}, shortKey(e.hotkey || e.coldkey || "")),
            columns.map(([key, , unit]) => h("td", {class: unit ? "num" : null}, isNum(e[key]) ? fmt(e[key]) + unit : e[key] ? words(e[key]) : "")))))
        : h("p", {class: "empty-epoch"}, ok ? EMPTY_EPOCH : "no contenders");
      return h("article", {class: "card round"},
        h("div", {class: "round-head"}, h("h3", null, isNum(r.epoch) ? "Epoch " + r.epoch : "Round"), facts),
        body,
        r.new_king ? h("p", {class: "hint"}, "New king ", h("span", {class: "key"}, shortKey(r.new_king)), isNum(r.paid_from_epoch) ? ", paid from epoch " + r.paid_from_epoch : "") : null);
    });
    const entryStats = entry ? [
      ok && plain(entry.trigger_bar) !== null ? stat("Entry trigger bar", plain(entry.trigger_bar)) : null,
      plain(entry.king_screening_display) !== null ? stat("King's screening display", plain(entry.king_screening_display)) : null,
      Array.isArray(entry.coldkeys) ? stat("Entered coldkeys", String(entry.coldkeys.filter(x => x && x.entered === true).length)) : null,
    ].filter(Boolean) : [];
    return section("championship", {class: "block", "aria-labelledby": "champ-title"}, head,
      entryStats.length ? h("dl", {class: "stats compact"}, entryStats) : null,
      Array.isArray(c.rounds) && !c.rounds.length ? h("p", {class: "empty"}, "No rounds in this rule era yet.") : null,
      rounds,
      moreLine(!Array.isArray(c.rounds) || anyNull(entry, ENTRY_FIELDS)));
  }

  function gatesBlock(board) {
    const g = board.gates || {names: [], failing: {}};
    const title = g.display || "Safety gates";
    const badges = g.names.map(name => {
      const king = g.king ? g.king[name] : undefined;
      const failed = g.failing[name] || 0;
      const cls = king === "FAIL" ? "gate gate-fail" : king === "PASS" ? "gate gate-pass" : "gate";
      return h("li", {class: cls},
        h("span", {class: "gate-name"}, words(name)),
        king ? h("span", {class: "gate-king"}, "king " + String(king).toLowerCase()) : null,
        h("span", {class: "gate-count"}, failed + " of " + g.submissions_with_gates + " failed"));
    });
    return section("gates", {class: "block", "aria-labelledby": "gates-title"},
      h("div", {class: "block-head"}, h("h2", {id: "gates-title"}, title)),
      badges.length ? h("ul", {class: "gates"}, badges) : h("p", {class: "empty"}, "No gate results in this release yet."));
  }

  function feedBlock(board) {
    const f = board.freshness || {};
    const chainAge = f.basis === "as_of_block"; // the age runs from the chain time
    return section("feed", {class: "block feedinfo", "aria-label": "Feed"},
      h("dl", {class: "stats compact"},
        keyShort(board) ? stat("Signed feed", h("span", {class: "key", title: board.feed.key_id || null, "data-key-id": board.feed.key_id || null}, "key " + keyShort(board))) : null,
        stat("Feed version", String(board.version)),
        board.generated_at ? stat("Generated", board.generated_at, isNum(f.age_seconds) && !chainAge ? span(f.age_seconds) + " old when served" : null) : null,
        board.feed && board.feed.digest ? stat("Feed digest", shortDigest(board.feed.digest)) : null,
        board.as_of_block ? stat("Chain time", "block " + block(board.as_of_block.number),
          utc(utcSeconds(board.as_of_block.timestamp_utc)) + (chainAge && isNum(f.age_seconds) ? ", " + span(f.age_seconds) + " old when served" : "")) : null,
        stat("Canary miners excluded", String(board.excluded_canaries)),
        rulesOk(board) ? stat("Rules card", shortDigest(board.rules.card_digest)) : null));
  }

  // OWNER-DASHBOARD-01: a launch Challenge is graded on a sealed exam, so its board
  // shows the validator's rounded totals and counts only. Nothing finer than the
  // Ladder step, no case, target or pool; every number is the validator's.
  // One page per Challenge: the leader first, then the ladder, then the showcase.
  const LAUNCH_COUNTS = [["graded", "Hotkeys"], ["scored", "Scored"], ["gate_failed", "Failed a gate"], ["not_scored", "Not scored"]];
  const GATE_WORDS = "A failed gate is named, never scored.";
  const totalsRounding = board => unitOf(board).replace("0 to 1, ", "");
  function launchHero(board) {
    const l = board.launch;
    return h("section", {class: "hero launch-hero", "aria-labelledby": "hero-title"},
      eyebrow("First grade"),
      h("h2", {id: "hero-title"}, "No hotkey has a graded result yet"),
      h("p", {class: "lede"}, "A score appears here the moment the validator grades a submission on the sealed exam. Totals are shown " + totalsRounding(board) + ".",
        isNum(l.baseline_total) ? " Carbon's baseline to beat: " + total(l.baseline_total) + (isNum(l.margin) ? " plus a margin of " + fmt(l.margin) + "." : ".") : "",
        // The Validator's ruling: before the margin is registered, say so; never a placeholder number.
        isNum(l.margin) ? "" : " The margin a challenger must clear is not yet registered, so no crown is possible yet."),
      h("div", {class: "actions"}, h("a", {class: "btn btn-primary", href: "#/mine"}, "How to mine"), h("a", {class: "btn", href: LINKS.launchpad}, "Launchpad docs")));
  }
  function beatFacts(board) {
    const l = board.launch;
    const k = board.king;
    const digits = places([k && k.value, l.to_beat, l.margin, l.baseline_total]);
    if (k && isNum(k.value) && !Array.isArray(l.crown_changes)) return null; // a v1 board states no such rule
    // Validator 18:56: low = floored king total + margin, rounded DOWN; public values only.
    const a = l.to_beat_rule; // the averaged bar
    if (isNum(l.to_beat) && (a || k && isNum(k.value))) return {label: "Score to beat (guaranteed)", value: toBeat(l.to_beat),
      line: (a ? "This is the king's score plus the margin, rounded up. "
        : isNum(l.margin) ? "The exact bar is between " + total(k.value + l.margin) + " and " + toBeat(l.to_beat) + ". " : "")
        + "Score above " + toBeat(l.to_beat) + ", passing every gate and minimum, " + (a ? "for a crown check." : "to take the crown.")};
    if (isNum(l.baseline_total)) return {label: "Carbon's baseline", value: fmt(l.baseline_total, digits),
      line: isNum(l.margin) ? "To take the first crown, beat Carbon's baseline by " + fmt(l.margin, digits) + ". A tie keeps the baseline."
        : "The margin is not yet registered, so no crown can change hands yet."};
    return {label: "Score to beat", value: "Not registered", pending: true, line: "No crown can change hands yet."};
  }
  function crownStepChart(chron) {
    if (!Array.isArray(chron) || chron.length < 2) return null;
    const W = 680, H = 96, L = 10, R = 10, T = 14, B = 14;
    const vals = chron.map(c => c.total);
    const [y0, y1] = niceRange(Math.min(...vals), Math.max(...vals));
    const sx = i => L + (i / (chron.length - 1)) * (W - L - R);
    const sy = y => T + (1 - (y - y0) / (y1 - y0)) * (H - T - B);
    const segs = [];
    chron.forEach((c, i) => {
      const x = sx(i).toFixed(1), y = sy(c.total).toFixed(1);
      if (i > 0) segs.push("L" + x + " " + sy(chron[i - 1].total).toFixed(1));
      segs.push((i ? "L" : "M") + x + " " + y);
    });
    const svg = h("svg", {viewBox: `0 0 ${W} ${H}`, class: "spark crown-spark", role: "img", "aria-label": "Crown score progression"});
    svg.children.push(
      h("line", {x1: L, x2: W - R, y1: sy(y1).toFixed(1), y2: sy(y1).toFixed(1), class: "grid"}),
      h("line", {x1: L, x2: W - R, y1: sy(y0).toFixed(1), y2: sy(y0).toFixed(1), class: "grid"}),
      h("path", {d: segs.join(" "), class: "line"}),
      ...chron.map((c, i) => h("circle", {
        cx: sx(i).toFixed(1),
        cy: sy(c.total).toFixed(1),
        r: i === chron.length - 1 ? 4.5 : 3,
        class: i === chron.length - 1 ? "dot last" : "dot",
      })));
    return h("figure", {class: "card chart crown-chart"},
      h("div", {class: "spark-y"},
        h("span", null, "Recorded frontier climb: " + total(chron[0].total) + " → " + total(chron[chron.length - 1].total)),
        h("span", null, chron.length + " recent crown records")),
      svg);
  }
  function crownChanges(board) {
    const list = board.launch && board.launch.crown_changes;
    if (!Array.isArray(list)) return null;
    const rows = list.slice(0, 5).filter(c => isObject(c) && typeof c.hotkey === "string" && Number.isSafeInteger(c.since_epoch) && c.since_epoch >= 0);
    const chron = rows.filter(c => isNum(c.total)).slice().reverse();
    const showStep = chron.length >= 2 && chron[chron.length - 1].total > chron[0].total + 1e-9;
    return section("crown-changes", {class: "block crown-changes", "aria-labelledby": "cc-title"},
      h("div", {class: "block-head"}, h("h2", {id: "cc-title"}, "Recent crown changes")),
      showStep ? crownStepChart(chron) : null,
      rows.length ? h("ol", {class: "cc-list"}, rows.map(c => h("li", null,
        h("span", {class: "key", title: c.hotkey}, shortKey(c.hotkey)),
        c.from_hotkey === c.hotkey ? " re-took the crown" : [" took the crown from ",
          typeof c.from_hotkey === "string" ? h("span", {class: "key", title: c.from_hotkey}, shortKey(c.from_hotkey)) : "Carbon's baseline"],
        h("span", {class: "hint"}, " · submitted in epoch " + c.since_epoch + (isNum(c.total) ? " · total " + total(c.total) : "")))))
        : h("p", {class: "hint"}, "No crown has changed hands yet."));
  }
  function stabilityLine(board) {
    const l = board.launch;
    if (!l || l.king_stability !== "UNSTABLE") return null;
    return h("p", {class: "hint stability-line", role: "note"}, "The current king's score moved between rebuilds, so its registered score stands and a challenger must beat it by the registered margin.");
  }
  // to_beat = floor + step + margin: v2 boards only.
  let BEAT = true;
  function beatBlock(board) {
    if (!BEAT) return null;
    const f = beatFacts(board);
    if (!f) return null;
    return h("div", {class: "beat-block"},
      h("span", {class: "eyebrow"}, f.label),
      h("span", {class: "beat-value" + (f.pending ? " is-pending" : "")}, f.value),
      h("p", {class: "beat-line"}, f.line));
  }
  function leaderCard(board) {
    const l = board.launch;
    const k = board.king;
    const digits = places([k && k.value, l.to_beat, l.margin, l.baseline_total]);
    const above = Array.isArray(l.crown_checks) ? [] : aboveBar(board);
    const gap = above.length ? stat("Above the score to beat", String(above.length), "crown check pending or decided")
      : k && isNum(k.margin) ? (k.margin === 0 ? stat("Lead over the runner-up", "Same Ladder step", "The crown goes to the higher exact score (hidden) and needs the margin to change hands.")
      : k.margin < 0 ? null
      : stat("Lead over the runner-up", signed(k.margin, Math.min(digits, 3)), k.runner_up ? shortKey(k.runner_up) : null)) : null;
    // v5: when the crown was decided; the feed's epoch is the king's SUBMISSION epoch, said so
    const crowned = typeof l.crowned_utc === "string" ? utcSeconds(l.crowned_utc) : null;
    const held = isNum(l.king_since_epoch) ? stat("King submitted in", "epoch " + l.king_since_epoch) : null;
    const measured = k && measureText(l.king_measure) ? stat("King's rebuild average", measureText(l.king_measure)) : null;
    const stats = [gap, crowned !== null ? stat("Crowned", utc(crowned)) : null, held, measured].filter(Boolean);
    return section("leader", {class: "card leader", "aria-labelledby": "leader-title"},
      h("div", {class: "card-top"}, crown(), h("h2", {id: "leader-title", class: "card-title"}, "Current leader")),
      k ? h("p", {class: "leader-key"}, hotkey(k.hotkey, {copy: true, href: minerHref(board.slug, k.hotkey)})) : h("p", {class: "leader-key"}, "No leader yet"),
      k && isNum(k.value) ? h("div", {class: "metric leader-metric"}, h("span", {class: "metric-value"}, total(k.value)), h("span", {class: "metric-label"}, "total score · higher is better")) : null,
      beatBlock(board),
      stats.length ? h("dl", {class: "stats leader-stats"}, stats) : null);
  }
  function countsStrip(board) {
    const l = board.launch;
    const cells = LAUNCH_COUNTS.map(([key, label]) => [label, String(l.counts[key])]);
    if (Number.isSafeInteger(l.unique_designs) && l.unique_designs > 0) {
      cells.splice(2, 0, ["Unique models", l.unique_designs.toLocaleString("en-US")]);
    }
    return h("dl", {class: cells.length === 5 ? "counts-strip has-five" : "counts-strip", "aria-label": "Standing"},
      cells.map(([label, val]) => h("div", {class: "count-cell"}, h("dt", null, label), h("dd", null, val))));
  }
  // v5: a hotkey whose latest result stopped at the inference time limit (counted, not scored); its best keeps its rank.
  const STOP_WORDS = {TIMED_OUT: "stopped at the inference time limit", STOPPED_EARLY: "stopped early: it could not finish inside the time limit"};
  function stops(board) {
    const r = board.launch.reasons || {};
    const rows = Object.keys(r).filter(k => STOP_WORDS[r[k]]).sort().map(k => h("tr", null, h("td", null, h("span", {class: "key", title: k}, shortKey(k))), h("td", null, STOP_WORDS[r[k]])));
    return rows.length ? section("stops", {class: "block", "aria-labelledby": "st-title"}, h("div", {class: "block-head"}, h("h2", {id: "st-title"}, "Stopped at the time limit")),
      h("p", {class: "hint"}, "These hotkeys' latest result was stopped at the inference time limit, so it is not scored; it counts as a try. A hotkey with an earlier scored result keeps its rank on that best result."),
      table("Hotkeys stopped at the time limit", [["Hotkey"], ["Outcome"]], rows)) : null;
  }
  // A hotkey whose latest result failed a gate, with its gates; an earlier scored best keeps its rank.
  function gateFailures(board) {
    const names = board.launch.gate_names || {};
    const rows = Object.keys(names).sort().map(k => h("tr", null,
      h("td", null, h("span", {class: "key", title: k}, shortKey(k))), h("td", null, names[k].map(words).join(", "))));
    if (!rows.length) return null;
    return section("gate-failures", {class: "block", "aria-labelledby": "gf-title"},
      h("div", {class: "block-head"}, h("h2", {id: "gf-title"}, "Failed a gate")),
      h("p", {class: "hint"}, "These hotkeys' latest result failed a mandatory gate. A hotkey with an earlier scored result keeps its rank on that best result; the failed result is not scored."),
      table("Hotkeys that failed a gate", [["Hotkey"], ["Gates failed"]], rows));
  }
  // The design showcase is offered only when the build carries one (index.showcase !== false).
  let SHOWCASE = true;
  function showcaseCard() {
    if (!SHOWCASE) return null;
    return section("showcase-teaser", {class: "card teaser", "aria-labelledby": "teaser-title"},
      eyebrow("Design showcase"),
      h("h2", {id: "teaser-title"}, "See a model drive the design optimizer"),
      h("p", {class: "lede"}, "A replay on a public task only: public cases and public reference solves, never a sealed exam or a miner's model."),
      h("div", {class: "actions"}, h("a", {class: "btn", href: "#/showcase"}, "Open the showcase")));
  }
  function miniBar(v) {
    return h("svg", {viewBox: "0 0 100 8", class: "minibar", preserveAspectRatio: "none", "aria-hidden": "true", focusable: "false"},
      h("rect", {x: 0, y: 0, width: 100, height: 8, class: "track"}),
      h("rect", {x: 0, y: 0, width: (Math.max(0, Math.min(1, v)) * 100).toFixed(1), height: 8, class: "fill"}));
  }
  function examName(board) {
    const label = String((board.launch || {}).exam_version_label || "").trim();
    return !label || label.toLowerCase() === "exam" ? "Sealed exam" : "Exam " + label;
  }
  function aboveBar(board) {
    const l = board.launch;
    const lb = board.eligible_leaderboard;
    if (!l || !isNum(l.to_beat) || !lb || !Array.isArray(lb.entries)) return [];
    const king = board.king && board.king.hotkey;
    return lb.entries.filter(r => r.hotkey !== king && isNum(r.screening_value) && r.screening_value > l.to_beat);
  }
  function measureText(m) {
    if (!isObject(m)) return null;
    return m.state === "MEASURED" ? "measured over " + m.n + " rebuilds" : m.state === "UNSTABLE" ? "varied between rebuilds"
      : m.state === "IN_PROGRESS" ? m.kept + " of " + m.n + " rebuilds done" : "not measured yet (0 of " + m.n + ")";
  }
  function checksBlock(board) {
    const list = board.launch.crown_checks.filter(c => isObject(c) && typeof c.hotkey === "string");
    const pending = list.filter(c => c.state === "PENDING").length;
    return section("crown-checks", {class: "block crown-checks", "aria-labelledby": "ck-title"},
      h("div", {class: "block-head"}, h("h2", {id: "ck-title"}, "Crown checks")),
      h("p", {class: "hint"}, list.length ? pending + " pending, " + (list.length - pending) + " decided (latest per challenger). The king keeps the crown unless a check passes." : "No crown check yet."),
      list.length ? h("ol", {class: "cc-list"}, list.map(c => h("li", null,
        h("a", {href: minerHref(board.slug, c.hotkey), class: "key", title: c.hotkey}, shortKey(c.hotkey)),
        " " + (typeof c.note === "string" ? c.note : c.state === "PENDING" ? "pending" : words(c.outcome))))) : null);
  }
  function crownCheckBlock(board) {
    if (Array.isArray(board.launch.crown_checks)) return checksBlock(board);
    const above = aboveBar(board);
    if (!above.length) return null;
    return section("crown-checks", {class: "block crown-checks", "aria-labelledby": "ck-title"},
      h("div", {class: "block-head"}, h("h2", {id: "ck-title"}, "Above the score to beat")),
      h("p", {class: "lede"}, above.length + " above the score to beat. Each gets a crown check, pending or decided; the king keeps the crown unless one passes."));
  }
  function lastCrown(board) {
    const list = board.launch && board.launch.crown_changes;
    const c = Array.isArray(list) ? list.find(x => isObject(x) && typeof x.hotkey === "string" && Number.isSafeInteger(x.since_epoch)) : null;
    return c ? "King submitted in epoch " + c.since_epoch : null;
  }
  function examLine(board) {
    const l = board.launch;
    return h("p", {class: "hint exam-line"}, examName(board) + " · totals " + totalsRounding(board) + " · " + GATE_WORDS);
  }

  function boardPage(board, ctx) {
    setPlaces(board);
    const c = ctx || {now: Math.floor(Date.now() / 1000)};
    if (board.launch) {
      const pre = board.phase === "PRE_FIRST_RELEASE";
      const parts = [boardHead(board, true, c), boardBanners(board, c), systemContextBar(board, c)];
      if (pre) parts.push(launchHero(board), beatBlock(board), stabilityLine(board), crownChanges(board), countsStrip(board));
      else parts.push(leaderCard(board), stabilityLine(board), countsStrip(board), crownCheckBlock(board), crownChanges(board), leaderboard(board), queueBlock(c.queue), gateFailures(board), stops(board));
      parts.push(showcaseCard(), examLine(board), feedBlock(board));
      return h("div", {class: "page launch-page"}, parts);
    }
    const preRelease = board.phase === "PRE_FIRST_RELEASE" || (board.next_release && board.next_release.released_windows === 0);
    // A live board's one rules line sits in the target panel, where the bars would be.
    const out = [boardHead(board, !preRelease, c), boardBanners(board, c)];
    if (preRelease) {
      out.push(heroPre(board, c), scoredBlock(board), timingCard(board, c), championshipBlock(board));
    } else {
      out.push(h("div", {class: "duo"}, kingCard(board, c), targetCard(board)), timingCard(board, c), leaderboard(board),
        historyBlock(board), championshipBlock(board), gatesBlock(board), scoredBlock(board));
    }
    out.push(feedBlock(board));
    return h("div", {class: "page"}, out);
  }

  function submissionStatus(board, key) {
    const record = Array.isArray(board.miner_status) ? board.miner_status.find(r => r.hotkey === key) : null;
    if (!record || !Number.isSafeInteger(record.received) || record.received < 0
      || !Number.isSafeInteger(record.scored) || record.scored < 0
      || !record.refused || typeof record.refused !== "object" || Array.isArray(record.refused)
      || Object.values(record.refused).some(n => !Number.isSafeInteger(n) || n < 0)) return null;
    // The reader already closes these codes; keep the DOM closed as well.
    const counts = Object.entries(record.refused || {}).filter(([, n]) => Number.isSafeInteger(n) && n >= 0);
    const grouped = new Map();
    for (const [code, count] of counts) {
      const label = Object.hasOwn(REFUSALS, code) ? REFUSALS[code] : "Other";
      grouped.set(label, (grouped.get(label) || 0) + count);
    }
    const refused = Array.from(grouped.values()).reduce((sum, n) => sum + n, 0);
    if (!Number.isSafeInteger(refused)) return null;
    const rows = Array.from(grouped).filter(([, count]) => count > 0).map(([label, count]) =>
      h("tr", null, h("td", null, label), h("td", {class: "num"}, String(count))));
    return section("submission-status", {class: "card", "aria-labelledby": "status-title"},
      h("h2", {id: "status-title"}, "Submission status"),
      h("dl", {class: "stats compact"},
        stat("Received", String(record.received)), stat("Scored", String(record.scored)), stat("Refused", String(refused))),
      rows.length ? table("Refusals", [["Reason"], ["Count", "num"]], rows) : null);
  }

  function minerPage(board, key, ctx) {
    setPlaces(board);
    const lb = board.eligible_leaderboard;
    const entry = lb.entries.find(r => r.hotkey === key) || null;
    const coldkey = Array.isArray(lb.coldkeys) ? lb.coldkeys.find(r => r.hotkeys.includes(key)) || null : null;
    const series = (board.history.points || {})[key] || [];
    const activity = submissionStatus(board, key);
    const crumbs = h("nav", {class: "crumbs", "aria-label": "Breadcrumb"}, h("a", {href: "#/"}, "Boards"), h("span", {"aria-hidden": "true"}, "/"),
      h("a", {href: boardHref(board.slug)}, nameOf(board.challenge.id)), h("span", {"aria-hidden": "true"}, "/"), h("span", {"aria-current": "page"}, shortKey(key)));
    if (!entry && !coldkey && !series.length) {
      return h("div", {class: "page"}, crumbs, h("h1", {class: "key"}, shortKey(key)),
        activity,
        h("p", {class: "empty"}, "This hotkey has no released, eligible result on this board yet."), h("a", {class: "btn", href: "#/mine"}, "How to mine"));
    }
    const label = sectionLabel(board);
    const status = coldkey ? LADDER[coldkey.status] || [words(coldkey.status), "chip-muted"] : null;
    const rows = series.map(p => h("tr", null, h("td", {class: "num"}, block(p.receipt_block)), h("td", {class: "num"}, total(p.value))));
    return h("div", {class: "page"}, crumbs, boardBanners(board, ctx || {}),
      eyebrow("Miner"), h("h1", {class: "key"}, shortKey(key)),
      h("p", {class: "king-key"}, h("span", {class: "key full"}, key), copyButton(key, "hotkey")),
      activity,
      h("dl", {class: "stats"},
        entry ? stat("Rank", String(entry.rank)) : null,
        entry && isNum(entry.screening_value) ? stat(label, total(entry.screening_value)) : null,
        entry ? stat("Role", entry.is_king ? "king" : entry.challenger_state ? words(entry.challenger_state) : "eligible") : null,
        coldkey ? stat("Coldkey", h("span", {class: "key", title: coldkey.coldkey}, shortKey(coldkey.coldkey)), null) : null,
        status ? stat("Ladder status", chip(status[0], status[1])) : null),
      series.length ? sparkFigure({main: series.map(p => ({x: p.receipt_block, y: p.value})), others: [], title: label + " of this hotkey's released submissions"},
        "This hotkey's released, scored submissions in this era.") : null,
      table("Released submissions", [["Receipt block", "num"], [label, "num"]], rows),
      h("p", {class: "hint"}, "Recipes and per-case values are not shown."));
  }

  function best(board) {
    const first = board.eligible_leaderboard && board.eligible_leaderboard.entries && board.eligible_leaderboard.entries[0];
    return first && isNum(first.screening_value) ? first.screening_value : null;
  }
  function aboutLine(id) {
    const d = DETAILS[id];
    return d && d.about ? h("p", {class: "about"}, d.about) : null;
  }
  // The door's queue (queue.mjs): counts and the door's state, reported by the door (not signed).
  function waitText(sec) {
    if (!isNum(sec)) return null;
    return sec < 90 ? Math.round(sec) + " s" : sec < 5400 ? Math.round(sec / 60) + " min" : (sec / 3600).toFixed(1) + " h";
  }
  function queueParts(q) {
    return [q.waiting_to_build + " waiting to build", q.building_now + " building", q.waiting_to_grade + " waiting to grade",
      q.grading_now ? q.grading_now + " grading" : "none grading"];
  }
  function queueLine(panel) {
    if (!isObject(panel) || panel.state !== "ACCEPTED" || !isObject(panel.queue)) return null;
    const q = panel.queue;
    const wait = waitText(q.wait_24h.median_s);
    return h("p", {class: "hint queue-line"}, "Queue: " + queueParts(q).join(" · ") + " · door " + q.door_state
      + (wait ? " · typical wait " + wait : ""));
  }
  // The door's per-submission rows (queue.mjs doorRows, queue v3): unsigned, in 5-minute steps.
  const inQueueText = n => !isNum(n) ? "" : n < 300 ? "under 5 min" : n < 3600 ? Math.floor(n / 60) + " min" : Math.floor(n / 3600) + " h " + (Math.floor(n / 60) % 60) + " min";
  function rowsBlock(rp) {
    if (!isObject(rp) || rp.state !== "ACCEPTED" || !isObject(rp.rows)) return rp && rp.state === "UNAVAILABLE" ? h("p", {class: "hint"}, "The submission list is not available right now.") : null;
    const r = rp.rows;
    if (!Array.isArray(r.rows) || !r.rows.length) return h("p", {class: "hint"}, "Nothing is waiting right now.");
    const paged = r.rows.length > QUEUE_PAGE;
    const step = (n, label) => h("button", {type: "button", class: "btn", "data-step": n, disabled: n < 0}, label);
    const totalWaiting = r.rows.length + (r.more_rows > 0 ? r.more_rows : 0);
    return h("details", {class: "more queue-drawer"},
      h("summary", null, "Show waiting submissions (" + totalWaiting.toLocaleString("en-US") + ")"),
      r.rows.length > 7 ? finder("queue-rows ladder") : null,
      h("div", {class: "table-wrap"}, h("table", {class: "queue-table", id: "queue-rows", "data-at": paged ? "0" : null},
        h("thead", null, h("tr", null, ["#", "Hotkey", "State", "In queue"].map(t => h("th", {scope: "col"}, t)))),
        h("tbody", null, ...r.rows.map((w, i) => h("tr", {"data-find": String(w.hotkey || "").toLowerCase(), hidden: i >= QUEUE_PAGE},
          h("td", null, String(w.position)), h("td", {class: "key"}, w.hotkey || "unknown"), h("td", null, w.state), h("td", null, inQueueText(w.in_queue_s))))))),
      paged ? h("div", {class: "pager", id: "queue-rows-pager"}, step(-1, "Previous"), h("span", {class: "hint", "aria-live": "polite"}, pagerText(0, r.rows.length, null)), step(1, "Next")) : null,
      h("p", {class: "hint"}, "This list is a snapshot from " + r.rows_as_of.replace("T", " ").replace("Z", " UTC") + ", refreshed about every 5 minutes. The counts above are live, so a submission that was graded in the last few minutes can still show here as waiting."),
      h("p", {class: "hint"}, (r.more_rows > 0 ? "and " + r.more_rows + " more, not listed yet: only the oldest " + r.rows.length + " waiting submissions are shown, so a later one cannot be found here. " : "") + "Oldest first; hotkeys shortened; times rounded down to 5 minutes. A crown check row means the grade beat the king's screening. No recipe, score or the exam is shown. From the door (unsigned), as of " + r.rows_as_of.replace("T", " ").replace("Z", " UTC") + "."));
  }
  function queueBlock(panel) {
    if (!isObject(panel)) return null;
    const head = h("div", {class: "block-head"}, h("h2", {id: "q-title"}, "Queue at the door"));
    if (panel.state !== "ACCEPTED" || !isObject(panel.queue)) {
      return section("queue", {class: "block queue", "aria-labelledby": "q-title"}, head,
        h("p", {class: "hint"}, panel.state === "NOT_SERVED" ? "This door does not publish its queue yet." : "The queue is not available right now."));
    }
    const q = panel.queue;
    const w = q.wait_24h;
    return section("queue", {class: "block queue", "aria-labelledby": "q-title"}, head,
      h("dl", {class: "stats compact"},
        stat("Door", q.door_state),
        stat("Waiting to build", String(q.waiting_to_build)),
        stat("Building now", String(q.building_now)),
        stat("Waiting to grade", String(q.waiting_to_grade)),
        stat("Grading now", String(q.grading_now)),
        stat("Typical wait, last 24 h", waitText(w.median_s) || "not enough verdicts yet", w.median_s === null ? null : "slowest 10 %: " + waitText(w.p90_s) + " · " + w.verdicts + " verdicts")),
      h("p", {class: "hint"}, "Counts reported by the validator's door (not part of the signed feed), as of " + q.as_of.replace("T", " ").replace("Z", " UTC") + "."
        + (panel.counts === "running" ? " Building and grading count what is running now; a build waiting for a machine counts as waiting to build." : "")
        + " Typical wait: submit to verdict, all submissions on this door."),
      rowsBlock(panel.rows_panel));
  }
  function homeCard(entry, board, showClass, panel) {
    setPlaces(board);
    if (!entry.slug) return h("div", {class: "card board-card"}, eyebrow("Feed refused"), h("p", {class: "fail"}, words(entry.code)));
    const phase = board ? PHASES[board.phase] || [words(board.phase), ""] : null;
    const king = board && board.king;
    return h("a", {class: "card board-card", href: boardHref(entry.slug)},
      h("div", {class: "board-card-head"}, h("h3", null, nameOf(entry.challenge.id)), phase ? chip(phase[0], phase[1]) : null),
      aboutLine(entry.challenge.id),
      h("div", {class: "chips"}, entry.code === "version_closed" ? chip("Version " + entry.challenge.version + " closed", "chip-warn") : null, showClass ? chip(entry.device_class || "no device class", "chip-plain") : null, labelsOf(entry, board).filter(l => l !== "DEVELOPMENT").map(l => chip(l, l === "FIXTURE" ? "chip-warn" : "chip-plain"))),
      king ? h("div", {class: "board-card-king"},
        h("span", {class: "eyebrow"}, "King"), h("span", {class: "key"}, shortKey(king.hotkey), crown("king")),
        isNum(king.value) ? h("span", {class: "board-card-value"}, total(king.value), h("small", null, " " + sectionLabel(board))) : null)
        : board && board.phase === "PRE_FIRST_RELEASE" ? h("p", {class: "hint"}, board.launch ? "No hotkey graded yet" : "First scores after the first release")
        : board && board.launch && board.launch.counts.graded > 0 ? h("p", {class: "hint"}, board.launch.counts.graded + " hotkeys graded, no leader yet" + (best(board) !== null ? ". Best total " + total(best(board)) : "")) : null,
      board && board.launch ? beatBlock(board) : null,
      board && board.launch ? homeStatus(board) : null,
      queueLine(panel),
      entry.state !== "ACCEPTED" && entry.code === "version_closed"
        ? h("p", {class: "hint"}, "Closed to new submissions. The King stays paid until the first crown on the new version.")
        : entry.state !== "ACCEPTED" ? h("p", {class: "fail"}, "Newest feed refused: " + words(entry.code)) : null);
  }

  function homeStatus(board) {
    const above = Array.isArray(board.launch.crown_checks) ? 0 : aboveBar(board).length;
    const bits = [
      above ? above + " above the bar: crown check pending or decided" : null,
      board.launch.king_stability === "UNSTABLE" ? "king's score varied between rebuilds" : null,
      board.king && measureText(board.launch.king_measure) ? "king " + measureText(board.launch.king_measure) : null,
      Array.isArray(board.launch.crown_checks) ? board.launch.crown_checks.filter(c => c && c.state === "PENDING").length + " checks pending" : null,
      lastCrown(board),
      board.freshness && isNum(board.freshness.age_seconds) ? "updated " + span(board.freshness.age_seconds) + " ago" : null,
    ].filter(Boolean);
    return bits.length ? h("p", {class: "hint home-status"}, bits.join(" · ")) : null;
  }

  // S3's signed network snapshot: drawn only when the file is present.
  function networkStrip(network) {
    if (!network || typeof network !== "object" || Array.isArray(network)) return null;
    const items = NETWORK_FIELDS.filter(([key]) => plain(network[key]) !== null);
    return section("network", {class: "network-block", "aria-label": "Network"},
      items.length ? h("div", {class: "network"}, items.map(([key, name]) => h("div", {class: "net-item"}, h("span", {class: "eyebrow"}, name), h("span", {class: "net-value"}, plain(network[key]))))) : null,
      moreLine(items.length < NETWORK_FIELDS.length));
  }

  // Two main-page tiles, each the sum of the listed ACCEPTED boards' signed counts (one board = one door, so each door is
  // summed once). A board that is not ACCEPTED, or lacks the key (before v7/v8), adds nothing and is left out of "covers N of M";
  // with none covered the tile says "Not yet available", never 0. No hotkey figure, no revenue wording.
  function uniqueDesigns(index, boards) {
    let sum = null;
    for (const e of (index && index.boards) || []) {
      const b = e.slug && boards ? boards[e.slug] : null;
      const n = b && b.launch ? b.launch.unique_designs : undefined;
      if (Number.isInteger(n) && n >= 0) sum = (sum || 0) + n;
    }
    return sum;
  }
  function taoText(rao) {
    const f = (rao % 1000000000n / 100000n).toString().padStart(4, "0");
    return (rao / 1000000000n).toLocaleString("en-US") + "." + f;
  }
  function boardsTotal(index, boards, net, read) {
    const listed = ((index && index.boards) || []).filter(e => e.slug && (!net || netOf(e, (boards || {})[e.slug]) === net));
    let sum = 0n, covered = 0;
    for (const e of listed) {
      const b = boards ? boards[e.slug] : null, n = b && b.launch ? read(b.launch) : undefined;
      if (e.state === "ACCEPTED" && Number.isSafeInteger(n) && n >= 0) { sum += BigInt(n); covered += 1; }
    }
    return {sum, covered, of: listed.length};
  }
  function totalTile(name, label, hint, g, show) {
    if (!g.of) return null;
    return section(name, {class: "network-block", "aria-label": label},
      h("div", {class: "network"}, h("div", {class: "net-item"}, h("span", {class: "eyebrow"}, label), h("span", {class: "net-value"}, g.covered ? show(g.sum) : "Not yet available"))),
      h("p", {class: "hint"}, hint + (g.covered < g.of ? " This total covers " + g.covered + " of " + g.of + " boards." : "")));
  }
  const designsOf = l => l.unique_designs, burnedOf = l => l.tao_burned_rao;
  const submissionsTile = (index, boards, net) => totalTile("submissions-total", "Unique model designs submitted (all time)",
    "A resubmitted identical recipe counts once per exam door; the same recipe sent to two doors counts once for each.", boardsTotal(index, boards, net, designsOf), n => n.toLocaleString("en-US"));
  const feesTile = (index, boards, net, feesDoc) => {
    const g = boardsTotal(index, boards, net, burnedOf);
    if (!g.covered && (!net || net === "mainnet") && feesDoc && feesDoc.subnet && feesDoc.subnet.all_time && Number.isSafeInteger(feesDoc.subnet.all_time.tao_burned_rao)) {
      const n = feesDoc.subnet.boards_counted;
      const hint = "TAO burned by miners to submit across Subnet 116" + (Number.isSafeInteger(n) ? " (" + n + " boards, including retired history)" : "") + ", including fees later returned as a credit.";
      return totalTile("fees-total", "TAO burned for submissions", hint, {sum: BigInt(feesDoc.subnet.all_time.tao_burned_rao), covered: 1, of: 1}, r => taoText(r) + " TAO");
    }
    return totalTile("fees-total", "TAO burned for submissions",
      "TAO burned by miners to submit, summed over the boards below, including fees later returned as a credit.", g, n => taoText(n) + " TAO");
  };

  // A named Challenge with no board yet: said plainly, with no score, leader or date.
  function launchingCards(index) {
    const live = new Set(index.boards.filter(e => e.challenge).map(e => e.challenge.id));
    return Object.keys(NAMES).filter(id => !live.has(id)).map(id => ({id, node:
      h("div", {class: "card board-card launching"}, h("div", {class: "board-card-head"}, h("h3", null, NAMES[id]), chip((DETAILS[id] || {}).status || "Launching soon", "chip-plain")),
        aboutLine(id),
        h("div", {class: "chips"}, chip("TESTNET", "chip-plain")),
        h("p", {class: "hint"}, "No board is published yet. This Challenge appears here, with its leader and the score to beat, as soon as the validator publishes it."),
        DETAILS[id] ? h("div", {class: "actions"},
          DETAILS[id].door ? h("a", {class: "btn", href: DETAILS[id].door, rel: "noopener noreferrer"}, "Validator door") : null,
          h("a", {class: "btn", href: "#/mine"}, "How to mine"),
          h("a", {class: "btn", href: LINKS.guide, rel: "noopener noreferrer"}, "Mining guide")) : null)}));
  }
  // One grid: names-file `order`, then name; a feed with no readable Challenge last.
  function cardOrder(id) {
    const d = DETAILS[id];
    return d && d.order ? d.order : 100;
  }
  const netOf = (e, b) => labelsOf(e, b).includes("MAINNET") ? "mainnet" : "testnet";
  function homeCards(index, boards, queues, net) {
    const showClass = classChipShown(index.boards.map(b => b.device_class));
    const items = index.boards.filter(e => !net || !e.slug || netOf(e, (boards || {})[e.slug]) === net).map(e => ({id: e.challenge ? e.challenge.id : null, device: e.device_class || "",
      node: homeCard(e, e.slug ? (boards || {})[e.slug] : null, showClass, e.slug ? (queues || {})[e.slug] : null)}));
    if (net !== "mainnet") items.push(...launchingCards(index).map(x => ({id: x.id, device: "", node: x.node})));
    const key = x => [x.id === null ? 1 : 0, x.id === null ? 0 : cardOrder(x.id), x.id === null ? "" : nameOf(x.id).toLowerCase(), x.device];
    items.sort((a, b) => { const ka = key(a), kb = key(b); for (let i = 0; i < ka.length; i++) if (ka[i] !== kb[i]) return ka[i] < kb[i] ? -1 : 1; return 0; });
    return items.map(x => x.node);
  }
  // ---- Two-System Hardware Schematics (pure SVG node trees, theme-aware via style.css) ----
  function coolingStackSvg() {
    const pins = [50, 72, 94, 116, 138, 160, 182, 204, 226, 248, 270, 290].map(x => h("rect", {x, y: 82, width: 10, height: 32}));
    const jets = [82, 142, 202, 262].map(x => [
      h("line", {x1: x, y1: 56, x2: x, y2: 72, class: "svg-jet-line"}),
      h("polygon", {points: x + ",75 " + (x - 3) + ",70 " + (x + 3) + ",70", class: "svg-jet-tip"}),
    ]);
    return h("svg", {viewBox: "0 0 456 232", class: "sys-svg", "aria-hidden": "true", focusable: "false"},
      h("defs", null,
        h("pattern", {id: "sys-cool-hatch", width: 8, height: 8, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)"},
          h("line", {x1: 0, y1: 0, x2: 0, y2: 8, class: "svg-hatch-stroke"}))),
      h("rect", {x: 8, y: 10, width: 440, height: 214, class: "svg-loop"}),
      h("rect", {x: 16, y: 2, width: 164, height: 16, class: "svg-pill-red"}),
      h("text", {x: 23, y: 13, class: "svg-txt-inv"}, "AI CHIP COOLING STACK"),
      h("rect", {x: 34, y: 30, width: 276, height: 26, class: "svg-manifold"}),
      h("text", {x: 47, y: 46, class: "svg-txt-blue"}, "PG25 MICRO-JET MANIFOLD (L/MIN · T_IN)"),
      h("g", null, jets),
      h("rect", {x: 34, y: 76, width: 276, height: 44, class: "svg-pinfin"}),
      h("g", {class: "svg-cu-pins"}, pins),
      h("line", {x1: 310, y1: 98, x2: 322, y2: 98, class: "svg-lead-fg"}),
      h("rect", {x: 322, y: 87, width: 122, height: 22, class: "svg-callout-fg"}),
      h("text", {x: 330, y: 101, class: "svg-txt-fg"}, "PIN-FIN · CLOSED"),
      h("path", {d: "M34,123 Q172,129 310,123 L310,135 Q172,141 34,135 Z", class: "svg-tim"}),
      h("text", {x: 86, y: 133, class: "svg-txt-amber"}, "COMPLIANT TIM BONDLINE (r_contact)"),
      h("line", {x1: 310, y1: 130, x2: 338, y2: 130, class: "svg-lead-amber"}),
      h("rect", {x: 338, y: 119, width: 96, height: 22, class: "svg-callout-amber"}),
      h("text", {x: 346, y: 133, class: "svg-txt-amber-b"}, "[01] TIM/BOW"),
      h("rect", {x: 50, y: 141, width: 48, height: 24, class: "svg-die-hbm"}),
      h("text", {x: 59, y: 156, class: "svg-txt-sub"}, "HBM4"),
      h("rect", {x: 106, y: 141, width: 132, height: 24, class: "svg-die-logic"}),
      h("text", {x: 123, y: 156, class: "svg-txt-red"}, "CoWoS LOGIC DIE"),
      h("rect", {x: 246, y: 141, width: 48, height: 24, class: "svg-die-hbm"}),
      h("text", {x: 255, y: 156, class: "svg-txt-sub"}, "HBM4"),
      h("circle", {cx: 302, cy: 117, r: 3.5, class: "svg-sensor"}),
      h("line", {x1: 302, y1: 121, x2: 302, y2: 198, class: "svg-sensor-line"}),
      h("text", {x: 240, y: 211, class: "svg-txt-green"}, "● DIODE (16,0)mm → obs_0"),
      h("path", {d: "M28,168 Q172,175 316,168 L316,184 Q172,191 28,184 Z", fill: "url(#sys-cool-hatch)", class: "svg-substrate"}),
      h("text", {x: 28, y: 211, class: "svg-txt-dim"}, "CTE SUBSTRATE + CLAMP"));
  }

  function actuatorDrivetrainSvg() {
    return h("svg", {viewBox: "0 0 456 238", class: "sys-svg", "aria-hidden": "true", focusable: "false"},
      h("defs", null,
        h("pattern", {id: "sys-wall-hatch", width: 7, height: 7, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)"},
          h("line", {x1: 0, y1: 0, x2: 0, y2: 7, class: "svg-hatch-stroke"}))),
      h("rect", {x: 8, y: 10, width: 440, height: 220, class: "svg-loop"}),
      h("rect", {x: 16, y: 2, width: 184, height: 16, class: "svg-pill-red"}),
      h("text", {x: 23, y: 13, class: "svg-txt-inv"}, "ROBOTIC JOINT DRIVETRAIN"),
      h("rect", {x: 18, y: 44, width: 16, height: 152, fill: "url(#sys-wall-hatch)", class: "svg-substrate"}),
      h("path", {d: "M34,64 L62,64 C66,72 74,72 78,64 L118,64 L118,176 L34,176 Z", class: "svg-bracket"}),
      h("line", {x1: 38, y1: 94, x2: 114, y2: 94, class: "svg-rib"}),
      h("line", {x1: 38, y1: 146, x2: 114, y2: 146, class: "svg-rib"}),
      h("circle", {cx: 70, cy: 82, r: 3, class: "svg-sensor"}),
      h("text", {x: 43, y: 120, class: "svg-txt-fg"}, "3-RIB"),
      h("text", {x: 43, y: 132, class: "svg-txt-dim"}, "MOUNT"),
      h("rect", {x: 32, y: 190, width: 92, height: 20, class: "svg-callout-fg"}),
      h("text", {x: 40, y: 203, class: "svg-txt-fg"}, "[04] BRACKET"),
      h("line", {x1: 76, y1: 176, x2: 76, y2: 190, class: "svg-lead-fg"}),
      h("rect", {x: 126, y: 48, width: 138, height: 24, class: "svg-tim"}),
      h("text", {x: 134, y: 63, class: "svg-txt-amber-b"}, "3D POTTED END-WINDING"),
      h("rect", {x: 126, y: 168, width: 138, height: 24, class: "svg-tim"}),
      h("text", {x: 136, y: 183, class: "svg-txt-amber-b"}, "AC SLOT EDDY (PWM)"),
      h("rect", {x: 144, y: 23, width: 104, height: 19, class: "svg-callout-amber"}),
      h("text", {x: 152, y: 36, class: "svg-txt-amber-b"}, "[02] END-TURNS"),
      h("line", {x1: 195, y1: 42, x2: 195, y2: 48, class: "svg-lead-amber"}),
      h("rect", {x: 126, y: 76, width: 138, height: 88, class: "svg-manifold"}),
      h("text", {x: 141, y: 108, class: "svg-txt-blue-b"}, "8P / 24S PM CORE"),
      h("text", {x: 141, y: 122, class: "svg-txt-blue"}, "(I_d, I_q) SATURATION"),
      h("text", {x: 141, y: 135, class: "svg-txt-blue"}, "60-ANGLE TORQUE RIPPLE"),
      h("rect", {x: 264, y: 113, width: 28, height: 14, class: "svg-shaft"}),
      h("rect", {x: 146, y: 198, width: 98, height: 20, class: "svg-callout-blue"}),
      h("text", {x: 154, y: 211, class: "svg-txt-blue-b"}, "[01] EM MOTOR"),
      h("line", {x1: 195, y1: 164, x2: 195, y2: 198, class: "svg-jet-line"}),
      h("path", {d: "M292,74 L382,74 L382,166 L292,166 L292,144 L358,144 L358,96 L292,96 Z", class: "svg-flex"}),
      h("ellipse", {cx: 324, cy: 120, rx: 18, ry: 21, class: "svg-cam"}),
      h("text", {x: 311, y: 123, class: "svg-txt-pink-b"}, "CAM"),
      h("text", {x: 298, y: 88, class: "svg-txt-pink"}, "CUP FLEXSPLINE"),
      h("rect", {x: 382, y: 104, width: 42, height: 32, class: "svg-flange"}),
      h("text", {x: 391, y: 123, class: "svg-txt-fg"}, "OUT"),
      h("rect", {x: 292, y: 190, width: 118, height: 20, class: "svg-callout-pink"}),
      h("text", {x: 300, y: 203, class: "svg-txt-pink-b"}, "[03] FLEXSPLINE"),
      h("line", {x1: 350, y1: 166, x2: 350, y2: 190, class: "svg-lead-pink"}));
  }

  function boardFeeBucket(slug, feesDoc) {
    if (!slug || !isObject(feesDoc) || !isObject(feesDoc.boards)) return null;
    const p = feesDoc.boards[slug];
    if (!isObject(p) || p.state !== "ACCEPTED" || !validDoorFees(p.fees)) return null;
    return BURN_SCOPE !== "exam" ? p.fees.all_time : p.fees.exam;
  }

  function systemFeeRollup(sysKey, index, feesDoc) {
    if (!isObject(feesDoc) || !isObject(feesDoc.boards)) return null;
    const isAll = BURN_SCOPE !== "exam";
    const seen = new Set();
    let subs = 0, tao = 0, found = false;
    const add = p => {
      if (!isObject(p) || p.state !== "ACCEPTED" || !validDoorFees(p.fees) || p.fees.netuid !== 116) return;
      const cid = p.fees.challenge_id;
      if (seen.has(cid) || systemKeyOf(cid) !== sysKey) return;
      seen.add(cid);
      const bk = isAll ? p.fees.all_time : p.fees.exam;
      subs += bk.paid_burns;
      tao += bk.tao_burned_rao;
      found = true;
    };
    for (const e of (index && index.boards) || []) if (e.slug) add(feesDoc.boards[e.slug]);
    for (const p of Object.values(feesDoc.boards)) add(p);
    return found ? {subs, tao} : null;
  }

  function flowScoreChip(entry, boards, isTwin) {
    const b = entry && entry.slug && boards ? boards[entry.slug] : null;
    if (!b || !b.king || !isNum(b.king.value)) return chip(entry ? "Live" : "Pending", "chip-muted");
    setPlaces(b);
    return chip(total(b.king.value) + " King", isTwin ? "chip-sys-red" : "chip-plain");
  }

  function flowStepSingle(id, byId, boards) {
    const m = stageMetaOf(id);
    if (!m) return null;
    const entry = byId[id] || null;
    const ver = entry && entry.challenge && entry.challenge.version ? "v" + entry.challenge.version : "";
    const metaTag = [ver, m.spec].filter(Boolean).join(" · ");
    const inner = [
      h("span", {class: m.isTwin ? "sys-pin is-twin" : "sys-pin"}, m.flowPin || m.pin),
      h("div", {class: "flow-step-copy"},
        h("div", {class: "flow-step-title"}, nameOf(id), metaTag ? h("span", null, " " + metaTag) : null),
        h("p", {class: "flow-step-desc"}, m.flowDesc)),
      flowScoreChip(entry, boards, m.isTwin),
    ];
    return entry && entry.slug
      ? h("a", {class: m.isTwin ? "flow-step is-twin" : "flow-step", href: boardHref(entry.slug)}, inner)
      : h("div", {class: m.isTwin ? "flow-step is-twin" : "flow-step"}, inner);
  }

  function flowStepPairedStator(byId, boards) {
    const e1 = byId["electric-motor-magnetics"] || null;
    const e2 = byId["qdd-3d-endwinding-and-ac-slot-eddy"] || null;
    const b1 = e1 && e1.slug && boards ? boards[e1.slug] : null;
    const b2 = e2 && e2.slug && boards ? boards[e2.slug] : null;
    let scoreLabel = "Live";
    const s1 = b1 && b1.king && isNum(b1.king.value) ? (setPlaces(b1), total(b1.king.value)) : null;
    const s2 = b2 && b2.king && isNum(b2.king.value) ? (setPlaces(b2), total(b2.king.value)) : null;
    if (s1 && s2) scoreLabel = s1 + " / " + s2;
    else if (s1 || s2) scoreLabel = (s1 || s2) + " King";
    const linkOrText = (entry, id) => {
      const v = entry && entry.challenge && entry.challenge.version ? " v" + entry.challenge.version : "";
      const txt = nameOf(id) + v;
      return entry && entry.slug ? h("a", {class: "flow-inline-link", href: boardHref(entry.slug)}, txt) : txt;
    };
    return h("div", {class: "flow-step"},
      h("span", {class: "sys-pin"}, "[01]+[02]"),
      h("div", {class: "flow-step-copy"},
        h("div", {class: "flow-step-title"},
          linkOrText(e1, "electric-motor-magnetics"),
          " + ",
          linkOrText(e2, "qdd-3d-endwinding-and-ac-slot-eddy"),
          h("span", null, " EM & 3D Thermal")),
        h("p", {class: "flow-step-desc"}, "2D nonlinear (I_d, I_q) torque/ripple core paired with 3D high-freq AC slot Helmholtz eddy loss and potted overhang modes.")),
      chip(scoreLabel, "chip-plain"));
  }

  function portArrow(prefix, codeA, mid, codeB, suffix) {
    return h("div", {class: "port-arrow"},
      prefix,
      codeA ? h("code", null, codeA) : null,
      mid || null,
      codeB ? h("code", null, codeB) : null,
      suffix || null);
  }

  function cardFrontierLine(board) {
    if (!board || !board.launch) return null;
    const l = board.launch;
    const kVal = board.king && isNum(board.king.value) ? board.king.value : null;
    if (kVal === null) return null;
    const list = Array.isArray(l.crown_changes)
      ? l.crown_changes.filter(c => isObject(c) && isNum(c.total) && Number.isSafeInteger(c.since_epoch) && c.since_epoch >= 0)
      : [];
    const base = isNum(l.baseline_total) ? l.baseline_total : (list.length >= 2 ? list[list.length - 1].total : null);
    if (base !== null && kVal > base + 1e-6) {
      return "Frontier " + total(base) + " → " + total(kVal) + (list.length >= 2 ? " (" + list.length + " crowns)" : "");
    }
    return lastCrown(board);
  }

  function cardTelemetryLine(board, feeBk, panel) {
    const bits = [];
    const l = board && board.launch;
    if (l && l.counts && Number.isSafeInteger(l.counts.graded) && l.counts.graded > 0) {
      bits.push(l.counts.graded.toLocaleString("en-US") + (l.counts.graded === 1 ? " miner" : " miners"));
    }
    if (l && Number.isSafeInteger(l.unique_designs) && l.unique_designs > 0) {
      bits.push(l.unique_designs.toLocaleString("en-US") + " models");
    }
    if (feeBk && feeBk.paid_burns > 0) {
      bits.push(feeBk.paid_burns.toLocaleString("en-US") + " subs (" + fmtTaoShort(feeBk.tao_burned_rao) + " τ)");
    }
    if (isObject(panel) && panel.state === "ACCEPTED" && isObject(panel.queue)) {
      const q = panel.queue;
      const active = (q.building_now || 0) + (q.grading_now || 0);
      const wait = waitText(q.wait_24h && q.wait_24h.median_s);
      bits.push("door " + q.door_state + (active ? " · " + active + " running" : "") + (wait ? " · " + wait : ""));
    }
    return bits.length ? bits.join(" · ") : null;
  }

  function cardMetricsStrip(board, king) {
    if (!king) {
      if (board && board.phase === "PRE_FIRST_RELEASE") {
        return h("p", {class: "hint"}, board.launch ? "No hotkey graded yet" : "First scores after the first release");
      }
      if (board && board.launch && board.launch.counts && board.launch.counts.graded > 0) {
        return h("p", {class: "hint"}, board.launch.counts.graded + " hotkeys graded, no leader yet" + (best(board) !== null ? ". Best total " + total(best(board)) : ""));
      }
      return board && board.launch ? beatBlock(board) : null;
    }
    const f = board && board.launch ? beatFacts(board) : null;
    return h("div", {class: "bcard-metrics"},
      h("div", {class: "bcard-mcol"},
        h("div", {class: "bcard-mhead"},
          h("span", {class: "eyebrow"}, "King"),
          h("span", {class: "key"}, shortKey(king.hotkey), crown("king"))),
        isNum(king.value) ? h("span", {class: "bcard-mval"}, total(king.value)) : null),
      f && f.value ? h("div", {class: "bcard-mcol is-beat"},
        h("span", {class: "eyebrow"}, "Score to beat"),
        h("span", {class: "bcard-mval is-beat-val" + (f.pending ? " is-pending" : "")}, f.pending ? f.value : "> " + f.value)) : null);
  }

  function systemBoardCard(entry, board, showClass, panel, feesDoc) {
    setPlaces(board);
    if (!entry.slug) return h("div", {class: "card board-card"}, eyebrow("Feed refused"), h("p", {class: "fail"}, words(entry.code)));
    const cid = entry.challenge ? entry.challenge.id : "";
    const meta = stageMetaOf(cid) || {pin: "[MOD]", role: "Active Challenge", isTwin: false, cardDesc: ""};
    const phase = board ? PHASES[board.phase] || [words(board.phase), ""] : null;
    const king = board && board.king;
    const feeBk = boardFeeBucket(entry.slug, feesDoc);
    const ver = (entry.challenge && entry.challenge.version) || (board && board.challenge && board.challenge.version) || "";
    const slotMeta = [ver ? "v" + ver : null].filter(Boolean).join(" · ");
    const frontier = cardFrontierLine(board);
    const telemetry = cardTelemetryLine(board, feeBk, panel);
    return h("a", {class: meta.isTwin ? "card board-card sys-bcard is-twin" : "card board-card sys-bcard", href: boardHref(entry.slug)},
      h("div", {class: "bcard-rolebar"},
        h("span", {class: "bcard-role-left"}, h("span", {class: "bcard-role-pin"}, meta.pin), meta.role),
        slotMeta ? h("span", null, slotMeta) : null),
      h("div", {class: "bcard-inner"},
        h("div", {class: "board-card-head"},
          h("h3", null, nameOf(cid)),
          h("div", {class: "chips"},
            showClass ? chip(entry.device_class || "no device class", "chip-plain") : null,
            phase ? chip(phase[0], phase[1]) : null)),
        meta.cardDesc ? h("p", {class: "bcard-desc"}, meta.cardDesc) : aboutLine(cid),
        cardMetricsStrip(board, king),
        frontier || telemetry ? h("div", {class: "bcard-foot"},
          frontier ? h("p", {class: "bcard-frontier"}, frontier) : null,
          telemetry ? h("p", {class: "bcard-tele"}, telemetry) : null) : null,
        entry.state !== "ACCEPTED" ? h("p", {class: "fail"}, "Newest feed refused: " + words(entry.code)) : null));
  }

  function systemTwinBannerCard(entry, board, showClass, panel, feesDoc) {
    setPlaces(board);
    const cid = entry.challenge ? entry.challenge.id : "";
    const meta = stageMetaOf(cid) || STAGE_CATALOG["coupled-actuator-nextstate-twin"];
    const phase = board ? PHASES[board.phase] || [words(board.phase), ""] : null;
    const king = board && board.king;
    const feeBk = boardFeeBucket(entry.slug, feesDoc);
    const ver = (entry.challenge && entry.challenge.version) || (board && board.challenge && board.challenge.version) || "";
    const slotMeta = [ver ? "v" + ver : null, meta.spec || null].filter(Boolean).join(" · ");
    const frontier = cardFrontierLine(board);
    const telemetry = cardTelemetryLine(board, feeBk, panel);
    return h("a", {class: "card board-card sys-bcard is-twin twin-banner", href: boardHref(entry.slug)},
      h("div", {class: "bcard-rolebar"},
        h("span", {class: "bcard-role-left"}, h("span", {class: "bcard-role-pin"}, meta.pin), meta.role + " · Integrates Stages [01]–[04]"),
        slotMeta ? h("span", null, slotMeta) : null),
      h("div", {class: "twin-banner-grid"},
        h("div", {class: "twin-banner-left"},
          h("div", {class: "board-card-head"},
            h("div", {class: "twin-title-row"},
              h("h3", null, nameOf(cid)),
              phase ? chip(phase[0], phase[1]) : null,
              showClass ? chip(entry.device_class || "no device class", "chip-plain") : null)),
          h("p", {class: "bcard-desc"}, meta.cardDesc || meta.fitText),
          frontier || telemetry ? h("div", {class: "bcard-foot"},
            frontier ? h("p", {class: "bcard-frontier"}, frontier) : null,
            telemetry ? h("p", {class: "bcard-tele"}, telemetry) : null) : null,
          entry.state !== "ACCEPTED" ? h("p", {class: "fail"}, "Newest feed refused: " + words(entry.code)) : null),
        h("div", {class: "twin-banner-right"},
          cardMetricsStrip(board, king))));
  }

  function systemSection(sysKey, entries, boards, queues, feesDoc, totalBoards, showClass) {
    if (!entries.length) return null;
    const def = SYSTEM_DEFS[sysKey];
    const orderIdx = id => {
      const idx = def.cardOrderIds.indexOf(id);
      return idx >= 0 ? idx : 50 + cardOrder(id);
    };
    const sorted = entries.slice().sort((a, b) => {
      const ia = a.challenge ? a.challenge.id : "";
      const ib = b.challenge ? b.challenge.id : "";
      return (orderIdx(ia) - orderIdx(ib)) || nameOf(ia).localeCompare(nameOf(ib));
    });
    const byId = {};
    for (const e of sorted) if (e.challenge && e.challenge.id && !byId[e.challenge.id]) byId[e.challenge.id] = e;
    const specOf = e => (e.challenge && (stageMetaOf(e.challenge.id) || {}).spec) || "";
    const twinCount = sorted.filter(e => specOf(e) === "StateSpaceSpec").length;
    const policyCount = sorted.filter(e => specOf(e) === "PolicySpec").length;
    const compCount = sorted.length - twinCount - policyCount;
    const structLabel = [
      twinCount ? twinCount + (twinCount === 1 ? " State-Space Twin" : " State-Space Twins") : null,
      policyCount ? policyCount + (policyCount === 1 ? " Supervisor Policy" : " Supervisor Policies") : null,
      compCount ? compCount + (sysKey === "cooling" ? (compCount === 1 ? " Coupled Component" : " Coupled Components") : (compCount === 1 ? " Drivetrain Stage" : " Drivetrain Stages")) : null,
    ].filter(Boolean).join(" + ");

    const flowNodes = sysKey === "cooling"
      ? [
          flowStepSingle("package-warpage-tim-mechanics", byId, boards),
          byId["cowos-pinfin-jet-coldplate"] ? portArrow("↓ couples contact resistance ", "tim_contact_out: r_contact (K·m²/W)", " into ", "die_thermal_in", "") : null,
          byId["cowos-pinfin-jet-coldplate"] ? flowStepSingle("cowos-pinfin-jet-coldplate", byId, boards) : null,
          byId["ai-coldplate-nextstate-twin"] ? portArrow("↻ closed-loop ", "50 × 0.10 s", " transient thermal-hydraulic state evolution", null, "") : null,
          byId["ai-coldplate-nextstate-twin"] ? flowStepSingle("ai-coldplate-nextstate-twin", byId, boards) : null,
          byId["rack-cdu-manifold-uqd-maldistribution"] ? flowStepSingle("rack-cdu-manifold-uqd-maldistribution", byId, boards) : null,
          byId["two-phase-microchannel-boiling-coldplate"] ? flowStepSingle("two-phase-microchannel-boiling-coldplate", byId, boards) : null,
          byId["high-speed-centrifugal-refrigerant-impeller"] ? flowStepSingle("high-speed-centrifugal-refrigerant-impeller", byId, boards) : null,
          byId["dripless-quick-disconnect-poppet-cavitation"] ? flowStepSingle("dripless-quick-disconnect-poppet-cavitation", byId, boards) : null,
          byId["chiplet-qdeim-thermal-pump-policy"] ? flowStepSingle("chiplet-qdeim-thermal-pump-policy", byId, boards) : null,
          byId["thermo-elastic-wafer-chuck-and-laser-optics"] ? flowStepSingle("thermo-elastic-wafer-chuck-and-laser-optics", byId, boards) : null,
          byId["two-phase-vapor-chamber-wick-spreader"] ? flowStepSingle("two-phase-vapor-chamber-wick-spreader", byId, boards) : null,
        ]
      : [
          byId["qdd-3d-endwinding-and-ac-slot-eddy"] ? flowStepPairedStator(byId, boards) : (byId["electric-motor-magnetics"] ? flowStepSingle("electric-motor-magnetics", byId, boards) : null),
          (byId["qdd-3d-endwinding-and-ac-slot-eddy"] || byId["electric-motor-magnetics"]) ? portArrow("↓ electrical drive ", "phase_drive_in → slot_ac_em_out", " · rotor drives cam ", "wavegen_wrench_in", "") : null,
          byId["strainwave-flexspline-mechanics"] ? flowStepSingle("strainwave-flexspline-mechanics", byId, boards) : null,
          byId["cycloidal-gear-tooth-elastohydrodynamic-contact"] ? flowStepSingle("cycloidal-gear-tooth-elastohydrodynamic-contact", byId, boards) : null,
          (byId["strainwave-flexspline-mechanics"] && byId["f08-ribbed-bracket"]) ? portArrow("↓ joint reaction wrench ", "flexspline_wrench_out (N, N·m)", " anchored into chassis mount", null, "") : null,
          byId["f08-ribbed-bracket"] ? flowStepSingle("f08-ribbed-bracket", byId, boards) : null,
          byId["bolted-flange-contact-fretting-mechanics"] ? flowStepSingle("bolted-flange-contact-fretting-mechanics", byId, boards) : null,
          byId["sintered-ag-sic-die-attach-delamination"] ? flowStepSingle("sintered-ag-sic-die-attach-delamination", byId, boards) : null,
          byId["sic-power-inverter-electrothermal-busbar"] ? flowStepSingle("sic-power-inverter-electrothermal-busbar", byId, boards) : null,
          byId["evtol-dclink-film-capacitor-ripple-thermal"] ? flowStepSingle("evtol-dclink-film-capacitor-ripple-thermal", byId, boards) : null,
          byId["coupled-actuator-nextstate-twin"] ? flowStepSingle("coupled-actuator-nextstate-twin", byId, boards) : null,
          byId["cross-roller-bearing-tilt-contact"] ? flowStepSingle("cross-roller-bearing-tilt-contact", byId, boards) : null,
          byId["qdd-active-notch-thermal-simplex-policy"] ? flowStepSingle("qdd-active-notch-thermal-simplex-policy", byId, boards) : null,
        ];

    let cardsTree;
    if (sysKey === "actuator" && sorted.length >= 3 && sorted[0].challenge && (stageMetaOf(sorted[0].challenge.id) || {}).isBanner) {
      const lead = sorted[0];
      const rest = sorted.slice(1);
      cardsTree = [
        systemTwinBannerCard(lead, lead.slug ? (boards || {})[lead.slug] : null, showClass, lead.slug ? (queues || {})[lead.slug] : null, feesDoc),
        h("div", {class: "sys-cards-2"}, rest.map(e => systemBoardCard(e, e.slug ? (boards || {})[e.slug] : null, showClass, e.slug ? (queues || {})[e.slug] : null, feesDoc))),
      ];
    } else {
      const gridCls = sorted.length === 3 ? "sys-cards-3" : sorted.length === 2 || sorted.length === 4 ? "sys-cards-2" : "board-grid";
      cardsTree = h("div", {class: gridCls}, sorted.map(e => systemBoardCard(e, e.slug ? (boards || {})[e.slug] : null, showClass, e.slug ? (queues || {})[e.slug] : null, feesDoc)));
    }

    return h("div", {id: def.domId, class: "sys-tab-pane"},
      h("section", {class: "sys-section", "aria-labelledby": def.domId + "-boards-title"},
        h("div", {class: "block-head sys-section-head"},
          h("h2", {id: def.domId + "-boards-title"}, "Challenge Leaderboards"),
          h("div", {class: "sys-bp-badges"},
            chip(def.tabLabel, sysKey === "cooling" ? "chip-sys-red" : "chip-label"),
            chip(sorted.length + (sorted.length === 1 ? " Live Challenge" : " Live Challenges"), "chip-plain"))),
        cardsTree),
      h("section", {class: "sys-section sys-learn-section", "aria-labelledby": def.domId + "-learn-title"},
        h("div", {class: "block-head sys-section-head"},
          h("h2", {id: def.domId + "-learn-title"}, "Learn More About The System They're Improving"),
          structLabel ? h("div", {class: "sys-bp-badges"}, chip(structLabel, "chip-plain")) : null),
        h("div", {class: sysKey === "cooling" ? "sys-blueprint is-cooling" : "sys-blueprint"},
          h("div", {class: "sys-bp-head"},
            h("div", {class: "sys-bp-copy"},
              h("p", {class: "eyebrow section-label"}, def.eyebrow),
              h("div", {class: "sys-bp-title"}, def.title),
              h("p", null, def.summary))),
          h("div", {class: "sys-bp-body"},
            h("div", {class: "sys-diagram-pane"},
              h("div", {class: "pane-caption"}, h("span", null, def.diagramLeft), h("span", null, def.diagramRight)),
              sysKey === "cooling" ? coolingStackSvg() : actuatorDrivetrainSvg()),
            h("div", {class: "sys-flow-pane"},
              h("div", {class: "pane-caption"}, h("span", null, def.flowLeft), h("span", null, "Click any stage to open")),
              flowNodes)))));
  }

  const COUNT_WORDS = ["Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve"];
  function homePage(index, boards, ctx) {
    const c = ctx || {};
    const listed = index.boards.filter(e => !c.net || !e.slug || netOf(e, (boards || {})[e.slug]) === c.net);
    const useSystems = !index.fixture && c.net !== "testnet"
      && listed.length >= 2
      && listed.some(e => e.slug && labelsOf(e, (boards || {})[e.slug]).includes("MAINNET") && systemKeyOf(e.challenge && e.challenge.id));

    if (useSystems) {
      const showClass = classChipShown(index.boards.map(b => b.device_class));
      const coolingEntries = [];
      const actuatorEntries = [];
      const extraEntries = [];
      for (const e of listed) {
        const sk = e.challenge ? systemKeyOf(e.challenge.id) : null;
        if (sk === "cooling") coolingEntries.push(e);
        else if (sk === "actuator") actuatorEntries.push(e);
        else extraEntries.push(e);
      }
      let activeSys = c.sys === "actuator" ? "actuator" : "cooling";
      if (activeSys === "cooling" && !coolingEntries.length && actuatorEntries.length) activeSys = "actuator";
      if (activeSys === "actuator" && !actuatorEntries.length && coolingEntries.length) activeSys = "cooling";
      const burn = subnetBurnPanel(index, boards, c.fees, Object.assign({}, c, {sys: activeSys}));
      const nWord = COUNT_WORDS[listed.length] || String(listed.length);
      const uDesigns = uniqueDesigns(index, boards);
      const sysTabs = coolingEntries.length && actuatorEntries.length
        ? h("div", {class: "actions sys-tabs", role: "group", "aria-label": "System design"},
            [["cooling", SYSTEM_DEFS.cooling.tabLabel], ["actuator", SYSTEM_DEFS.actuator.tabLabel]].map(([key, label]) => {
              const on = activeSys === key;
              return h("a", {
                class: on ? "btn btn-primary sys-tab is-on" : "btn sys-tab",
                href: "#/" + key,
                "aria-current": on ? "page" : null,
              }, label);
            }))
        : null;
      const introLeft = h("div", {class: "intro-main"},
        h("p", {class: "eyebrow section-label"}, "Carbon Subnet 116 · Blind Physics Evaluation"),
        h("h1", null, "Leaders by System Design"),
        h("p", {class: "lede"}, nWord + " live JAX physics challenges modeling two real hardware systems — AI data-center chip liquid cooling and robotic joint actuators — rebuilt from scratch on validator GPUs and graded blind against reference physics."),
        h("div", {class: "chips intro-specs"},
          chip("Weights re-set daily", "chip-label"),
          chip("2.25 γ ($2.25) / 0.0125 τ Submission Fee", "chip-plain"),
          chip("Pure-JAX v3.2 · Sealed 3D Exams", "chip-plain"),
          isNum(uDesigns) && uDesigns > 0 ? chip(uDesigns.toLocaleString("en-US") + " Unique Models Graded", "chip-plain") : null),
        sysTabs);
      const activeEntries = activeSys === "actuator" ? actuatorEntries : coolingEntries;
      return h("div", {class: "page"},
        burn ? h("section", {class: "intro intro-with-burn"}, introLeft, burn) : h("section", {class: "intro"}, introLeft.children),
        networkStrip(c.network),
        systemSection(activeSys, activeEntries, boards, c.queues, c.fees, listed.length, showClass),
        extraEntries.length ? h("section", {id: "sys-extra", class: "sys-section", "aria-labelledby": "sys-extra-title"},
          h("div", {class: "block-head"}, h("h2", {id: "sys-extra-title"}, "Additional Active Challenges")),
          h("div", {class: "board-grid"}, extraEntries.map(e => homeCard(e, e.slug ? (boards || {})[e.slug] : null, showClass, e.slug ? (queues || {})[e.slug] : null)))) : null);
    }

    const burn = subnetBurnPanel(index, boards, c.fees, c);

    const introLeft = h("div", {class: "intro-main"},
      h("p", {class: "eyebrow section-label"}, "Carbon subnet"),
      h("h1", null, "Leaders by Challenge"),
      h("p", {class: "lede"}, "Each board is one Challenge on one device class, drawn from the Carbon Validator's signed score feed. CPU and GPU results are never ranked together."),
      h("div", {class: "actions"}, h("a", {class: "btn btn-primary", href: "#/mine"}, "How to mine"), SHOWCASE ? h("a", {class: "btn", href: "#/showcase"}, "Design showcase") : null));
    return h("div", {class: "page"},
      burn ? h("section", {class: "intro intro-with-burn"}, introLeft, burn) : h("section", {class: "intro"}, introLeft.children),
      networkStrip(c.network),
      index.fixture ? h("p", {class: "notice"}, h("strong", null, "Fixture data. "), "These boards are synthetic, made to build and test the page. They are not results of any model or Challenge.") : null,
      index.boards.length || Object.keys(NAMES).length
        ? h("div", {class: "board-grid"}, homeCards(index, boards, c.queues, c.net))
        : h("p", {class: "empty"}, "Launching soon on Carbon's test network. No board is published yet; each Challenge appears here, with its leader and the score to beat, as soon as the validator publishes it."));
  }

  function minePage() {
    const step = (n, title, body, extra) => h("li", {class: "step"}, h("span", {class: "step-n", "aria-hidden": "true"}, n), h("div", null, h("h3", null, title), h("p", null, body), extra || null));
    const named = Object.keys(NAMES).sort((a, b) => (cardOrder(a) - cardOrder(b)) || NAMES[a].localeCompare(NAMES[b])).map(k => NAMES[k]);
    const liveLine = named.length
      ? named.join(", ") + " run live on mainnet (subnet 116) with starter kits under kits/."
      : "Every active Challenge board published by the subnet 116 validator appears on Boards with its starter kit under kits/.";
    return h("div", {class: "page"},
      h("p", {class: "eyebrow section-label"}, "How to mine"),
      h("h1", null, "From a clean machine to your first submission"),
      h("p", {class: "lede"}, "You build smooth pure-JAX physics surrogates and state-space twins on your own machine. Carbon never holds your keys. " + liveLine),
      h("ol", {class: "steps"},
        step("1", "Check your machine", "Linux x86-64 (or Windows WSL2), Python 3.11+ with JAX, and 16 GB RAM. A local GPU is optional; the validator builds on data-center GPUs."),
        step("2", "Install and preflight", "Clone Carbon and run preflight on any starter kit under kits/.",
          h("pre", {class: "cmd"}, h("code", null, "git clone https://github.com/carbonphysicsai/Carbon.git ~/carbon && cd ~/carbon && python3 -B -m carbon.jax_exam_v3.cli preflight --spec-dir kits --challenge high-speed-centrifugal-refrigerant-impeller --version 1.0 --kit kits/impeller-template-1.0"))),
        step("3", "Practice locally", "Edit recipe_v3.py locally: free, no wallet needed. Preflight checks budgets, smooth-Jaxpr ops, gradients, laws and uncertainty calibration."),
        step("4", "Submit", "Register a hotkey on subnet 116, export your envelope, sign locally, and submit to the Challenge door. The validator rebuilds from scratch and grades on a sealed exam."),
        step("5", "Find yourself", "Your hotkey appears on the board once graded. Beat the leader by the margin while passing every gate to take the crown.")),
      h("div", {class: "actions"},
        h("a", {class: "btn btn-primary", href: LINKS.guide}, "The full mining guide"),
        h("a", {class: "btn", href: LINKS.launchpad}, "Launchpad (miner MCP) docs"),
        h("a", {class: "btn", href: "#/"}, "Boards")));
  }

  // Plain text only: no date and no hidden value.
  function updatesPage(index, doc) {
    const u = isObject(doc) ? doc : {};
    const texts = v => (Array.isArray(v) ? v.filter(s => typeof s === "string") : []);
    const objects = v => (Array.isArray(v) ? v.filter(isObject) : []);
    const items = v => texts(v).length ? h("ul", {class: "updates"}, texts(v).map(s => h("li", null, s))) : h("p", {class: "hint"}, "None right now.");
    const part = (name, title, ...kids) => section(name, {class: "block", "aria-labelledby": name + "-title"},
      h("div", {class: "block-head"}, h("h2", {id: name + "-title"}, title)), kids);
    const cards = objects(u.challenges).filter(c => typeof c.id === "string").map(c => {
      const live = index.boards.filter(e => e.slug && e.challenge && e.challenge.id === c.id);
      return h("article", {class: "card", "data-challenge": c.id}, h("h3", null, nameOf(c.id)),
        live.length ? live.map(e => h("p", null, h("a", {href: boardHref(e.slug)}, "Live: " + nameOf(c.id) + " " + e.challenge.version))) : h("p", {class: "hint"}, "No live board yet."),
        objects(c.next).filter(n => typeof n.version === "string").map(n => [h("h4", null, "Next: " + nameOf(c.id) + " " + n.version), texts([u.next_label]).map(s => h("p", {class: "hint"}, s)), items(n.changes)]));
    });
    return h("div", {class: "page"},
      h("p", {class: "eyebrow section-label"}, "Updates"),
      h("h1", null, "What changes on each Challenge"),
      texts([u.incident]).map(s => h("p", {class: "notice", role: "status", "data-incident": "1"}, s)),
      texts([u.intro]).map(s => h("p", {class: "lede"}, s)),
      part("challenges", "By Challenge", h("div", {class: "board-grid"}, cards)),
      part("every-version", "In every new version", items(u.every_version)),
      part("fixes", "Recent fixes and changes", items(u.fixes)),
      part("known-issues", "Known issues", items(u.known_issues)),
      part("faq", "Questions", objects(u.faq).filter(f => typeof f.q === "string").map(f => [h("h3", null, f.q), texts(f.a).map(s => h("p", null, s))])));
  }

  // Dedicated Greek Alpha glyph wrapper so bold Montreal and uppercase labels never render Latin `a`/`A`.
  function alphaSym() { return h("span", {class: "alpha-sym"}, "α"); }
  function alphaQty(prefix, suffix) {
    return suffix ? [String(prefix) + " ", alphaSym(), String(suffix)] : [String(prefix) + " ", alphaSym()];
  }
  function wrapAlpha(text) {
    const parts = String(text || "").split("\u03b1");
    return parts.length === 1 ? parts[0] : parts.reduce((acc, p, i) => (i ? acc.concat([alphaSym(), p]) : [p]), []);
  }
  function fmtComma(v, digits) {
    const d = digits === undefined ? 2 : digits;
    return (Number(v) || 0).toLocaleString("en-US", {minimumFractionDigits: d, maximumFractionDigits: d});
  }

  // ---- Miner Hold Bonus (#/miner-bonus) ----
  // Verified against carbon/rewards/waterfall.py + mainnet-winner-v11.json (hold_mode: "lot_vest_v1"):
  //   - Stage 1 (Prove): prove_lock_epochs = 600 (Days 1–30, 0 bonus drip while base staking yield accrues)
  //   - Stage 2 (Drip): drip_epochs = 1200 (Days 31–90, +50% bonus α streamed every ~72m; unpaid capped balance carries over)
  //   - Stage 3 (Complete): hold_window_epochs = 1800 (Day 90, full +50% Miner Hold Bonus completed in self-custody)
  //   - 20% Penalty-Free GPU Cost Allowance: free_sell_bps = 2000 (0–20% sold keeps full +50% rate on held Crown),
  //     linear taper (50% - S) / 30% from 20% to 50% sold, 0% (forfeited) at >= 50% sold; no clawback of prior paid drips
  //   - Chronological LIFO + Option A bonus harvest: paid Hold Bonus harvests first penalty-free; reign_gap_epochs = 40 (~48h)
  //   - Hold Bonus epoch cap: 40% of anchored challenge pool (funded from active-King post-24h decay; unpaid drips carry over)
  const MINER_BONUS_CONFIG = {
    netuid: 116,
    holdMode: "lot_vest_v1",
    blocksPerEpoch: 360,
    epochsPerDay: 20,
    proveLockEpochs: 600,
    proveLockDays: 30,
    dripEpochs: 1200,
    dripDays: 60,
    holdWindowEpochs: 1800,
    holdWindowDays: 90,
    holdEpochCapPct: 40,
    windowBonusRateBps: 5000,
    freeSellBps: 2000,
    zeroBonusSoldBps: 5000,
    reignGapEpochs: 40,
    graduationDays: 90,
    rewardsSourceUrl: "https://github.com/carbonphysicsai/Carbon/tree/main/carbon/rewards",
    // Protocol ceiling at 1.0 α/block SN116 emission & 41% miner share (overridden live by /api/miner-bonus.json).
    defaultMaxDailyPoolAlpha: 1180.8,
  };

  // Shared single-source-of-truth Miner Hold Bonus calculator (matches waterfall.py lot_vest_v1 100%).
  function computeMinerHoldMetrics(raw) {
    const cfg = MINER_BONUS_CONFIG;
    const crownAlpha = Math.max(0, Number(raw && raw.crownEarnedAlpha) || 0);
    const soldPct = Math.max(0, Math.min(100, Number(raw && raw.soldPct) || 0));
    const epochs = Math.max(0, Math.min(cfg.holdWindowEpochs, Math.round(Number(raw && raw.epochsCompleted) || 0)));
    const proveEpochsDone = Math.min(cfg.proveLockEpochs, epochs);
    const proveEpochsLeft = cfg.proveLockEpochs - proveEpochsDone;
    const dripEpochsDone = Math.max(0, Math.min(cfg.dripEpochs, epochs - cfg.proveLockEpochs));
    const dripEpochsLeft = cfg.dripEpochs - dripEpochsDone;
    const proveDaysDone = Math.min(cfg.proveLockDays, Math.floor(proveEpochsDone / cfg.epochsPerDay));
    const proveDaysLeft = Math.max(0, cfg.proveLockDays - proveDaysDone);
    const dripDaysDone = Math.min(cfg.dripDays, Math.floor(dripEpochsDone / cfg.epochsPerDay));
    const dripDaysLeft = Math.max(0, cfg.dripDays - dripDaysDone);
    const remainingEpochs = cfg.holdWindowEpochs - epochs;
    const minDays = Math.floor(epochs / cfg.epochsPerDay);
    const holdDays = Math.max(minDays, Math.round(Number(raw && raw.holdDays) || minDays));
    const windowDay = Math.min(cfg.holdWindowDays, holdDays);
    const freePct = cfg.freeSellBps / 100;
    const cutoffPct = cfg.zeroBonusSoldBps / 100;
    const maxBonusPct = cfg.windowBonusRateBps / 100;
    const retainedRatio = 1 - soldPct / 100;
    const inGpuAllowance = soldPct > 0 && soldPct <= freePct;
    const rateKeepRatio = soldPct >= cutoffPct
      ? 0
      : soldPct <= freePct
        ? 1
        : Math.max(0, (cutoffPct - soldPct) / (cutoffPct - freePct));
    const payoutKeepRatio = retainedRatio * rateKeepRatio;
    const effectiveRateOnHeldPct = maxBonusPct * rateKeepRatio;
    const maxWindowBonusAlpha = crownAlpha * (maxBonusPct / 100);
    const retainedCrownAlpha = crownAlpha * retainedRatio;
    const eligibleMaxBonusAlpha = retainedCrownAlpha * (maxBonusPct / 100);
    const totalKeptBonusAlpha = maxWindowBonusAlpha * payoutKeepRatio;
    const ratePenaltyAlpha = Math.max(0, eligibleMaxBonusAlpha - totalKeptBonusAlpha);
    const forfeitedAlpha = maxWindowBonusAlpha - totalKeptBonusAlpha;
    const dripFrac = cfg.dripEpochs > 0 ? dripEpochsDone / cfg.dripEpochs : 0;
    const dumped = soldPct >= cutoffPct;
    const bankedBonusAlpha = dumped ? 0 : totalKeptBonusAlpha * dripFrac;
    const pendingBonusAlpha = dumped ? 0 : totalKeptBonusAlpha * (1 - dripFrac);
    const retainedBonusAlpha = bankedBonusAlpha;
    const retainedStakeAlpha = retainedCrownAlpha + retainedBonusAlpha;
    const fullFinishStakeAlpha = retainedCrownAlpha + totalKeptBonusAlpha;
    const daysToGraduation = Math.max(0, cfg.graduationDays - holdDays);
    const daysToDripStart = Math.max(0, cfg.proveLockDays - holdDays);
    const dripDone = !dumped && epochs >= cfg.holdWindowEpochs;
    const graduated = !dumped && (holdDays >= cfg.graduationDays || dripDone);
    const phase = dumped
      ? "forfeited"
      : graduated
        ? "completed"
        : epochs < cfg.proveLockEpochs
          ? "proving"
          : "dripping";
    return {
      id: String(raw && raw.id || raw && raw.hotkey || raw && raw.coldkey || ""),
      uid: isNum(raw && raw.uid) ? Number(raw.uid) : null,
      presetOrder: Number(raw && raw.presetOrder) || 99,
      presetLabel: raw && raw.presetLabel ? String(raw.presetLabel) : null,
      hotkey: String(raw && raw.hotkey || ""),
      coldkey: String(raw && raw.coldkey || ""),
      challenge: String(raw && raw.challenge || "Motor Magnetics"),
      isCrown: Boolean(raw && raw.isCrown),
      crownEarnedAlpha: crownAlpha,
      liveStakeAlpha: isNum(raw && raw.liveStakeAlpha) ? Number(raw.liveStakeAlpha) : retainedStakeAlpha,
      incentivePct: isNum(raw && raw.incentivePct) ? Number(raw.incentivePct) : null,
      emissionPerEpochAlpha: isNum(raw && raw.emissionPerEpochAlpha) ? Number(raw.emissionPerEpochAlpha) : null,
      soldPct,
      inGpuAllowance,
      epochsCompleted: epochs,
      proveEpochsDone,
      proveEpochsLeft,
      dripEpochsDone,
      dripEpochsLeft,
      proveDaysDone,
      proveDaysLeft,
      dripDaysDone,
      dripDaysLeft,
      remainingEpochs,
      holdDays,
      windowDay,
      daysToDripStart,
      phase,
      dripDone,
      retainedRatio,
      rateKeepRatio,
      rateKeepPct: rateKeepRatio * 100,
      payoutKeepPct: payoutKeepRatio * 100,
      effectiveBonusPct: effectiveRateOnHeldPct,
      maxWindowBonusAlpha,
      eligibleMaxBonusAlpha,
      totalKeptBonusAlpha,
      ratePenaltyAlpha,
      bankedBonusAlpha,
      pendingBonusAlpha,
      forfeitedAlpha,
      retainedCrownAlpha,
      retainedBonusAlpha,
      retainedStakeAlpha,
      fullFinishStakeAlpha,
      daysToGraduation,
      graduated,
    };
  }

  function buildMinerBonusModel(doc) {
    const liveBlock = isObject(doc) && isObject(doc.minerBonus) && Array.isArray(doc.minerBonus.miners) ? doc.minerBonus : null;
    const sourceRows = liveBlock ? liveBlock.miners.filter(isObject) : [];
    const rows = sourceRows.map(computeMinerHoldMetrics);
    const orderedForPresets = rows.slice().sort((a, b) => (
      ((a.soldPct >= 50 ? 1 : 0) - (b.soldPct >= 50 ? 1 : 0)) ||
      ((b.isCrown ? 1 : 0) - (a.isCrown ? 1 : 0)) ||
      (b.pendingBonusAlpha - a.pendingBonusAlpha) ||
      (b.crownEarnedAlpha - a.crownEarnedAlpha)
    ));
    const activePresets = orderedForPresets.filter(r => r.soldPct < 50).slice(0, 6);
    const presetPool = activePresets.length ? activePresets : orderedForPresets.slice(0, 4);
    const presets = presetPool.map(r => ({
      ...r,
      presetLabel: r.presetLabel || (r.challenge + (r.uid !== null ? " · UID " + r.uid : "") + " (" + fmt(r.soldPct, 0) + "% sold)"),
    }));
    const freePct = MINER_BONUS_CONFIG.freeSellBps / 100;
    const derivedForfeited = rows.reduce((acc, r) => acc + r.forfeitedAlpha, 0);
    const derivedFullRateCount = rows.filter(r => r.soldPct <= freePct).length;
    const dailyPoolAlpha = liveBlock && isNum(liveBlock.dailyBonusPoolAlpha) ? liveBlock.dailyBonusPoolAlpha : null;
    const maxDailyBonusCeilingAlpha = liveBlock && isNum(liveBlock.maxDailyBonusCeilingAlpha)
      ? liveBlock.maxDailyBonusCeilingAlpha
      : MINER_BONUS_CONFIG.defaultMaxDailyPoolAlpha;
    const forfeitedAlpha = liveBlock && isNum(liveBlock.forfeitedTotalAlpha) ? liveBlock.forfeitedTotalAlpha : derivedForfeited;
    const fullRateMiners = liveBlock && Number.isInteger(liveBlock.minersAtFullRate)
      ? liveBlock.minersAtFullRate
      : liveBlock && Number.isInteger(liveBlock.minersAtFullHold)
        ? liveBlock.minersAtFullHold
        : derivedFullRateCount;
    const snapshotBlock = isObject(doc) && isNum(doc.snapshotBlock) ? doc.snapshotBlock : null;
    const currentEpoch = isObject(doc) && isNum(doc.currentEpoch) ? doc.currentEpoch : null;
    const livePollOk = Boolean(isObject(doc) && (doc.livePollOk || liveBlock));
    return {
      livePollOk,
      snapshotBlock,
      currentEpoch,
      dailyPoolAlpha,
      maxDailyBonusCeilingAlpha,
      forfeitedAlpha,
      fullHoldMiners: fullRateMiners,
      rows,
      presets,
    };
  }

  function minerMilestoneBar(m) {
    const cfg = MINER_BONUS_CONFIG;
    const units = Math.max(0, Math.min(900, Math.round((m.epochsCompleted / cfg.holdWindowEpochs) * 900)));
    const dumped = m.soldPct >= 50;
    const fillCls = dumped
      ? "mb-ms-muted"
      : (m.graduated || m.dripDone)
        ? "mb-ms-green"
        : m.phase === "proving"
          ? "mb-ms-prove"
          : "mb-ms-red";
    const stops = [
      m.crownEarnedAlpha > 0,
      !dumped && m.epochsCompleted >= cfg.proveLockEpochs,
      !dumped && m.epochsCompleted >= (cfg.proveLockEpochs + cfg.dripEpochs / 2),
      !dumped && (m.graduated || m.dripDone),
    ];
    const leadMain = m.phase === "proving"
      ? "DAY " + m.proveDaysDone + " / 30 PROVING"
      : m.phase === "forfeited"
        ? "DAY " + m.holdDays + " / 90 FORFEITED"
        : m.graduated
          ? "DAY " + m.holdDays + " / 90 COMPLETE"
          : "DAY " + m.holdDays + " / 90 DRIPPING";
    const leadSec = m.phase === "proving"
      ? " (" + m.proveDaysLeft + "d until 60-day drip starts)"
      : m.phase === "forfeited"
        ? " (>=50% sold)"
        : " (Day " + m.dripDaysDone + " / 60 of bonus drip" + (m.dripDaysLeft > 0 ? " · " + m.dripDaysLeft + "d left" : " · +50% paid") + ")";
    const rightNote = dumped
      ? "0% bonus (>=50% sold)"
      : m.soldPct === 0
        ? "◆ 100% bonus rate (+50% over Days 31–90)"
        : m.inGpuAllowance
          ? "◆ 100% rate (within 20% GPU allowance)"
          : fmt(m.rateKeepPct, 0) + "% rate (+" + fmt(m.effectiveBonusPct, 0) + "% on held crown)";
    return h("div", {class: "mb-ms-wrap"},
      h("div", {class: "mb-ms-head"},
        h("span", {class: "mb-ms-lead"},
          h("b", null, leadMain),
          h("span", {class: "mb-ms-sec"}, leadSec)),
        h("span", null, rightNote)),
      h("div", {class: "mb-ms-coord"},
        h("div", {class: "mb-ms-rail-wrap"},
          h("svg", {viewBox: "0 0 900 4", preserveAspectRatio: "none", class: "mb-ms-svg", "aria-hidden": "true"},
            h("rect", {x: 0, y: 0, width: 900, height: 4, class: "mb-ms-rail"}),
            h("rect", {x: 0, y: 0, width: units, height: 4, class: fillCls})),
          stops.map((done, idx) => h("span", {
            class: "mb-diamond mb-pos-" + idx + (done ? ((idx === 3 && m.soldPct <= 20) ? " is-green" : " is-done") : ""),
            "aria-hidden": "true",
          }))),
        h("div", {class: "mb-ms-labels"},
          h("span", {class: "mb-ms-lbl mb-pos-0"}, "Crown Won"),
          h("span", {class: "mb-ms-lbl mb-pos-1"}, h("b", null, "Day 30 (Drip Starts)")),
          h("span", {class: "mb-ms-lbl mb-pos-2"}, "Day 60 (Half Paid)"),
          h("span", {class: "mb-ms-lbl mb-pos-3"}, h("b", null, "Day 90 (+50% Complete)")))));
  }

  function copyIconButton(value, label) {
    return h("button", {
      type: "button",
      class: "mb-copy-icon",
      "data-copy-icon": value,
      "aria-label": "Copy " + label,
      title: "Copy " + label,
    }, h("svg", {viewBox: "0 0 16 16", class: "mb-copy-svg", "aria-hidden": "true"},
      h("rect", {x: 5, y: 5, width: 9, height: 9}),
      h("path", {d: "M3 11H2V2h9v1"})));
  }

  function findMinerMatch(model, rawQuery, presetId) {
    const q = String(rawQuery || "").trim();
    if (q) {
      const low = q.toLowerCase();
      const hit = model.rows.find(r => (r.hotkey && (r.hotkey.toLowerCase().includes(low) || shortKey(r.hotkey).toLowerCase() === low))
        || r.coldkey.toLowerCase().includes(low)
        || shortKey(r.coldkey).toLowerCase() === low);
      return {query: q, match: hit || null};
    }
    const preset = model.presets.find(p => p.id === presetId) || model.rows.find(r => r.id === presetId) || model.presets[0] || model.rows[0];
    return {query: "", match: preset || null};
  }

  function minerRetentionStrip(m) {
    if (m.graduated) {
      return h("div", {class: "mb-retention is-grad"},
        h("span", null, "◆ 90-day schedule complete (+", fmtComma(m.bankedBonusAlpha, 2), " ", alphaSym(), " Miner Hold Bonus paid in self-custody)."));
    }
    const simLink = h("button", {
      type: "button",
      class: "mb-ret-link",
      "data-mb-sim-from-miner": m.hotkey || m.coldkey,
    }, "Simulate a sale →");
    if (m.soldPct <= 20 && m.pendingBonusAlpha > 0) {
      const sim35 = computeMinerHoldMetrics({
        crownEarnedAlpha: m.crownEarnedAlpha,
        soldPct: 35,
        epochsCompleted: m.epochsCompleted,
        holdDays: m.holdDays,
      });
      const lostPending = Math.max(0, m.pendingBonusAlpha - sim35.pendingBonusAlpha);
      return h("div", {class: "mb-retention"},
        h("span", {class: "mb-ret-warn"},
          "Up to 20% sold is GPU-cost penalty-free. Selling 35% today cuts bonus rate by 50% (−" + fmtComma(lostPending, 2) + " ", alphaSym(), " pending lost)."),
        simLink);
    }
    if (m.soldPct < 50) {
      return h("div", {class: "mb-retention"},
        h("span", {class: "mb-ret-warn"},
          "Above 20% GPU allowance (" + fmt(m.soldPct, 0) + "% sold). Selling to 50%+ forfeits remaining bonus (−" + fmtComma(m.pendingBonusAlpha, 2) + " ", alphaSym(), ") with zero clawback of paid drips."),
        simLink);
    }
    return h("div", {class: "mb-retention"},
      h("span", {class: "mb-ret-warn"},
        "Reign bonus forfeited at >= 50% sold (−" + fmtComma(m.forfeitedAlpha, 2) + " ", alphaSym(), " unearned). Paid drips stay yours; future Crown Reigns start clean."),
      simLink);
  }

  function minerCheckResultCard(model, rawQuery, presetId, liveLookup) {
    const {query, match} = findMinerMatch(model, rawQuery, presetId);
    if (query && !match) {
      const validKey = /^[1-9A-HJ-NP-Za-km-z]{46,50}$/.test(query) || /^0x[0-9a-fA-F]{64}$/.test(query);
      if (liveLookup && liveLookup.query === query && liveLookup.registeredOnSn116) {
        return h("div", {class: "card mb-card"},
          h("div", {class: "mb-card-head"},
            h("div", {class: "chips"},
              h("span", {class: "mb-key-pill", title: liveLookup.hotkey}, "Hotkey " + shortKey(liveLookup.hotkey), copyIconButton(liveLookup.hotkey, "hotkey")),
              h("span", {class: "mb-key-pill", title: liveLookup.coldkey}, "Coldkey " + shortKey(liveLookup.coldkey), copyIconButton(liveLookup.coldkey, "coldkey")),
              chip("SN116 UID " + liveLookup.uid, "chip-plain")),
            chip(liveLookup.isExcludedProtocolKey ? "Protocol Vault Key" : "No Active Crown Reign", "chip-plain")),
          h("p", {class: "notice"},
            "Live Finney SN116 stake: ", h("strong", null, alphaQty(fmtComma(liveLookup.liveStakeAlpha, 2))),
            " · Incentive: ", fmt(liveLookup.incentivePct, 2), "%. ",
            "No active Challenge Crown Hold Bonus Reign is recorded for this key yet. Switch to Sell-Impact Simulator above to model any Crown position."));
      }
      return h("div", {class: "card"},
        h("p", {class: "notice"},
          h("strong", null, validKey ? "No active or recent 90-day Crown bonus record for this key. " : "Enter a valid SS58 hotkey or coldkey (5...). "),
          "Switch to Sell-Impact Simulator above to model any Crown position."));
    }
    if (!match) {
      return h("div", {class: "card"},
        h("p", {class: "notice"},
          h("strong", null, model.livePollOk ? "No active Challenge Crown Hold Bonus positions on Subnet 116 yet. " : "Connecting to live Finney SN116 telemetry… "),
          "Use the Sell-Impact Simulator tab above to model any Crown position."));
    }
    const m = match;
    const statusChip = m.graduated
      ? chip("◆ +50% Complete", "chip-green")
      : m.soldPct >= 50
        ? chip("Bonus Forfeited (>=50% Sold)", "chip-warn")
        : m.phase === "proving"
          ? chip("◆ Proving 30d (+" + fmt(m.effectiveBonusPct, 0) + "% Queued)", "chip-plain")
          : m.dripDone
            ? chip("◆ +50% Paid · Day " + m.holdDays + " / 90", "chip-green")
            : chip("◆ Dripping +" + fmt(m.effectiveBonusPct, 0) + "% Bonus", "chip-label");
    const pendingSub = m.phase === "proving"
      ? ["Drip starts Day 31 (" + m.proveDaysLeft + "d left · 0 ", alphaSym(), " paid yet)"]
      : m.phase === "dripping"
        ? [m.dripDaysLeft + "d left · +" + fmtComma(m.bankedBonusAlpha, 2) + " ", alphaSym(), " paid"]
        : m.soldPct >= 50
          ? "Reign forfeited at >= 50% sold"
          : "60-day drip completed (Days 31–90)";
    const forfeitCls = m.forfeitedAlpha > 0 ? "text-red" : "mb-muted-zero";
    const forfeitSub = m.soldPct === 0
      ? "◆ 0% sold · Full +50% bonus rate"
      : m.inGpuAllowance
        ? fmt(m.soldPct, 1) + "% sold · Within 20% GPU allowance (+50% on held)"
        : fmt(m.soldPct, 1) + "% sold · Tapered above 20% GPU allowance";
    return h("div", {class: "card mb-card mb-hero-right"},
      h("div", {class: "mb-card-head"},
        h("div", {class: "chips"},
          m.hotkey ? h("span", {class: "mb-key-pill", title: m.hotkey}, "Hotkey " + shortKey(m.hotkey), copyIconButton(m.hotkey, "hotkey")) : null,
          h("span", {class: "mb-key-pill", title: m.coldkey}, "Coldkey " + shortKey(m.coldkey), copyIconButton(m.coldkey, "coldkey")),
          m.isCrown ? chip("Active Crown", "chip-live") : chip(m.challenge, "chip-plain")),
        h("div", {class: "chips"},
          statusChip,
          h("button", {type: "button", class: "mb-btn-sm", "data-mb-share": m.hotkey || m.coldkey}, "Share card"))),
      minerMilestoneBar(m),
      h("dl", {class: "mb-grid-4"},
        h("div", {class: "mb-cell"},
          h("dt", null, "Pending bonus"),
          h("dd", {class: (m.pendingBonusAlpha > 0 || (m.soldPct < 50 && m.bankedBonusAlpha > 0)) ? "status-green" : "mb-muted-zero"},
            m.pendingBonusAlpha > 0
              ? alphaQty("+" + fmtComma(m.pendingBonusAlpha, 2))
              : m.soldPct >= 50
                ? alphaQty("0.00")
                : alphaQty("+" + fmtComma(m.bankedBonusAlpha, 2), " paid")),
          h("dd", {class: "note"}, pendingSub)),
        h("div", {class: "mb-cell"},
          h("dt", null, "Bonus forfeited"),
          h("dd", {class: forfeitCls},
            m.forfeitedAlpha > 0 ? alphaQty("−" + fmtComma(m.forfeitedAlpha, 2)) : alphaQty("0.00")),
          h("dd", {class: "note"}, forfeitSub)),
        h("div", {class: "mb-cell"},
          h("dt", null, "90-day schedule"),
          h("dd", {class: m.graduated ? "status-green" : m.soldPct >= 50 ? "text-red" : null}, m.graduated ? "◆ +50% Complete" : m.soldPct >= 50 ? "Forfeited" : "Completes in " + m.daysToGraduation + "d"),
          h("dd", {class: "note"}, m.soldPct >= 50 ? "Sold >= 50% · Future Crown wins start clean" : "Day " + m.holdDays + " / 90 · Zero lockups · Self-custody")),
        h("div", {class: "mb-cell"},
          h("dt", null, "Retained mined stake"),
          h("dd", null, alphaQty(fmtComma(m.soldPct >= 50 ? m.liveStakeAlpha : m.retainedStakeAlpha, 2))),
          h("dd", {class: "note"}, m.soldPct >= 50
            ? ["Live SN116 stake · " + fmtComma(m.crownEarnedAlpha, 2) + " ", alphaSym(), " crown earned · " + m.challenge]
            : [fmtComma(m.retainedCrownAlpha, 2) + " ", alphaSym(), " crown + " + fmtComma(m.retainedBonusAlpha, 2) + " ", alphaSym(), " paid bonus · " + m.challenge]))),
      minerRetentionStrip(m));
  }

  function minerCheckPanel(model, st) {
    const query = String(st.query || "");
    const activePreset = query.trim() ? "" : (st.presetId || (model.presets[0] && model.presets[0].id) || "");
    return h("div", {class: "mb-inspector"},
      h("div", {class: "mb-lookup-row"},
        h("label", {for: "mb-lookup-input", class: "sr-only"}, "Paste miner SS58 hotkey or coldkey"),
        h("input", {
          id: "mb-lookup-input",
          type: "search",
          class: "mb-lookup-input",
          value: query || null,
          placeholder: "Paste miner SS58 hotkey or coldkey (5...) · read-only, no wallet connect",
          autocomplete: "off",
          spellcheck: "false",
          "data-mb-lookup": "1",
        }),
        h("button", {type: "button", class: "btn btn-primary mb-check-btn", "data-mb-check-submit": "1"}, "Check")),
      model.presets.length ? h("div", {class: "mb-examples", role: "group", "aria-label": "Active Subnet 116 Crown miners"},
        h("span", {class: "mb-examples-lbl"}, "Active Crowns:"),
        model.presets.map(p => h("button", {
          type: "button",
          class: "mb-ex-chip",
          "data-mb-preset": p.id,
          "aria-pressed": p.id === activePreset ? "true" : "false",
        }, p.presetLabel))) : null,
      h("div", {id: "mb-check-result"}, minerCheckResultCard(model, query, activePreset, st.liveLookup || null)));
  }

  function minerSimResultCard(crownAlpha, soldPct, epochsCompleted) {
    const cfg = MINER_BONUS_CONFIG;
    const ep = Math.max(0, Math.min(cfg.holdWindowEpochs, Number(epochsCompleted) || 0));
    const baseFull = computeMinerHoldMetrics({crownEarnedAlpha: crownAlpha, soldPct: 0, epochsCompleted: ep, holdDays: 90});
    const sim = computeMinerHoldMetrics({crownEarnedAlpha: crownAlpha, soldPct, epochsCompleted: ep, holdDays: 90});
    const keptWidth = Math.max(0, Math.min(100, Math.round(sim.payoutKeepPct)));
    const lostWidth = 100 - keptWidth;
    const remainingKept = sim.pendingBonusAlpha;
    const remainingForfeited = Math.max(0, baseFull.pendingBonusAlpha - sim.pendingBonusAlpha);
    const showKept = ep > 0 ? remainingKept : sim.totalKeptBonusAlpha;
    const showLost = ep > 0 ? remainingForfeited : sim.forfeitedAlpha;
    const rateCls = sim.soldPct <= 20 ? "status-green" : "text-red";
    const lostCls = showLost > 0 ? "text-red" : "mb-muted-zero";
    const simHead = ep > 0
      ? "MID-SCHEDULE SALE IMPACT (" + (sim.phase === "proving"
        ? sim.proveDaysLeft + "D PROVE + 60D DRIP LEFT"
        : sim.dripDaysLeft + "D DRIP LEFT · NO CLAWBACK") + ")"
      : "90-DAY MINER HOLD BONUS PROJECTION (PROVE 30D -> DRIP 60D)";
    return h("div", {class: "card mb-card mb-hero-left"},
      h("div", {class: "mb-card-head"},
        h("span", {class: "eyebrow"}, simHead),
        h("div", {class: "chips"},
          ep > 0 ? h("button", {type: "button", class: "mb-btn-sm", "data-mb-sim-reset-ep": "1"}, "Full 90d schedule") : null,
          chip("20% GPU allowance · Zero lockups", "chip-plain"))),
      h("div", {class: "mb-split-box"},
        h("svg", {viewBox: "0 0 100 10", preserveAspectRatio: "none", class: "mb-split-svg", role: "img", "aria-label": "Kept vs forfeited Miner Hold Bonus"},
          h("rect", {x: 0, y: 0, width: keptWidth, height: 10, class: "mb-split-kept"}),
          h("rect", {x: keptWidth, y: 0, width: lostWidth, height: 10, class: "mb-split-lost"})),
        h("div", {class: "mb-split-meta"},
          h("span", null, "◆ 60d bonus kept (Days 31–90): " + fmt(sim.payoutKeepPct, 1) + "% (+" + fmtComma(showKept, 2) + " ", alphaSym(), ")"),
          h("span", null, (sim.inGpuAllowance ? "Unearned on sold crown: " : "Bonus forfeited on sale: ") + fmt(100 - sim.payoutKeepPct, 1) + "% (−" + fmtComma(showLost, 2) + " ", alphaSym(), ")"))),
      h("dl", {class: "mb-grid-4"},
        h("div", {class: "mb-cell"},
          h("dt", null, "Bonus rate on held"),
          h("dd", {class: rateCls}, "+" + fmt(sim.effectiveBonusPct, 1) + "%"),
          h("dd", {class: "note"}, sim.soldPct === 0
            ? "0% sold · Full +50% rate"
            : sim.inGpuAllowance
              ? fmt(sim.soldPct, 0) + "% sold · Within 20% GPU allowance (0% taper)"
              : sim.soldPct < 50
                ? fmt(sim.soldPct, 0) + "% sold · " + fmt(sim.rateKeepPct, 0) + "% rate (linear taper)"
                : ">=50% sold · Reign forfeited")),
        h("div", {class: "mb-cell"},
          h("dt", null, ep > 0 ? "Pending bonus kept" : "60d bonus kept"),
          h("dd", {class: showKept > 0 ? "status-green" : "mb-muted-zero"}, alphaQty("+" + fmtComma(showKept, 2))),
          h("dd", {class: "note"}, [fmtComma(sim.retainedCrownAlpha, 2) + " ", alphaSym(), " held crown · Paid Days 31–90"])),
        h("div", {class: "mb-cell"},
          h("dt", null, "Bonus forfeited"),
          h("dd", {class: lostCls},
            showLost > 0 ? alphaQty("−" + fmtComma(showLost, 2)) : alphaQty("0.00")),
          h("dd", {class: "note"}, sim.soldPct === 0
            ? "◆ Zero forfeiture at 0% sold"
            : sim.inGpuAllowance
              ? "0% taper penalty · Sold crown earns no bonus"
              : ["Incl. −" + fmtComma(sim.ratePenaltyAlpha, 2) + " ", alphaSym(), " taper penalty · Zero clawback"])),
        h("div", {class: "mb-cell"},
          h("dt", null, "Day-90 total stake"),
          h("dd", {class: sim.fullFinishStakeAlpha > 0 ? "status-green" : null},
            alphaQty(fmtComma(sim.fullFinishStakeAlpha, 2))),
          h("dd", {class: "note"}, [fmtComma(sim.retainedCrownAlpha, 2) + " ", alphaSym(), " held + " + fmtComma(sim.totalKeptBonusAlpha, 2) + " ", alphaSym(), " bonus"]))),
      h("div", {class: "mb-card-foot"},
        h("button", {type: "button", class: "mb-link-btn", "data-mb-modal": "rules"}, "Full rules & math (20% GPU allowance · 40% cap · LIFO) ↗")));
  }

  function minerSimPanel(st) {
    const crownAlpha = isNum(st.simCrownAlpha) ? st.simCrownAlpha : 1000;
    const soldPct = isNum(st.simSoldPct) ? st.simSoldPct : 35;
    const simEpochs = isNum(st.simEpochs) ? st.simEpochs : 0;
    const crownPresets = [500, 1000, 2500, 5000];
    const soldPresets = [[0, "0% Sold"], [20, "20% GPU Free"], [35, "35% Sold"], [50, "50%+ Sold"]];
    return h("div", {class: "mb-inspector"},
      h("div", {class: "mb-sim-bar"},
        h("label", {for: "mb-sim-crown", class: "eyebrow"}, "Crown earned:"),
        h("div", {class: "mb-sim-group"},
          h("input", {
            id: "mb-sim-crown",
            type: "number",
            min: "50",
            max: "100000",
            step: "50",
            value: String(crownAlpha),
            class: "mb-sim-num",
            "data-mb-sim-crown": "1",
          }),
          alphaSym()),
        h("div", {class: "chips"}, crownPresets.map(amt => h("button", {
          type: "button",
          class: "mb-ex-chip",
          "data-mb-crown-preset": String(amt),
          "aria-pressed": amt === crownAlpha ? "true" : "false",
        }, fmtComma(amt, 0), " ", alphaSym()))),
        h("div", {class: "mb-slider-wrap"},
          h("label", {for: "mb-sim-slider", class: "eyebrow"}, "Sold:"),
          h("input", {
            id: "mb-sim-slider",
            type: "range",
            min: "0",
            max: "60",
            step: "1",
            value: String(soldPct),
            "data-mb-sim-slider": "1",
          }),
          h("span", {id: "mb-sim-sold-lbl", class: "mb-slider-val"}, (soldPct >= 50 ? ">=50" : String(soldPct)) + "% sold")),
        h("div", {class: "chips"}, soldPresets.map(([pct, label]) => h("button", {
          type: "button",
          class: "mb-ex-chip",
          "data-mb-sold-preset": String(pct),
          "aria-pressed": (pct === 50 ? soldPct >= 50 : soldPct === pct) ? "true" : "false",
        }, label)))),
      h("div", {id: "mb-sim-result"}, minerSimResultCard(crownAlpha, soldPct, simEpochs)));
  }

  function minerInspectorSection(model, st) {
    const tab = st.tab === "sim" ? "sim" : "check";
    return section("miner-inspector", {class: "block", id: "mb-inspector-wrap", "aria-labelledby": "mb-insp-title"},
      h("div", {class: "block-head"},
        h("h2", {id: "mb-insp-title"}, "Check a Miner Bonus"),
        h("div", {class: "mb-seg", role: "tablist", "aria-label": "Inspector mode"},
          h("button", {type: "button", role: "tab", class: "mb-seg-btn", "data-mb-tab": "check", "aria-selected": tab === "check" ? "true" : "false"}, "Check Miner Bonus"),
          h("button", {type: "button", role: "tab", class: "mb-seg-btn", "data-mb-tab": "sim", "aria-selected": tab === "sim" ? "true" : "false"}, "Sell-Impact Simulator"))),
      tab === "check" ? minerCheckPanel(model, st) : minerSimPanel(st));
  }

  function sortMinerRows(rows, sortBy) {
    const copy = rows.slice();
    copy.sort((a, b) => {
      if (sortBy === "held") {
        if (b.rateKeepRatio !== a.rateKeepRatio) return b.rateKeepRatio - a.rateKeepRatio;
        if (a.soldPct !== b.soldPct) return a.soldPct - b.soldPct;
        return (b.pendingBonusAlpha + b.bankedBonusAlpha) - (a.pendingBonusAlpha + a.bankedBonusAlpha);
      }
      if (sortBy === "day90") {
        if (b.holdDays !== a.holdDays) return b.holdDays - a.holdDays;
        return b.retainedStakeAlpha - a.retainedStakeAlpha;
      }
      if (sortBy === "forfeited") {
        if (b.forfeitedAlpha !== a.forfeitedAlpha) return b.forfeitedAlpha - a.forfeitedAlpha;
        return b.soldPct - a.soldPct;
      }
      if (b.pendingBonusAlpha !== a.pendingBonusAlpha) return b.pendingBonusAlpha - a.pendingBonusAlpha;
      return b.bankedBonusAlpha - a.bankedBonusAlpha;
    });
    return copy;
  }

  function minerLeaderboardBlock(model, st) {
    const cfg = MINER_BONUS_CONFIG;
    const sortBy = st.sortBy || "pending";
    const sorted = sortMinerRows(model.rows, sortBy);
    const ranked = sorted.map((row, idx) => ({row, globalRank: idx + 1}));
    let pinnedEntry = null;
    if (!st.pinnedCleared) {
      if (st.pinnedHotkey) {
        pinnedEntry = ranked.find(x => (x.row.hotkey || x.row.coldkey) === st.pinnedHotkey) || null;
      } else {
        const loaded = findMinerMatch(model, st.query, st.presetId).match;
        if (loaded) pinnedEntry = ranked.find(x => (x.row.hotkey || x.row.coldkey) === (loaded.hotkey || loaded.coldkey)) || null;
      }
    }
    const sortOptions = [
      ["pending", "Pending Bonus"],
      ["held", "Full +50% Rate"],
      ["day90", "Nearest Day 90"],
      ["forfeited", "Most Forfeited"],
    ];
    const rows = ranked.map(({row: r, globalRank}) => {
      const dumped = r.soldPct >= 50;
      const pct = dumped
        ? 0
        : r.dripDone
          ? 100
          : r.phase === "proving"
            ? Math.min(100, Math.round((r.proveEpochsDone / cfg.proveLockEpochs) * 100))
            : Math.min(100, Math.round((r.dripEpochsDone / cfg.dripEpochs) * 100));
      const progLabel = dumped
        ? "Forfeited"
        : r.dripDone
          ? "60 / 60d"
          : r.phase === "proving"
            ? "Prove " + r.proveDaysDone + "/30d"
            : "Drip " + r.dripDaysDone + "/60d";
      const progCls = dumped
        ? "mb-ms-muted"
        : (r.graduated || r.dripDone)
          ? "mb-ms-green"
          : r.phase === "proving"
            ? "mb-ms-prove"
            : "mb-ms-red";
      const rowKey = r.hotkey || r.coldkey;
      const isPin = Boolean(pinnedEntry && (pinnedEntry.row.hotkey || pinnedEntry.row.coldkey) === rowKey);
      const rowCls = [globalRank === 1 ? "is-king" : "", isPin ? "is-mb-pin" : ""].filter(Boolean).join(" ") || null;
      const soldCls = r.soldPct === 0 ? "status-green" : "text-red";
      const soldRateSub = r.soldPct >= 50
        ? "0% rate (forfeited)"
        : r.soldPct === 0
          ? "+50% bonus rate"
          : r.inGpuAllowance
            ? "+50% (GPU free)"
            : "+" + fmt(r.effectiveBonusPct, 0) + "% (" + fmt(r.rateKeepPct, 0) + "% rate)";
      return h("tr", {class: rowCls, "data-mb-pick": rowKey},
        h("td", {class: "num rank"}, "#" + globalRank),
        h("td", null,
          h("span", {class: "key", title: r.hotkey || r.coldkey}, r.hotkey ? shortKey(r.hotkey) : shortKey(r.coldkey)),
          r.isCrown ? h("span", {class: "crown-tag"}, "crown") : null,
          h("span", {class: "mb-subline key", title: r.coldkey}, "CK " + shortKey(r.coldkey))),
        h("td", null,
          h("span", null, r.challenge),
          h("span", {class: "mb-subline"}, fmtComma(r.crownEarnedAlpha, 0) + " ", alphaSym(), " crown")),
        h("td", null,
          h("span", {class: soldCls},
            r.soldPct === 0 ? "◆ 0.0% sold" : fmt(r.soldPct, 1) + "% sold"),
          h("span", {class: "mb-subline"}, soldRateSub)),
        h("td", {class: "mb-prog-cell"},
          h("div", {class: "mb-prog-meta"}, h("b", null, progLabel), h("span", null, pct + "%")),
          h("svg", {viewBox: "0 0 100 6", preserveAspectRatio: "none", class: "mb-prog-svg", "aria-hidden": "true"},
            h("rect", {x: 0, y: 0, width: pct, height: 6, class: progCls}))),
        h("td", {class: "num"},
          r.pendingBonusAlpha > 0
            ? h("strong", {class: "mono status-green"}, alphaQty("+" + fmtComma(r.pendingBonusAlpha, 2)))
            : h("span", {class: r.soldPct >= 50 ? "mono mb-muted-zero" : "mono status-green"}, r.soldPct >= 50 ? alphaQty("0.00") : alphaQty("+" + fmtComma(r.bankedBonusAlpha, 2), " paid")),
          h("span", {class: "mb-subline"}, r.phase === "proving"
            ? "Drip in " + r.proveDaysLeft + "d"
            : r.phase === "dripping"
              ? r.dripDaysLeft + "d left"
              : r.soldPct >= 50
                ? "Forfeited"
                : "60d paid")),
        h("td", {class: "num"},
          h("span", {class: r.forfeitedAlpha > 0 ? "mono text-red" : "mono mb-muted-zero"},
            r.forfeitedAlpha > 0 ? alphaQty("−" + fmtComma(r.forfeitedAlpha, 2)) : alphaQty("0.00"))),
        h("td", {class: "num"},
          h("span", {
            class: r.graduated ? "mono status-green" : r.soldPct >= 50 ? "mono mb-muted-zero" : "mono",
          }, r.graduated ? "◆ Complete" : r.soldPct >= 50 ? "Forfeited" : "In " + r.daysToGraduation + "d"),
          h("span", {class: "mb-subline"}, r.soldPct >= 50 ? "Streak reset" : "Day " + r.holdDays + " / 90")));
    });

    return section("miner-leaderboard", {class: "block", id: "mb-leaderboard-wrap", "aria-labelledby": "mb-lb-title"},
      h("div", {class: "block-head"},
        h("h2", {id: "mb-lb-title"}, "Miner Hold Bonus Leaderboard"),
        h("div", {class: "mb-seg mb-seg-compact", role: "group", "aria-label": "Sort miner leaderboard"},
          sortOptions.map(([key, label]) => h("button", {
            type: "button",
            class: "mb-seg-btn",
            "data-mb-sort": key,
            "aria-pressed": sortBy === key ? "true" : "false",
          }, label)))),
      pinnedEntry ? h("div", {class: "mb-pin-bar"},
        h("span", null,
          h("b", null, "◆ Pinned miner: "),
          shortKey(pinnedEntry.row.hotkey || pinnedEntry.row.coldkey),
          " · Rank #" + pinnedEntry.globalRank + " · ",
          pinnedEntry.row.soldPct >= 50
            ? "Bonus Forfeited (" + fmt(pinnedEntry.row.soldPct, 0) + "% sold)"
            : pinnedEntry.row.pendingBonusAlpha > 0
              ? alphaQty("+" + fmtComma(pinnedEntry.row.pendingBonusAlpha, 2), " pending")
              : (pinnedEntry.row.graduated ? "◆ Day-90 Complete" : "In " + pinnedEntry.row.daysToGraduation + "d to Day 90"),
          pinnedEntry.row.soldPct >= 50 ? "" : " · Day " + pinnedEntry.row.holdDays + " / 90"),
        h("button", {type: "button", class: "mb-btn-sm", "data-mb-clear": "1"}, "Clear")) : null,
      rows.length
        ? table("Subnet 116 Miner Hold Bonus Standings", [
          ["Rank", "num"],
          ["Miner"],
          ["Challenge"],
          ["Sold / Rate"],
          ["Prove / Drip"],
          ["Pending Bonus", "num"],
          ["Forfeited", "num"],
          ["Day-90 Status", "num"],
        ], rows, {id: "mb-table"})
        : h("p", {class: "empty"}, model.livePollOk
          ? "No active Challenge Crown Hold Bonus reigns on Subnet 116 yet. Active winners appear here automatically from live Finney state."
          : "Loading live Subnet 116 on-chain standings from Finney…"),
      h("p", {class: "hint"},
        "Click any miner row to inspect its 90-day Prove 30 -> Drip 60 schedule above. Chronological LIFO blocks market-bought ",
        alphaSym(),
        " from masking sales while paid Hold Bonus drips harvest penalty-free."));
  }

  function minerRulesModalTree(focusTopic) {
    const cfg = MINER_BONUS_CONFIG;
    const sim20 = computeMinerHoldMetrics({crownEarnedAlpha: 1000, soldPct: 20, epochsCompleted: 0, holdDays: 90});
    const sim35 = computeMinerHoldMetrics({crownEarnedAlpha: 1000, soldPct: 35, epochsCompleted: 0, holdDays: 90});
    const isRouting = focusTopic === "routing";
    return h("div", {
      id: "mb-modal-backdrop",
      class: "mb-modal-backdrop",
      role: "dialog",
      "aria-modal": "true",
      "aria-labelledby": "mb-modal-title",
      "data-mb-backdrop": "1",
    },
      h("div", {class: "mb-modal-card"},
        h("div", {class: "mb-card-head"},
          h("div", null,
            eyebrow(isRouting ? "Subnet 116 · Epoch Cap & Carryover Mechanics" : "Subnet 116 · Verified Settlement Mechanics (lot_vest_v1)"),
            h("h2", {id: "mb-modal-title"}, isRouting ? "How the 40% epoch cap & carryover work" : "Full rules & math")),
          h("button", {type: "button", class: "mb-btn-sm", "data-mb-modal-close": "1", "aria-label": "Close modal"}, "Close ✕")),
        h("div", {class: "mb-rules-grid"},
          h("section", {class: !isRouting ? "mb-rule-box is-focus" : "mb-rule-box"},
            h("span", {class: "mb-rule-kicker"}, "01 · PROVE 30 -> DRIP 60"),
            h("h3", null, "+50% Over 1,200 Drip Epochs (Days 31–90)"),
            h("p", null,
              "Each epoch's Crown credit creates a dated lot. ",
              h("b", null, "Days 1–30 (" + cfg.proveLockEpochs + " epochs)"),
              " prove conviction at 0 bonus drip while base staking yield accrues. Starting Day 31, surviving lots stream ",
              h("b", null, "+50% bonus ", alphaSym()),
              " over ",
              h("b", null, "60 days (" + fmtComma(cfg.dripEpochs, 0) + " epochs)"),
              " at ~72m per epoch. Bonus ",
              alphaSym(),
              " never compounds into Hold Bonus principal, and unpaid capped drips carry forward past Day 90 until 100% paid.")),
          h("section", {class: !isRouting ? "mb-rule-box is-focus" : "mb-rule-box"},
            h("span", {class: "mb-rule-kicker"}, "02 · 20% GPU ALLOWANCE & LIFO"),
            h("h3", null, "0–20% Penalty-Free · 20–50% Linear Taper"),
            h("p", null,
              "Consecutive wins within " + cfg.reignGapEpochs + " epochs (~48h) share one Crown Reign with a ",
              h("b", null, "20% GPU Cost Allowance"),
              ". Selling 0–20% keeps the full +50% rate on retained Crown (20% sold of 1,000 ",
              alphaSym(),
              " keeps +" + fmtComma(sim20.totalKeptBonusAlpha, 2) + " ",
              alphaSym(),
              " on " + fmtComma(sim20.retainedCrownAlpha, 0) + " ",
              alphaSym(),
              " held). Above 20%, rate tapers linearly to 0% at >= 50% sold (35% sold cuts rate to +" + fmt(sim35.effectiveBonusPct, 0) + "%: +" + fmtComma(sim35.totalKeptBonusAlpha, 2) + " ",
              alphaSym(),
              " kept, −" + fmtComma(sim35.forfeitedAlpha, 2) + " ",
              alphaSym(),
              " forfeited). Paid bonus harvests first penalty-free; remaining sells use chronological LIFO.")),
          h("section", {class: isRouting ? "mb-rule-box is-focus" : "mb-rule-box"},
            h("span", {class: "mb-rule-kicker"}, "03 · 40% EPOCH CAP & CARRYOVER"),
            h("h3", null, "Post-24h Decay Pool & Full Carryover"),
            h("p", null,
              "Miner Hold Bonus has first claim on post-24h active-King decay up to ",
              h("b", null, cfg.holdEpochCapPct + "% of the challenge pool"),
              " each epoch. If multiple holding winners exceed the 40% cap in an epoch, payouts scale pro-rata and every unpaid ",
              alphaSym(),
              " carries forward automatically past Day 90 until 100% of your earned bonus is paid.")),
          h("section", {class: "mb-rule-box"},
            h("span", {class: "mb-rule-kicker"}, "04 · SELF-CUSTODY & ZERO CLAWBACK"),
            h("h3", null, "No Lockups · Validator-Portable Streak"),
            h("p", null,
              "Your mined ",
              alphaSym(),
              " stays in your own coldkey at all times — never deposited into a contract. Already-paid Hold Bonus drips are ",
              h("b", null, "never clawed back"),
              ", switching SN116 validators preserves your streak, and any future Crown Reign separated by >48h starts with a clean 0%-sold slate."))),
        h("div", {class: "mb-modal-foot"},
          h("div", {class: "chips"},
            h("a", {class: "mb-btn-sm", href: cfg.rewardsSourceUrl, rel: "noopener noreferrer"}, "Settlement Source ↗")),
          h("span", null, "Press Esc or click outside to close"))));
  }

  function minerBonusPage(doc, state) {
    const st = isObject(state) ? state : {};
    const model = buildMinerBonusModel(doc);
    const livePill = model.snapshotBlock
      ? chip("Live Finney " + block(model.snapshotBlock), "chip-live")
      : chip("Live Finney SN116", "chip-live");
    const poolActiveNow = model.dailyPoolAlpha !== null && model.dailyPoolAlpha > 0;
    const poolVal = poolActiveNow
      ? ["Up to " + fmtComma(model.dailyPoolAlpha, 0) + " ", alphaSym(), "/d"]
      : ["Up to " + fmtComma(model.maxDailyBonusCeilingAlpha, 0) + " ", alphaSym(), "/d"];
    const poolSub = poolActiveNow
      ? ["Live 40% decay pool (max " + fmtComma(model.maxDailyBonusCeilingAlpha, 0) + " ", alphaSym(), "/d)"]
      : model.dailyPoolAlpha === 0
        ? ["40% decay cap · active crowns in 24h full-share window"]
        : ["Daily ", alphaSym(), " available for holding winners"];
    const forfeitSub = model.forfeitedAlpha > 0
      ? "From >20% early miner sales · zero clawback"
      : "0 early exits · 100% self-custody";

    return h("div", {class: "page"},
      h("section", {class: "intro"},
        h("div", {class: "mb-head-top"},
          h("p", {class: "eyebrow section-label"}, "Subnet 116 · Miner Hold Bonus"),
          h("div", {class: "chips"},
            livePill,
            chip("Zero lockups · Self-custody", "chip-plain"))),
        h("h1", {class: "mb-h1"}, "Win the crown. Retain Alpha. Earn +50% more."),
        h("p", {class: "lede mb-lede"},
          "Hold your mined Subnet 116 Crown ",
          alphaSym(),
          " for 30 days (with a 20% penalty-free GPU cost allowance) to stream +50% bonus ",
          alphaSym(),
          " over Days 31–90. Zero lockups.")),

      h("dl", {class: "mb-kpi-strip", "aria-label": "Miner Hold Bonus telemetry"},
        h("div", {class: "mb-kpi-cell"},
          h("dt", null, "Active miner bonus pool"),
          h("dd", {class: "mb-kpi-val"}, poolVal),
          h("dd", {class: "mb-kpi-sub"}, poolSub)),
        h("div", {class: "mb-kpi-cell"},
          h("dt", null, "Max hold bonus"),
          h("dd", {class: "mb-kpi-val display-red"}, alphaQty("+50% Bonus")),
          h("dd", {class: "mb-kpi-sub"}, "Prove 30d · Paid over 60d (Days 31–90)")),
        h("div", {class: "mb-kpi-cell"},
          h("dt", null, "Early-sell bonus forfeited"),
          h("dd", {class: "mb-kpi-val"}, model.forfeitedAlpha > 0 ? alphaQty("−" + fmtComma(model.forfeitedAlpha, 2)) : alphaQty("0.00")),
          h("dd", {class: "mb-kpi-sub"}, forfeitSub)),
        h("div", {class: "mb-kpi-cell"},
          h("dt", null, "Miners at full +50% rate"),
          h("dd", {class: "mb-kpi-val status-green"}, "◆ " + model.fullHoldMiners + (model.fullHoldMiners === 1 ? " miner" : " miners")),
          h("dd", {class: "mb-kpi-sub"}, "0–20% sold (within GPU cost allowance)"))),

      h("div", {class: "mb-duo"},
        h("article", {class: "card mb-hero-card mb-hero-left"},
          h("div", {class: "mb-card-head"},
            eyebrow("Miner Hold Incentive"),
            chip("20% GPU OPEX Free", "chip-plain")),
          h("h2", null, "The +50% Miner Hold Edge"),
          h("div", {class: "mb-yield-box"},
            h("div", {class: "mb-mult-col"},
              h("span", {class: "mb-mult-num"}, "+50%"),
              h("span", {class: "mb-mult-sub"}, "Extra mined ", alphaSym(), " · Paid Days 31–90")),
            h("div", {class: "mb-rates-col"},
              h("div", {class: "mb-rate-row is-primary"},
                h("span", null, "0–20% Sold (GPU Allowance)"),
                h("span", {class: "mb-rate-val status-green"}, "◆ 100% Bonus Rate")),
              h("div", {class: "mb-rate-row is-base"},
                h("span", null, "20–50% Sold"),
                h("span", {class: "mb-rate-val"}, "Linear Taper")),
              h("div", {class: "mb-rate-row is-base"},
                h("span", null, ">= 50% Sold"),
                h("span", {class: "mb-rate-val mb-forfeit-pill"}, "0% Bonus (Forfeited)")))),
          h("ul", {class: "mb-perk-row", "aria-label": "Miner custody perks"},
            h("li", null, "Prove 30d"),
            h("li", {class: "mb-perk-sep", "aria-hidden": "true"}, "·"),
            h("li", null, "Paid Days 31–90 (~72m)"),
            h("li", {class: "mb-perk-sep", "aria-hidden": "true"}, "·"),
            h("li", null, "Bonus harvest penalty-free")),
          h("div", {class: "mb-card-foot"},
            h("button", {type: "button", class: "mb-link-btn", "data-mb-modal": "rules"},
              "Full rules & math (20% GPU allowance · 40% cap · LIFO) ↗"))),

        h("article", {class: "card mb-hero-card mb-hero-right"},
          h("div", {class: "mb-card-head"},
            eyebrow("90-Day Payout Timeline"),
            chip("◆ Full +50% Paid by Day 90", "chip-green")),
          h("h2", null, "Prove 30 Days. Stream 60 Days."),
          h("ol", {class: "mb-stages"},
            h("li", {class: "mb-stage is-stage0"},
              h("div", {class: "mb-stage-top"}, h("b", null, "Stage 1 · Days 1–30"), h("span", null, "30 Days · Prove")),
              h("p", {class: "mb-stage-desc"},
                "Hold mined Crown ", alphaSym(), " (up to 20% GPU cost allowance) in your own coldkey; 0 bonus drips while base staking yield accrues.")),
            h("li", {class: "mb-stage is-stage1"},
              h("div", {class: "mb-stage-top"}, h("b", null, "Stage 2 · Days 31–90"), h("span", null, "60 Days · +50% Drip")),
              h("p", {class: "mb-stage-desc"},
                "Stream +50% bonus ", alphaSym(), " every ~72m over 60 days; paid Hold Bonus harvests penalty-free and capped drips carry over.")),
            h("li", {class: "mb-stage is-stage2"},
              h("div", {class: "mb-stage-top"}, h("b", null, "Stage 3 · Day 90"), h("span", null, "+50% Complete")),
              h("p", {class: "mb-stage-desc"},
                "Complete your 90-day Crown window with the full +50% Miner Hold Bonus paid in self-custody and base staking yield continuing seamlessly."))),
          h("div", {class: "mb-card-foot"},
            h("button", {type: "button", class: "mb-link-btn", "data-mb-modal": "routing"},
              "How the 40% epoch cap & carryover work ↗")))),

      minerInspectorSection(model, st),
      minerLeaderboardBlock(model, st),

      h("div", {class: "mb-route-bar"},
        h("span", null,
          "Mined ",
          alphaSym(),
          " remains 100% self-custodied in your own Substrate coldkey with zero lockups and zero clawback of paid drips. Verify settlement logic directly in the open-source waterfall module."),
        h("div", {class: "chips"},
          h("button", {type: "button", class: "btn", "data-mb-modal": "rules"}, "Full rules & math"),
          h("a", {class: "btn btn-primary", href: MINER_BONUS_CONFIG.rewardsSourceUrl, rel: "noopener noreferrer"}, "Settlement Source ↗"))));
  }

  function keyShort(board) {
    const key = board && board.feed && board.feed.public_key;
    return typeof key === "string" && key.length > 12 ? key.slice(0, 8) + "…" + key.slice(-4) : null;
  }
  function footerStamp(board, loadedAt) {
    if (!board) return "Verified signed feed";
    const key = keyShort(board) ? " · key " + keyShort(board) : "";
    return "Verified signed feed" + key + " · last verified " + utc(loadedAt);
  }

  const api = {setBeat: on => { BEAT = on; }, nameOf, setNames, sparkFigure, sectionShort, SVG_NS, LINKS, ELIGIBLE, RULES_LINE, MORE, EMPTY_EPOCH, LADDER, REFUSALS, SEALED_GRAIN, PHASES,
    KING_FIELDS, TARGET_FIELDS, RELEASE_FIELDS, ENTRY_FIELDS, NETWORK_FIELDS, keyShort, rotationText, kingMissing, guardText, POSTED,
    h, walk, textOf, mount, places, fmt, toBeat, total, setPlaces, classChipShown, signed, block, shortKey, shortDigest, utcSeconds, utc, span, countdown, parseRoute, boardHref, minerHref, aliasEntry, uniqueDesigns, boardsTotal, designsOf, burnedOf, submissionsTile, feesTile, taoText, labelsOf,
    queueBlock, inQueueText, rulesOk, sectionLabel, sparkline, targetCard, historySpec, finds, rowShown, pagerText, QUEUE_PAGE, boardPage, minerPage, homePage, minePage, updatesPage,
    alphaSym, wrapAlpha, MINER_BONUS_CONFIG, computeMinerHoldMetrics, buildMinerBonusModel, minerRulesModalTree, minerBonusPage, minerCheckPanel, minerSimPanel, minerLeaderboardBlock, networkStrip, footerStamp,
    subnetBurnPanel, challengeBurnPanel, setBurnScope: s => { if (s === "all_time" || s === "exam") BURN_SCOPE = s; }};
  if (typeof module === "object" && module.exports) module.exports = api;
  if (typeof document === "undefined") return;

  // ---- DOM ----
  const app = document.getElementById("app");
  const cache = new Map();
  const CACHE_MS = 60000;
  let ticker = null;
  let currentLoyalty = null;
  let lastGoodFees = null;
  const lastGoodDoorFees = new Map();
  const minerBonusState = {
    tab: "check",
    presetId: "",
    query: "",
    liveLookup: null,
    pinnedHotkey: null,
    pinnedCleared: false,
    simCrownAlpha: 1000,
    simSoldPct: 35,
    simEpochs: 0,
    sortBy: "pending",
  };
  async function lookupMinerKeyLive(rawKey) {
    const q = String(rawKey || "").trim();
    if (!/^[1-9A-HJ-NP-Za-km-z]{46,50}$/.test(q)) {
      minerBonusState.liveLookup = null;
      return;
    }
    const model = buildMinerBonusModel(currentLoyalty);
    if (findMinerMatch(model, q, "").match) {
      minerBonusState.liveLookup = null;
      return;
    }
    try {
      const resp = await fetch("api/miner-bonus.json?key=" + encodeURIComponent(q), {cache: "no-store"});
      if (!resp.ok) return;
      const doc = await resp.json();
      if (minerBonusState.query.trim() === q && doc && doc.keyLookup) {
        minerBonusState.liveLookup = doc.keyLookup;
        const resBox = document.getElementById("mb-check-result");
        if (resBox) resBox.replaceChildren(mount(minerCheckResultCard(buildMinerBonusModel(currentLoyalty), minerBonusState.query, minerBonusState.presetId, minerBonusState.liveLookup), document));
      }
    } catch { /* ignore transient lookup failure */ }
  }

  let activeModalReturnFocus = null;
  function closeMinerModal() {
    const el = document.getElementById("mb-modal-backdrop");
    if (el) el.remove();
    document.removeEventListener("keydown", onMinerModalKey);
    if (activeModalReturnFocus && typeof activeModalReturnFocus.focus === "function") {
      activeModalReturnFocus.focus();
    }
    activeModalReturnFocus = null;
  }
  function onMinerModalKey(e) {
    if (e.key === "Escape") { e.preventDefault(); closeMinerModal(); }
  }
  function attachModalShell(domBackdrop, trigger) {
    closeMinerModal();
    activeModalReturnFocus = trigger || document.activeElement;
    domBackdrop.addEventListener("click", ev => {
      if (ev.target === domBackdrop || (ev.target.closest && ev.target.closest("[data-mb-modal-close]"))) {
        closeMinerModal();
      }
    });
    document.addEventListener("keydown", onMinerModalKey);
    document.body.appendChild(domBackdrop);
    const closeBtn = domBackdrop.querySelector("[data-mb-modal-close]");
    if (closeBtn) closeBtn.focus();
  }
  function openMinerRulesModal(topic, trigger) {
    attachModalShell(mount(minerRulesModalTree(topic), document), trigger);
  }

  function openMinerShareModal(m, trigger) {
    let showFullKeys = false;
    let darkCard = true;
    const tree = h("div", {
      id: "mb-modal-backdrop",
      class: "mb-modal-backdrop",
      role: "dialog",
      "aria-modal": "true",
      "aria-label": "Share Subnet 116 Miner Hold Bonus card",
    },
      h("div", {class: "mb-modal-card"},
        h("div", {class: "mb-card-head"},
          eyebrow("Share Subnet 116 Miner Position"),
          h("button", {type: "button", class: "mb-btn-sm", "data-mb-modal-close": "1"}, "Close ✕")),
        h("canvas", {width: "1200", height: "675", class: "mb-share-canvas", id: "mb-share-canvas"}),
        h("div", {class: "mb-modal-foot"},
          h("div", {class: "chips"},
            h("button", {type: "button", class: "mb-btn-sm", "data-mb-share-mask": "1"}, "Show full keys"),
            h("button", {type: "button", class: "mb-btn-sm", "data-mb-share-theme": "1"}, "Mineral light card")),
          h("button", {type: "button", class: "mb-btn-sm is-solid", "data-mb-share-dl": "1"}, "Download 1200×675 PNG"))));
    const dom = mount(tree, document);
    const canvas = dom.querySelector("#mb-share-canvas");
    const maskBtn = dom.querySelector("[data-mb-share-mask]");
    const themeBtn = dom.querySelector("[data-mb-share-theme]");
    const dlBtn = dom.querySelector("[data-mb-share-dl]");

    function drawCard() {
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      const bg = darkCard ? "#121212" : "#F5F5F0";
      const cardBg = darkCard ? "#1A1A1D" : "#FFFFFF";
      const fg = darkCard ? "#F5F5F0" : "#121212";
      const muted = darkCard ? "#D8D9D4" : "#454547";
      const border = darkCard ? "#2F3035" : "#D8D9D4";
      const red = "#F04F34";
      const green = darkCard ? "#34D399" : "#187A55";

      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, 1200, 675);
      ctx.fillStyle = cardBg;
      ctx.fillRect(44, 44, 1112, 587);
      ctx.strokeStyle = border;
      ctx.lineWidth = 2;
      ctx.strokeRect(44, 44, 1112, 587);
      ctx.fillStyle = red;
      ctx.fillRect(44, 44, 1112, 6);

      ctx.fillStyle = red;
      ctx.beginPath();
      ctx.moveTo(80, 114);
      ctx.lineTo(114, 114);
      ctx.lineTo(111, 90);
      ctx.lineTo(103, 99);
      ctx.lineTo(97, 85);
      ctx.lineTo(91, 99);
      ctx.lineTo(83, 90);
      ctx.closePath();
      ctx.fill();

      ctx.fillStyle = fg;
      ctx.font = "600 30px Montreal, Arial, sans-serif";
      ctx.fillText("CARBON", 128, 112);
      ctx.fillStyle = muted;
      ctx.font = "16px ui-monospace, SFMono-Regular, Menlo, monospace";
      ctx.fillText("SUBNET 116 · MINER HOLD BONUS", 280, 109);

      const badgeTxt = (m.isCrown ? "ACTIVE CROWN · " : "") + m.challenge.toUpperCase();
      ctx.font = "600 14px ui-monospace, SFMono-Regular, Menlo, monospace";
      const bw = ctx.measureText(badgeTxt).width + 32;
      ctx.strokeStyle = m.isCrown ? red : fg;
      ctx.strokeRect(1116 - bw, 82, bw, 38);
      ctx.fillStyle = fg;
      ctx.fillText(badgeTxt, 1116 - bw + 16, 106);

      ctx.fillStyle = border;
      ctx.fillRect(80, 146, 1040, 1);

      ctx.fillStyle = muted;
      ctx.font = "13px ui-monospace, SFMono-Regular, Menlo, monospace";
      ctx.fillText(showFullKeys ? "HOTKEY / COLDKEY" : "MASKED MINER KEYS", 80, 180);
      ctx.fillStyle = fg;
      if (showFullKeys) {
        ctx.font = "15px ui-monospace, SFMono-Regular, Menlo, monospace";
        ctx.fillText("HK " + (m.hotkey || "—"), 80, 206);
        ctx.fillText("CK " + m.coldkey, 80, 230);
      } else {
        ctx.font = "22px ui-monospace, SFMono-Regular, Menlo, monospace";
        ctx.fillText((m.hotkey ? "Hotkey " + shortKey(m.hotkey) + "  ·  " : "") + "Coldkey " + shortKey(m.coldkey), 80, 216);
      }

      ctx.fillStyle = border;
      ctx.fillRect(80, 250, 1040, 1);

      ctx.fillStyle = muted;
      ctx.font = "14px ui-monospace, SFMono-Regular, Menlo, monospace";
      ctx.fillText("HOLD STREAK", 80, 290);
      ctx.fillStyle = m.soldPct === 0 ? green : red;
      ctx.font = "600 56px Montreal, Arial, sans-serif";
      ctx.fillText(m.soldPct === 0 ? "0% Sold" : (fmt(m.soldPct, 0) + "% Sold"), 80, 354);
      ctx.fillStyle = muted;
      ctx.font = "15px ui-monospace, SFMono-Regular, Menlo, monospace";
      ctx.fillText(m.soldPct >= 50 ? "Bonus forfeited" : (m.inGpuAllowance ? "20% GPU allowance (+50%)" : ("+" + fmt(m.effectiveBonusPct, 0) + "% bonus rate")), 80, 384);

      ctx.fillText("DAY PROGRESS", 430, 290);
      ctx.fillStyle = fg;
      ctx.font = "600 56px Montreal, Arial, sans-serif";
      ctx.fillText("Day " + m.holdDays + " / 90", 430, 354);
      ctx.fillStyle = muted;
      ctx.font = "15px ui-monospace, SFMono-Regular, Menlo, monospace";
      ctx.fillText(m.graduated
        ? "◆ +50% Hold Bonus Complete"
        : m.phase === "proving"
          ? ("Proving " + m.proveDaysDone + " / 30d · Drip starts Day 31")
          : ("Dripping " + m.dripDaysDone + " / 60d (Days 31–90)"), 430, 384);

      ctx.fillText("RETAINED MINED STAKE", 790, 290);
      ctx.fillStyle = fg;
      const stakeStr = fmtComma(m.retainedStakeAlpha, 2);
      ctx.font = "600 52px Montreal, Arial, sans-serif";
      ctx.fillText(stakeStr, 790, 354);
      const sw = ctx.measureText(stakeStr).width;
      ctx.font = "42px ui-monospace, SFMono-Regular, Menlo, monospace";
      ctx.fillText(" α", 790 + sw, 354);
      ctx.fillStyle = muted;
      ctx.font = "15px ui-monospace, SFMono-Regular, Menlo, monospace";
      ctx.fillText("+" + fmtComma(m.bankedBonusAlpha + m.pendingBonusAlpha, 2) + " α 60d bonus target", 790, 384);

      const trackX = 80, trackY = 448, trackW = 1040;
      ctx.fillStyle = border;
      ctx.fillRect(trackX, trackY, trackW, 6);
      const prog = Math.min(1, m.epochsCompleted / MINER_BONUS_CONFIG.holdWindowEpochs);
      ctx.fillStyle = m.soldPct >= 50 ? muted : ((m.graduated || m.dripDone) ? green : m.phase === "proving" ? fg : red);
      ctx.fillRect(trackX, trackY, Math.round(trackW * prog), 6);

      const stops = [
        [trackX + 8, true, false, "CROWN WON", 80],
        [trackX + Math.round(trackW * 0.3333), m.soldPct < 50 && m.epochsCompleted >= 600, false, "DAY 30 (DRIP STARTS)", 350],
        [trackX + Math.round(trackW * 0.6667), m.soldPct < 50 && m.epochsCompleted >= 1200, false, "DAY 60 (HALF PAID)", 705],
        [trackX + trackW - 8, m.soldPct < 50 && (m.graduated || m.dripDone), true, "DAY 90 (+50% COMPLETE)", 920],
      ];
      for (const [sx, done, isGrn, lbl, lx] of stops) {
        ctx.beginPath();
        ctx.moveTo(sx, trackY - 8);
        ctx.lineTo(sx + 10, trackY + 3);
        ctx.lineTo(sx, trackY + 14);
        ctx.lineTo(sx - 10, trackY + 3);
        ctx.closePath();
        ctx.fillStyle = done ? (isGrn ? green : fg) : cardBg;
        ctx.fill();
        ctx.strokeStyle = done ? fg : muted;
        ctx.lineWidth = 2;
        ctx.stroke();
        ctx.fillStyle = done ? fg : muted;
        ctx.font = "13px ui-monospace, SFMono-Regular, Menlo, monospace";
        ctx.fillText(lbl, lx, 490);
      }

      ctx.fillStyle = border;
      ctx.fillRect(80, 540, 1040, 1);
      ctx.fillStyle = muted;
      ctx.font = "15px ui-monospace, SFMono-Regular, Menlo, monospace";
      ctx.fillText("ZERO LOCKUPS · SELF-CUSTODY · 20% GPU ALLOWANCE", 80, 584);
      ctx.fillStyle = fg;
      ctx.fillText("dashboard.carbonphysics.ai", 882, 584);
    }

    maskBtn.addEventListener("click", () => {
      showFullKeys = !showFullKeys;
      maskBtn.textContent = showFullKeys ? "Mask keys" : "Show full keys";
      drawCard();
    });
    themeBtn.addEventListener("click", () => {
      darkCard = !darkCard;
      themeBtn.textContent = darkCard ? "Mineral light card" : "Carbon dark card";
      drawCard();
    });
    dlBtn.addEventListener("click", () => {
      canvas.toBlob(blob => {
        if (!blob) return;
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "carbon-sn116-miner-bonus.png";
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 2000);
      }, "image/png");
    });

    drawCard();
    attachModalShell(dom, trigger);
  }

  function redrawMinerBonusParts(inspectorToo, boardToo) {
    const model = buildMinerBonusModel(currentLoyalty);
    if (inspectorToo) {
      const insp = document.getElementById("mb-inspector-wrap");
      if (insp) insp.replaceWith(mount(minerInspectorSection(model, minerBonusState), document));
    }
    if (boardToo) {
      const lb = document.getElementById("mb-leaderboard-wrap");
      if (lb) lb.replaceWith(mount(minerLeaderboardBlock(model, minerBonusState), document));
    }
  }

  function show(tree) {
    app.replaceChildren(mount(tree, document));
    tick();
  }
  function tick() {
    const now = Date.now() / 1000;
    for (const e of app.querySelectorAll("[data-until]")) e.textContent = countdown(Number(e.getAttribute("data-until")) - now);
    for (const e of app.querySelectorAll("[data-since]")) e.textContent = "Live · " + span(Math.max(0, Math.floor(now - Number(e.getAttribute("data-since"))))) + " ago";
  }
  function chromeLabels(labels) {
    const raw = Array.isArray(labels) ? labels : [];
    if (raw.includes("FIXTURE")) return ["FIXTURE", "DEVELOPMENT"];
    if (raw.includes("TESTNET") && !raw.includes("MAINNET")) return ["TESTNET"];
    return ["MAINNET", "SN116"];
  }
  function setLabels(labels) {
    const shown = chromeLabels(labels);
    const box = document.getElementById("labels");
    if (box) box.replaceChildren(...shown.map(l => mount(chip(l, l === "FIXTURE" ? "chip-warn" : "chip-label"), document)));
    const foot = document.getElementById("footlabel");
    if (foot) foot.textContent = shown.join(" · ");
  }
  function setStamp(text, board) {
    const e = document.getElementById("feedstamp");
    if (!e) return;
    e.textContent = text;
    const id = board && board.feed && board.feed.key_id;
    if (id) { e.setAttribute("title", id); e.setAttribute("data-key-id", id); } else { e.removeAttribute("title"); e.removeAttribute("data-key-id"); }
  }
  // The files the page on screen was drawn from, so a refresh can tell when one changed.
  let used = new Set();
  let failed = false;
  async function getJson(path) {
    const hit = cache.get(path);
    if (hit && Date.now() - hit.at < CACHE_MS) { used.add(path); return hit.value; }
    const response = await fetch(path, {cache: "no-cache"});
    if (!response.ok) throw new Error(path + " " + response.status);
    const value = await response.json();
    cache.set(path, {at: Date.now(), value});
    used.add(path);
    return value;
  }
  // Once a minute while the tab is visible: redraw only when a feed changed (a new crown, a new
  // grade), never while the viewer is typing in the finder; an error page retries itself.
  async function refresh() {
    const field = document.activeElement;
    if (document.hidden || parseRoute(location.hash).view === "showcase" || app.getAttribute("aria-busy") === "true" || (field && field.tagName === "INPUT" && field.value)) return;
    let changed = failed;
    try {
      for (const path of used) {
        const response = await fetch(path, {cache: "no-cache"});
        if (!response.ok) continue;
        const prev = cache.get(path);
        if (!prev || JSON.stringify(await response.json()) !== JSON.stringify(prev.value)) { changed = true; break; }
      }
    } catch { return; }
    if (!changed) return;
    cache.clear();
    const y = window.scrollY;
    await render();
    window.scrollTo(0, y);
  }
  async function optional(path) { try { return await getJson(path); } catch { return null; } }
  function eraBefore(slug, era) {
    let before = null;
    try {
      before = localStorage.getItem("carbon.era." + slug);
      localStorage.setItem("carbon.era." + slug, era);
    } catch { before = null; }
    return before;
  }
  async function copy(button) {
    const value = button.getAttribute("data-copy");
    try { await navigator.clipboard.writeText(value); button.textContent = "Copied"; } catch { button.textContent = "Select and copy"; }
    setTimeout(() => { button.textContent = "Copy"; }, 1600);
  }
  async function copyIcon(button) {
    const value = button.getAttribute("data-copy-icon");
    try { await navigator.clipboard.writeText(value); } catch { /* clipboard unavailable */ }
    button.textContent = "✓";
    setTimeout(() => {
      button.replaceChildren(mount(h("svg", {viewBox: "0 0 16 16", class: "mb-copy-svg", "aria-hidden": "true"},
        h("rect", {x: 5, y: 5, width: 9, height: 9}),
        h("path", {d: "M3 11H2V2h9v1"})), document));
    }, 1200);
  }
  app.addEventListener("click", event => {
    const button = event.target.closest && event.target.closest("[data-copy]");
    if (button) { copy(button); return; }
    const iconBtn = event.target.closest && event.target.closest("[data-copy-icon]");
    if (iconBtn) { copyIcon(iconBtn); return; }
    if (event.target.closest && event.target.closest("[data-retry]")) { cache.clear(); render(); return; }
    const step = event.target.closest && event.target.closest("[data-step]");
    const table = step && document.getElementById("queue-rows");
    if (table) { table.setAttribute("data-at", Math.max(0, +table.getAttribute("data-at") + +step.getAttribute("data-step"))); showRows(table, table.getAttribute("data-query") || ""); return; }
    const scopeBtn = event.target.closest && event.target.closest("[data-burn-scope]");
    if (scopeBtn) {
      const nextScope = scopeBtn.getAttribute("data-burn-scope");
      if ((nextScope === "all_time" || nextScope === "exam") && nextScope !== BURN_SCOPE) {
        BURN_SCOPE = nextScope;
        const y = window.scrollY;
        render().then(() => window.scrollTo(0, y));
      }
      return;
    }
    const viewBtn = event.target.closest && event.target.closest("[data-burn-view]");
    if (viewBtn) {
      const nextView = viewBtn.getAttribute("data-burn-view");
      if ((nextView === "systems" || nextView === "boards") && nextView !== BURN_VIEW) {
        BURN_VIEW = nextView;
        const y = window.scrollY;
        render().then(() => window.scrollTo(0, y));
      }
      return;
    }
    if (!event.target.closest) return;
    const modalBtn = event.target.closest("[data-mb-modal]");
    if (modalBtn) {
      openMinerRulesModal(modalBtn.getAttribute("data-mb-modal") || "rules", modalBtn);
      return;
    }
    const shareBtn = event.target.closest("[data-mb-share]");
    if (shareBtn) {
      const hk = shareBtn.getAttribute("data-mb-share") || "";
      const model = buildMinerBonusModel(currentLoyalty);
      const hit = model.rows.find(r => (r.hotkey || r.coldkey) === hk) || findMinerMatch(model, minerBonusState.query, minerBonusState.presetId).match;
      if (hit) openMinerShareModal(hit, shareBtn);
      return;
    }
    const checkBtn = event.target.closest("[data-mb-check-submit]");
    if (checkBtn) {
      const inp = document.getElementById("mb-lookup-input");
      minerBonusState.query = inp ? inp.value : minerBonusState.query;
      minerBonusState.liveLookup = null;
      minerBonusState.pinnedHotkey = null;
      minerBonusState.pinnedCleared = false;
      redrawMinerBonusParts(true, true);
      lookupMinerKeyLive(minerBonusState.query);
      return;
    }
    const simFromMiner = event.target.closest("[data-mb-sim-from-miner]");
    if (simFromMiner) {
      const hk = simFromMiner.getAttribute("data-mb-sim-from-miner") || "";
      const model = buildMinerBonusModel(currentLoyalty);
      const hit = model.rows.find(r => (r.hotkey || r.coldkey) === hk) || findMinerMatch(model, minerBonusState.query, minerBonusState.presetId).match;
      if (hit) {
        minerBonusState.tab = "sim";
        minerBonusState.simCrownAlpha = Math.max(50, Math.round(hit.crownEarnedAlpha));
        minerBonusState.simSoldPct = hit.soldPct <= 20 ? 35 : 50;
        minerBonusState.simEpochs = hit.epochsCompleted < MINER_BONUS_CONFIG.holdWindowEpochs ? hit.epochsCompleted : 0;
        redrawMinerBonusParts(true, false);
      }
      return;
    }
    const resetEpBtn = event.target.closest("[data-mb-sim-reset-ep]");
    if (resetEpBtn) {
      minerBonusState.simEpochs = 0;
      redrawMinerBonusParts(true, false);
      return;
    }
    const mbTab = event.target.closest("[data-mb-tab]");
    if (mbTab) {
      minerBonusState.tab = mbTab.getAttribute("data-mb-tab") === "sim" ? "sim" : "check";
      redrawMinerBonusParts(true, false);
      return;
    }
    const mbPreset = event.target.closest("[data-mb-preset]");
    if (mbPreset) {
      minerBonusState.presetId = mbPreset.getAttribute("data-mb-preset") || "unbeaten";
      minerBonusState.query = "";
      minerBonusState.pinnedCleared = false;
      const model = buildMinerBonusModel(currentLoyalty);
      const hit = model.rows.find(r => r.id === minerBonusState.presetId);
      minerBonusState.pinnedHotkey = hit ? (hit.hotkey || hit.coldkey) : null;
      redrawMinerBonusParts(true, true);
      return;
    }
    const mbCrown = event.target.closest("[data-mb-crown-preset]");
    if (mbCrown) {
      minerBonusState.simCrownAlpha = Math.max(50, Number(mbCrown.getAttribute("data-mb-crown-preset")) || 1000);
      minerBonusState.simEpochs = 0;
      redrawMinerBonusParts(true, false);
      return;
    }
    const mbSold = event.target.closest("[data-mb-sold-preset]");
    if (mbSold) {
      minerBonusState.simSoldPct = Math.max(0, Math.min(60, Number(mbSold.getAttribute("data-mb-sold-preset")) || 0));
      redrawMinerBonusParts(true, false);
      return;
    }
    const mbSort = event.target.closest("[data-mb-sort]");
    if (mbSort) {
      minerBonusState.sortBy = mbSort.getAttribute("data-mb-sort") || "pending";
      redrawMinerBonusParts(false, true);
      return;
    }
    const mbClear = event.target.closest("[data-mb-clear]");
    if (mbClear) {
      minerBonusState.pinnedHotkey = null;
      minerBonusState.pinnedCleared = true;
      minerBonusState.query = "";
      redrawMinerBonusParts(true, true);
      return;
    }
    if (event.target.closest("a")) return;
    const mbPick = event.target.closest("[data-mb-pick]");
    if (mbPick) {
      const hk = mbPick.getAttribute("data-mb-pick") || "";
      minerBonusState.tab = "check";
      minerBonusState.query = hk;
      minerBonusState.pinnedHotkey = hk;
      minerBonusState.pinnedCleared = false;
      redrawMinerBonusParts(true, true);
      const insp = document.getElementById("mb-inspector-wrap");
      if (insp && insp.scrollIntoView) insp.scrollIntoView({behavior: "smooth", block: "nearest"});
    }
  });
  app.addEventListener("keydown", event => {
    if (event.key === "Enter" && event.target && event.target.hasAttribute && event.target.hasAttribute("data-mb-lookup")) {
      event.preventDefault();
      minerBonusState.query = event.target.value;
      minerBonusState.liveLookup = null;
      minerBonusState.pinnedHotkey = null;
      minerBonusState.pinnedCleared = false;
      redrawMinerBonusParts(true, true);
      lookupMinerKeyLive(minerBonusState.query);
    }
  });
  app.addEventListener("input", event => {
    const input = event.target;
    if (!input.hasAttribute) return;
    if (input.hasAttribute("data-mb-lookup")) {
      minerBonusState.query = input.value;
      minerBonusState.liveLookup = null;
      minerBonusState.pinnedHotkey = null;
      minerBonusState.pinnedCleared = false;
      const model = buildMinerBonusModel(currentLoyalty);
      const resBox = document.getElementById("mb-check-result");
      if (resBox) resBox.replaceChildren(mount(minerCheckResultCard(model, minerBonusState.query, minerBonusState.presetId, null), document));
      for (const b of app.querySelectorAll("[data-mb-preset]")) {
        b.setAttribute("aria-pressed", !minerBonusState.query.trim() && b.getAttribute("data-mb-preset") === minerBonusState.presetId ? "true" : "false");
      }
      redrawMinerBonusParts(false, true);
      if (/^[1-9A-HJ-NP-Za-km-z]{46,50}$/.test(minerBonusState.query.trim())) lookupMinerKeyLive(minerBonusState.query);
      return;
    }
    if (input.hasAttribute("data-mb-sim-crown") || input.hasAttribute("data-mb-sim-slider")) {
      if (input.hasAttribute("data-mb-sim-crown")) minerBonusState.simCrownAlpha = Math.max(0, Number(input.value) || 0);
      if (input.hasAttribute("data-mb-sim-slider")) minerBonusState.simSoldPct = Math.max(0, Math.min(60, Number(input.value) || 0));
      const lbl = document.getElementById("mb-sim-sold-lbl");
      if (lbl) lbl.textContent = (minerBonusState.simSoldPct >= 50 ? ">=50" : String(minerBonusState.simSoldPct)) + "% sold";
      for (const b of app.querySelectorAll("[data-mb-crown-preset]")) {
        b.setAttribute("aria-pressed", Number(b.getAttribute("data-mb-crown-preset")) === minerBonusState.simCrownAlpha ? "true" : "false");
      }
      for (const b of app.querySelectorAll("[data-mb-sold-preset]")) {
        const p = Number(b.getAttribute("data-mb-sold-preset"));
        b.setAttribute("aria-pressed", (p === 50 ? minerBonusState.simSoldPct >= 50 : minerBonusState.simSoldPct === p) ? "true" : "false");
      }
      const simBox = document.getElementById("mb-sim-result");
      if (simBox) simBox.replaceChildren(mount(minerSimResultCard(minerBonusState.simCrownAlpha, minerBonusState.simSoldPct, minerBonusState.simEpochs), document));
      return;
    }
    if (!input.hasAttribute("data-filter")) return;
    const query = input.value.trim().toLowerCase();
    for (const id of input.getAttribute("data-filter").split(" ")) {
      const target = document.getElementById(id);
      if (!target) continue;
      if (query && target.closest) {
        const det = target.closest("details");
        if (det) det.open = true;
      }
      showRows(target, query);
    }
  });

  async function render() {
    try {
      app.setAttribute("aria-busy", "true");
      used = new Set();
      failed = false;
      const route = parseRoute(location.hash);
      lastRenderedView = route.view;
      for (const a of document.querySelectorAll(".topnav a")) {
        const current = a.dataset.view === (route.view === "miner" ? "board" : route.view === "home" ? "board" : route.view);
        if (current) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
      }
      document.title = "Carbon Leaderboard";
      if (route.view === "miner-bonus") {
        const idx = await optional("data/index.json");
        if (idx) SHOWCASE = idx.showcase !== false;
        const nav = document.querySelector(".topnav [data-view=showcase]");
        if (nav) nav.hidden = !SHOWCASE;
        setLabels(["MAINNET", "SN116"]);
        document.title = "Miner Bonus · Carbon Leaderboard";
        currentLoyalty = await optional("api/miner-bonus.json") || await optional("data/loyalty.json");
        const model = buildMinerBonusModel(currentLoyalty);
        setStamp(model.snapshotBlock
          ? "Live Finney SN116 on-chain state · block " + block(model.snapshotBlock)
          : "Live Finney SN116 on-chain telemetry");
        return show(minerBonusPage(currentLoyalty, minerBonusState));
      }
      const index = await getJson("data/index.json");
      setNames(await optional("data/names.json"));
      SHOWCASE = index.showcase !== false;
      const nav = document.querySelector(".topnav [data-view=showcase]");
      if (nav) nav.hidden = !SHOWCASE;
      const now = Math.floor(Date.now() / 1000);
      if (route.view === "showcase") {
        if (!SHOWCASE) return show(h("p", {class: "notice"}, "There is no design showcase on this site. ", h("a", {href: "#/"}, "All boards")));
        if (!root.CarbonShowcase) throw new Error("showcase unavailable");
        setStamp("Verified signed feed");
        return await root.CarbonShowcase.render(app, route, getJson, setLabels);
      }
      if (route.view === "mine") { setLabels(index.fixture ? ["FIXTURE"] : index.boards.length ? ["MAINNET", "SN116"] : ["TESTNET"]); setStamp("Verified signed feed"); return show(minePage()); }
      if (route.view === "updates") {
        setLabels(index.fixture ? ["FIXTURE"] : index.boards.length ? ["MAINNET", "SN116"] : ["TESTNET"]); setStamp("Verified signed feed");
        document.title = "Updates · " + document.title;
        const updates = await optional("updates.json");
        return show(updates ? updatesPage(index, updates) : h("p", {class: "notice"}, "The updates could not be loaded. ", h("a", {href: "#/"}, "All boards")));
      }
      if (route.view === "home") {
        const net = route.net || "mainnet";
        const boards = {};
        const queues = {};
        const [, rawFees] = await Promise.all([
          Promise.all(index.boards.filter(b => b.slug).map(async b => {
            boards[b.slug] = await optional("data/v2/" + encodeURIComponent(b.slug) + ".json");
            queues[b.slug] = await optional("data/queue/" + encodeURIComponent(b.slug) + ".json");
          })),
          net === "mainnet" ? optional("data/fees.json") : Promise.resolve(null),
        ]);
        if (rawFees) lastGoodFees = rawFees;
        const fees = rawFees || (net === "mainnet" ? lastGoodFees : null);
        setLabels(index.fixture ? ["DEVELOPMENT", "FIXTURE"] : index.boards.length ? ["MAINNET", "SN116"] : ["DEVELOPMENT", "TESTNET"]);
        const first = Object.values(boards).find(Boolean);
        setStamp(first ? footerStamp(first, now) : "No board published yet", first);
        // Fetched only when the index says a signed snapshot exists (S3).
        const network = index.network === true ? await optional("data/network.json") : null;
        return show(homePage(index, boards, {now, network, queues, fees, net, sys: route.sys || "cooling"}));
      }
      const entry = index.boards.find(b => b.slug === route.slug);
      if (!entry) {
        const alias = aliasEntry(index.boards, route.slug);
        if (alias) { location.replace(route.view === "miner" ? minerHref(alias.slug, route.hotkey) : boardHref(alias.slug)); return; }
      }
      if (!entry) return show(h("p", {class: "notice"}, "No such board. ", h("a", {href: "#/"}, "All boards")));
      const [board, queue, rawDoorFees] = await Promise.all([
        getJson("data/v2/" + encodeURIComponent(route.slug) + ".json"),
        route.view === "board" ? optional("data/queue/" + encodeURIComponent(route.slug) + ".json") : Promise.resolve(null),
        route.view === "board" ? optional("data/fees/" + encodeURIComponent(route.slug) + ".json") : Promise.resolve(null),
      ]);
      if (rawDoorFees) lastGoodDoorFees.set(route.slug, rawDoorFees);
      const fees = rawDoorFees || (route.view === "board" ? lastGoodDoorFees.get(route.slug) || null : null);
      board.feed_state = board.feed_state || {state: entry.state, code: entry.code};
      setLabels(labelsOf(board));
      setStamp(footerStamp(board, now), board);
      const ctx = {now, queue, fees, index, eraBefore: route.view === "board" ? eraBefore(board.slug, board.era) : null, classes: index.boards.map(b => b.device_class)};
      document.title = nameOf(board.challenge.id) + " · " + document.title;
      return show(route.view === "miner" ? minerPage(board, route.hotkey, ctx) : boardPage(board, ctx));
    } catch (error) {
      failed = true;
      setStamp("Standings not loaded");
      show(h("div", {class: "notice", role: "alert"}, h("strong", null, "The standings could not be loaded. "),
        "This is a display problem, not a change to any score. The page tries again every minute; you can also ",
        h("button", {type: "button", class: "btn", "data-retry": "1"}, "Try again"), h("p", {class: "hint"}, String(error.message || error))));
    } finally {
      app.removeAttribute("aria-busy");
    }
  }
  // Light and dark themes: the stored choice, else the system's (style.css).
  const themeRoot = document.documentElement;
  function storedTheme() { try { const t = localStorage.getItem("carbon.theme"); return t === "light" || t === "dark" ? t : null; } catch { return null; } }
  function systemDark() { return !!(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches); }
  function paintTheme(forced) {
    const chosen = forced || storedTheme();
    if (chosen) themeRoot.setAttribute("data-theme", chosen); else themeRoot.removeAttribute("data-theme");
    const button = document.getElementById("theme");
    if (button) { const dark = (chosen || (systemDark() ? "dark" : "light")) === "dark"; button.setAttribute("aria-pressed", dark ? "true" : "false"); button.textContent = dark ? "Light" : "Dark"; }
  }
  const themeButton = document.getElementById("theme");
  if (themeButton) themeButton.addEventListener("click", () => {
    const next = (themeRoot.getAttribute("data-theme") || (systemDark() ? "dark" : "light")) === "dark" ? "light" : "dark";
    try { localStorage.setItem("carbon.theme", next); } catch { /* the choice then lasts for this view only */ }
    paintTheme(next);
  });
  paintTheme();
  let lastRenderedView = null;
  window.addEventListener("hashchange", () => {
    closeMinerModal();
    const prevView = lastRenderedView;
    const nextRoute = parseRoute(location.hash);
    const keepHeroScroll = prevView === "home" && nextRoute.view === "home" && window.scrollY < 260;
    const savedY = window.scrollY;
    render().then(() => {
      window.scrollTo(0, keepHeroScroll ? savedY : 0);
      app.focus({preventScroll: true});
    });
  });
  if (!ticker) ticker = setInterval(tick, 1000);
  async function refreshFees() {
    const field = document.activeElement;
    if (document.hidden || app.getAttribute("aria-busy") === "true" || (field && field.tagName === "INPUT" && field.value)) return;
    const route = parseRoute(location.hash);
    const wanted = new Set([...used].filter(p => p === "data/fees.json" || p.startsWith("data/fees/")));
    if (route.view === "home" && (route.net || "mainnet") === "mainnet") wanted.add("data/fees.json");
    else if (route.view === "board" && route.slug) wanted.add("data/fees/" + encodeURIComponent(route.slug) + ".json");
    const feePaths = [...wanted];
    if (!feePaths.length) return;
    let changed = false;
    try {
      for (const path of feePaths) {
        const response = await fetch(path, {cache: "no-cache"});
        if (!response.ok) continue;
        const fresh = await response.json();
        const prev = cache.get(path);
        if (!prev || JSON.stringify(fresh) !== JSON.stringify(prev.value)) {
          cache.set(path, {at: Date.now(), value: fresh});
          if (path === "data/fees.json") lastGoodFees = fresh;
          changed = true;
        }
      }
    } catch { return; }
    if (!changed) return;
    const y = window.scrollY;
    await render();
    window.scrollTo(0, y);
  }
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) { refreshFees(); refresh(); }
  });
  setInterval(refreshFees, 30000);
  setInterval(refresh, 60000);
  render();
})(typeof globalThis !== "undefined" ? globalThis : this);
