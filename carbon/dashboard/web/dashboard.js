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
    if (parts[0] === "updates") return {view: "updates"};
    if (parts[0] === "showcase") return {view: "showcase", file: parts[1] || null};
    return parts[0] === "testnet" ? {view: "home", net: "testnet"} : {view: "home"};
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
    if (board.feed_state && board.feed_state.state === "REFUSED") {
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
  const validFeeBucket = b => isObject(b) && ["paid_burns", "unique_miners", "tao_burned_rao", "alpha_burned_rao"].every(k => Number.isSafeInteger(b[k]) && b[k] >= 0) && b.unique_miners <= b.paid_burns;
  const validDoorFees = f => isObject(f) && Number.isSafeInteger(f.netuid) && f.netuid >= 1 && typeof f.challenge_id === "string" && typeof f.challenge_version === "string" && validFeeBucket(f.all_time) && validFeeBucket(f.exam);
  const fmtTao = rao => (rao / 1e9).toLocaleString("en-US", {minimumFractionDigits: 3, maximumFractionDigits: 3});
  const fmtAlpha = rao => (rao / 1e9).toLocaleString("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const fmtUsd = (usd, compact) => "$" + (compact && usd >= 100 ? Math.round(usd).toLocaleString("en-US") : usd.toLocaleString("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2}));
  const taoUsdOf = doc => isObject(doc) && isNum(doc.tao_usd) && doc.tao_usd > 0 ? doc.tao_usd : null;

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
    const ver = f.challenge_version;
    const minersWord = active.unique_miners.toLocaleString("en-US") + (active.unique_miners === 1 ? " miner" : " miners");
    const sub1 = (isAll ? other.paid_burns.toLocaleString("en-US") + " in v" + ver : other.paid_burns.toLocaleString("en-US") + " all-time") + " · " + minersWord;
    const sub2 = isAll ? fmtTao(other.tao_burned_rao) + " τ in Exam " + ver : fmtTao(other.tao_burned_rao) + " τ all-time";
    const usdActive = taoUsd !== null ? (active.tao_burned_rao / 1e9) * taoUsd : null;
    const usdOther = taoUsd !== null ? (other.tao_burned_rao / 1e9) * taoUsd : null;
    const third = usdActive !== null
      ? burnStat("Bought & Burned", fmtUsd(usdActive, true), fmtAlpha(active.alpha_burned_rao) + " α · " + (isAll ? "$" + taoUsd.toFixed(2) + "/τ spot" : fmtUsd(usdOther, true) + " all-time"))
      : burnStat("Alpha Destroyed", [fmtAlpha(active.alpha_burned_rao), h("span", {class: "burn-unit"}, "α")], "100% Subtensor burn");
    const perSub = "Paid on-chain burns · 0.025 τ" + (taoUsd !== null ? " ($" + (0.025 * taoUsd).toFixed(2) + ")" : "") + " / sub";
    const rightFoot = Number.isSafeInteger(f.latest_burn_block) && f.latest_burn_block > 0
      ? ["Latest burn: ", h("strong", null, "block " + f.latest_burn_block.toLocaleString("en-US"))]
      : "Subtensor SN" + f.netuid;
    return h("aside", {class: "burn-panel", "aria-label": nameOf(board.challenge.id) + " submission buyback and burn"},
      burnHead(nameOf(board.challenge.id) + " · Buyback & Burn", "Exam " + ver, f.as_of, (ctx || {}).now),
      h("dl", {class: "burn-totals"},
        burnStat("Submissions", active.paid_burns.toLocaleString("en-US"), sub1),
        burnStat("TAO Burned", [fmtTao(active.tao_burned_rao), h("span", {class: "burn-unit"}, "τ")], sub2),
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
    const boardsWord = nBoards ? " · " + nBoards + (nBoards === 1 ? " challenge" : " challenges") : "";
    const sub1 = (isAll ? other.paid_burns.toLocaleString("en-US") + " since open" : other.paid_burns.toLocaleString("en-US") + " all-time") + boardsWord;
    const usdActive = taoUsd !== null ? (active.tao_burned_rao / 1e9) * taoUsd : null;
    const usdOther = taoUsd !== null ? (other.tao_burned_rao / 1e9) * taoUsd : null;
    const third = usdActive !== null
      ? burnStat("Bought & Burned", fmtUsd(usdActive, true), (isAll ? "Spot MTM" : fmtUsd(usdOther, true) + " all") + " · $" + taoUsd.toFixed(2) + "/τ")
      : burnStat("Alpha Destroyed", [fmtAlpha(active.alpha_burned_rao), h("span", {class: "burn-unit"}, "α")], "100% Subtensor burn");

    const rowItems = [];
    const seen = new Set();
    const bySlug = isObject(feesDoc.boards) ? feesDoc.boards : {};
    for (const e of (index && index.boards) || []) {
      if (!e.slug || !e.challenge) continue;
      const p = bySlug[e.slug];
      if (!isObject(p) || p.state !== "ACCEPTED" || !validDoorFees(p.fees) || p.fees.netuid !== 116) continue;
      const dk = p.fees.challenge_id + ":" + p.fees.challenge_version;
      if (seen.has(dk)) continue;
      seen.add(dk);
      const bk = isAll ? p.fees.all_time : p.fees.exam;
      rowItems.push({slug: e.slug, id: p.fees.challenge_id, ver: p.fees.challenge_version, bk});
    }
    rowItems.sort((a, b) => (b.bk.paid_burns - a.bk.paid_burns) || (cardOrder(a.id) - cardOrder(b.id)) || nameOf(a.id).localeCompare(nameOf(b.id)));
    const rows = rowItems.map(r => h("tr", null,
      h("td", {class: "burn-cname"}, h("a", {href: boardHref(r.slug)}, nameOf(r.id)), " ", h("span", {class: "burn-ver"}, "v" + r.ver)),
      h("td", {class: "num"}, r.bk.paid_burns.toLocaleString("en-US")),
      h("td", {class: "num"}, fmtTao(r.bk.tao_burned_rao) + " τ"),
      h("td", {class: "num"}, taoUsd !== null ? fmtUsd((r.bk.tao_burned_rao / 1e9) * taoUsd, false) : fmtAlpha(r.bk.alpha_burned_rao) + " α")));

    const rightFoot = Number.isSafeInteger(sub.latest_burn_block) && sub.latest_burn_block > 0
      ? ["Latest burn: ", h("strong", null, "block " + sub.latest_burn_block.toLocaleString("en-US"))]
      : "Subtensor SN116";
    return h("aside", {class: "burn-panel", "aria-label": "Subnet 116 submission buyback and burn"},
      burnHead("SN116 Buyback & Burn", "Since Open", sub.as_of, c.now),
      h("dl", {class: "burn-totals"},
        burnStat("Total Submissions", active.paid_burns.toLocaleString("en-US"), sub1),
        burnStat("Total TAO Burned", [fmtTao(active.tao_burned_rao), h("span", {class: "burn-unit"}, "τ")], fmtAlpha(active.alpha_burned_rao) + " α destroyed"),
        third),
      rows.length ? h("table", {class: "burn-table"},
        h("thead", null, h("tr", null, h("th", null, "Challenge"), h("th", {class: "num"}, "Subs"), h("th", {class: "num"}, "TAO"), h("th", {class: "num"}, taoUsd !== null ? "USD Burned" : "Alpha Burned"))),
        h("tbody", null, rows)) : null,
      h("div", {class: "burn-foot"}, h("span", null, "Paid on-chain burns · 0.025 τ → 100% α burn"), h("span", null, rightFoot)));
  }

  // `inTarget`: the target panel carries the page's one rules line instead.
  function boardHead(board, inTarget, ctx) {
    const c = ctx || {};
    const phase = PHASES[board.phase] || [words(board.phase), ""];
    const ok = rulesOk(board);
    const burn = challengeBurnPanel(board, c.fees, c);
    const left = h("div", {class: "board-head-main"},
      h("nav", {class: "crumbs", "aria-label": "Breadcrumb"}, h("a", {href: "#/"}, "Boards"), h("span", {"aria-hidden": "true"}, "/"), h("span", {"aria-current": "page"}, nameOf(board.challenge.id))),
      h("h1", null, nameOf(board.challenge.id)),
      h("div", {class: "chips"},
        chip(phase[0], phase[1]),
        board.device_class && classChipShown(c.classes) ? chip(board.device_class, "chip-plain") : null,
        board.launch ? chip(examName(board), "chip-plain") : chip("Era " + shortDigest(board.era), "chip-plain"),
        ok && board.challenge.rule ? chip("Rule " + board.challenge.rule, "chip-plain") : null,
        chip("Version " + board.challenge.version, "chip-plain")),
      // The one place rule text would go while the rules card is not OK.
      ok || inTarget ? null : rulesLine());
    return burn ? h("header", {class: "board-head board-head-with-burn"}, left, burn) : h("header", {class: "board-head"}, left.children);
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
  function crownChanges(board) {
    const list = board.launch && board.launch.crown_changes;
    if (!Array.isArray(list)) return null;
    const rows = list.slice(0, 5).filter(c => isObject(c) && typeof c.hotkey === "string" && Number.isSafeInteger(c.since_epoch) && c.since_epoch >= 0);
    return section("crown-changes", {class: "block crown-changes", "aria-labelledby": "cc-title"},
      h("div", {class: "block-head"}, h("h2", {id: "cc-title"}, "Recent crown changes")),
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
    return h("dl", {class: "counts-strip", "aria-label": "Standing"},
      LAUNCH_COUNTS.map(([key, label]) => h("div", {class: "count-cell"}, h("dt", null, label), h("dd", null, String(l.counts[key])))));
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
      const parts = [boardHead(board, true, c), boardBanners(board, c)];
      if (pre) parts.push(launchHero(board), beatBlock(board), stabilityLine(board), crownChanges(board), countsStrip(board));
      else parts.push(leaderCard(board), stabilityLine(board), queueBlock(c.queue), crownCheckBlock(board), crownChanges(board), countsStrip(board), leaderboard(board), gateFailures(board), stops(board));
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
    return [
      r.rows.length > 7 ? finder("queue-rows ladder") : null,
      h("div", {class: "table-wrap"}, h("table", {class: "queue-table", id: "queue-rows", "data-at": paged ? "0" : null},
        h("thead", null, h("tr", null, ["#", "Hotkey", "State", "In queue"].map(t => h("th", {scope: "col"}, t)))),
        h("tbody", null, ...r.rows.map((w, i) => h("tr", {"data-find": String(w.hotkey || "").toLowerCase(), hidden: i >= QUEUE_PAGE},
          h("td", null, String(w.position)), h("td", {class: "key"}, w.hotkey || "unknown"), h("td", null, w.state), h("td", null, inQueueText(w.in_queue_s))))))),
      paged ? h("div", {class: "pager", id: "queue-rows-pager"}, step(-1, "Previous"), h("span", {class: "hint", "aria-live": "polite"}, pagerText(0, r.rows.length, null)), step(1, "Next")) : null,
      h("p", {class: "hint"}, "This list is a snapshot from " + r.rows_as_of.replace("T", " ").replace("Z", " UTC") + ", refreshed about every 5 minutes. The counts above are live, so a submission that was graded in the last few minutes can still show here as waiting."),
      h("p", {class: "hint"}, (r.more_rows > 0 ? "and " + r.more_rows + " more, not listed yet: only the oldest " + r.rows.length + " waiting submissions are shown, so a later one cannot be found here. " : "") + "Oldest first; hotkeys shortened; times rounded down to 5 minutes. A crown check row means the grade beat the king's screening. No recipe, score or the exam is shown. From the door (unsigned), as of " + r.rows_as_of.replace("T", " ").replace("Z", " UTC") + ".")];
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
      h("div", {class: "chips"}, showClass ? chip(entry.device_class || "no device class", "chip-plain") : null, labelsOf(entry, board).filter(l => l !== "DEVELOPMENT").map(l => chip(l, l === "FIXTURE" ? "chip-warn" : "chip-plain"))),
      king ? h("div", {class: "board-card-king"},
        h("span", {class: "eyebrow"}, "King"), h("span", {class: "key"}, shortKey(king.hotkey), crown("king")),
        isNum(king.value) ? h("span", {class: "board-card-value"}, total(king.value), h("small", null, " " + sectionLabel(board))) : null)
        : board && board.phase === "PRE_FIRST_RELEASE" ? h("p", {class: "hint"}, board.launch ? "No hotkey graded yet" : "First scores after the first release")
        : board && board.launch && board.launch.counts.graded > 0 ? h("p", {class: "hint"}, board.launch.counts.graded + " hotkeys graded, no leader yet" + (best(board) !== null ? ". Best total " + total(best(board)) : "")) : null,
      board && board.launch ? beatBlock(board) : null,
      board && board.launch ? homeStatus(board) : null,
      queueLine(panel),
      entry.state !== "ACCEPTED" ? h("p", {class: "fail"}, "Newest feed refused: " + words(entry.code)) : null);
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

  // Owner DASHBOARD-ALL-TIME-SUBMISSIONS (v2 5744): the unique model designs submitted, all time = the sum of each live
  // door's SIGNED count (a v7 board's launch.unique_designs; a recipe binds its Challenge version, so the sum counts each
  // design once). Aggregate only: no per-miner, hotkey or version split, never mixed with miners or graded counts.
  // Null (no tile) until a board carries the count.
  function uniqueDesigns(index, boards) {
    let total = null;
    for (const e of (index && index.boards) || []) {
      const b = e.slug && boards ? boards[e.slug] : null;
      const n = b && b.launch ? b.launch.unique_designs : undefined;
      if (Number.isInteger(n) && n >= 0) total = (total || 0) + n;
    }
    return total;
  }
  function designsTile(index, boards) {
    const n = uniqueDesigns(index, boards);
    if (n === null) return null;
    return section("designs", {class: "network-block", "aria-label": "Unique model designs submitted"},
      h("div", {class: "network"}, h("div", {class: "net-item"}, h("span", {class: "eyebrow"}, "Unique model designs submitted (all time)"), h("span", {class: "net-value"}, n.toLocaleString("en-US")))),
      h("p", {class: "hint"}, "A resubmitted identical recipe counts once."));
  }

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
  function homePage(index, boards, ctx) {
    const c = ctx || {};
    const burn = subnetBurnPanel(index, boards, c.fees, c);
    const introLeft = h("div", {class: "intro-main"},
      h("p", {class: "eyebrow section-label"}, "Carbon subnet"),
      h("h1", null, "Leaders by Challenge"),
      h("p", {class: "lede"}, "Each board is one Challenge on one device class, drawn from the Carbon Validator's signed score feed. CPU and GPU results are never ranked together."),
      h("div", {class: "actions"}, h("a", {class: "btn btn-primary", href: "#/mine"}, "How to mine"), SHOWCASE ? h("a", {class: "btn", href: "#/showcase"}, "Design showcase") : null));
    return h("div", {class: "page"},
      burn ? h("section", {class: "intro intro-with-burn"}, introLeft, burn) : h("section", {class: "intro"}, introLeft.children),
      networkStrip(c.network),
      designsTile(index, boards),
      index.fixture ? h("p", {class: "notice"}, h("strong", null, "Fixture data. "), "These boards are synthetic, made to build and test the page. They are not results of any model or Challenge.") : null,
      c.net ? h("div", {class: "actions", role: "group", "aria-label": "Network"}, ["Mainnet", "Testnet"].map(t => {
        const on = c.net === t.toLowerCase();
        return h("a", {class: on ? "btn btn-primary" : "btn", href: "#/" + t.toLowerCase(), "aria-current": on ? "page" : null}, t);
      })) : null,
      index.boards.length || Object.keys(NAMES).length
        ? h("div", {class: "board-grid"}, homeCards(index, boards, c.queues, c.net))
        : h("p", {class: "empty"}, "Launching soon on Carbon's test network. No board is published yet; each Challenge appears here, with its leader and the score to beat, as soon as the validator publishes it."));
  }

  function minePage() {
    const step = (n, title, body, extra) => h("li", {class: "step"}, h("span", {class: "step-n", "aria-hidden": "true"}, n), h("div", null, h("h3", null, title), h("p", null, body), extra || null));
    return h("div", {class: "page"},
      h("p", {class: "eyebrow section-label"}, "How to mine"),
      h("h1", null, "From a clean machine to your first submission"),
      h("p", {class: "lede"}, "You build physics models with an AI agent on your own machine. Carbon rents no compute and never holds your keys. Motor runs on mainnet (subnet 116); the other Challenges run on Carbon's test network (subnet 567), where nothing is paid."),
      h("ol", {class: "steps"},
        step("1", "Check your machine", "Ubuntu 22.04 or 24.04 on x86-64 (or Windows with WSL2), 32 GB of memory, 4 CPUs, about 150 GiB of free disk, and Docker. A GPU is optional. With less memory the install stops and says so."),
        step("2", "Install", "Clone Carbon and run the installer, then open the Control Center it prints. It takes about 20 minutes the first time.",
          h("pre", {class: "cmd"}, h("code", null, "git clone https://github.com/carbonphysicsai/Carbon.git ~/carbon && ~/carbon/scripts/install_miner.sh"))),
        step("3", "Practice", "Run your agent and practise on any Challenge: free, no wallet needed. Practice is intentionally incomplete and is never the official exam."),
        step("4", "Submit", "To be graded you need a wallet with a hotkey registered on the subnet of the Challenge you submit to (Motor: 116; the test-network Challenges: 567). Start your signer in your own terminal, then freeze your best model and submit it. A validator rebuilds it from your recipe and grades it on an exam you never see."),
        step("5", "Find yourself", "Your hotkey appears on the Challenge's board once it is graded. The leader is the best total; a challenger must beat it by the margin.")),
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
    h, walk, textOf, mount, places, fmt, toBeat, total, setPlaces, classChipShown, signed, block, shortKey, shortDigest, utcSeconds, utc, span, countdown, parseRoute, boardHref, minerHref, aliasEntry, uniqueDesigns, labelsOf,
    queueBlock, inQueueText, rulesOk, sectionLabel, sparkline, targetCard, historySpec, finds, rowShown, pagerText, QUEUE_PAGE, boardPage, minerPage, homePage, minePage, updatesPage, networkStrip, footerStamp,
    subnetBurnPanel, challengeBurnPanel, setBurnScope: s => { if (s === "all_time" || s === "exam") BURN_SCOPE = s; }};
  if (typeof module === "object" && module.exports) module.exports = api;
  if (typeof document === "undefined") return;

  // ---- DOM ----
  const app = document.getElementById("app");
  const cache = new Map();
  const CACHE_MS = 60000;
  let ticker = null;

  function show(tree) {
    app.replaceChildren(mount(tree, document));
    tick();
  }
  function tick() {
    const now = Date.now() / 1000;
    for (const e of app.querySelectorAll("[data-until]")) e.textContent = countdown(Number(e.getAttribute("data-until")) - now);
    for (const e of app.querySelectorAll("[data-since]")) e.textContent = "Live · " + span(Math.max(0, Math.floor(now - Number(e.getAttribute("data-since"))))) + " ago";
  }
  function setLabels(labels) {
    const box = document.getElementById("labels");
    box.replaceChildren(...labels.map(l => mount(chip(l, l === "FIXTURE" ? "chip-warn" : "chip-label"), document)));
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
        if (!response.ok) return;
        if (JSON.stringify(await response.json()) !== JSON.stringify(cache.get(path).value)) { changed = true; break; }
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
  app.addEventListener("click", event => {
    const button = event.target.closest && event.target.closest("[data-copy]");
    if (button) copy(button);
    if (event.target.closest && event.target.closest("[data-retry]")) { cache.clear(); render(); }
    const step = event.target.closest && event.target.closest("[data-step]");
    const table = step && document.getElementById("queue-rows");
    if (table) { table.setAttribute("data-at", Math.max(0, +table.getAttribute("data-at") + +step.getAttribute("data-step"))); showRows(table, table.getAttribute("data-query") || ""); }
    const scopeBtn = event.target.closest && event.target.closest("[data-burn-scope]");
    if (scopeBtn) {
      const nextScope = scopeBtn.getAttribute("data-burn-scope");
      if ((nextScope === "all_time" || nextScope === "exam") && nextScope !== BURN_SCOPE) {
        BURN_SCOPE = nextScope;
        const y = window.scrollY;
        render().then(() => window.scrollTo(0, y));
      }
    }
  });
  app.addEventListener("input", event => {
    const input = event.target;
    if (!input.hasAttribute || !input.hasAttribute("data-filter")) return;
    const query = input.value.trim().toLowerCase();
    for (const id of input.getAttribute("data-filter").split(" ")) {
      const target = document.getElementById(id);
      if (!target) continue;
      showRows(target, query);
    }
  });

  async function render() {
    try {
      app.setAttribute("aria-busy", "true");
      used = new Set();
      failed = false;
      const index = await getJson("data/index.json");
      setNames(await optional("data/names.json"));
      SHOWCASE = index.showcase !== false;
      const nav = document.querySelector(".topnav [data-view=showcase]");
      if (nav) nav.hidden = !SHOWCASE;
      const route = parseRoute(location.hash);
      for (const a of document.querySelectorAll(".topnav a")) {
        const current = a.dataset.view === (route.view === "miner" ? "board" : route.view === "home" ? "board" : route.view);
        if (current) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
      }
      const now = Math.floor(Date.now() / 1000);
      document.title = "Carbon Leaderboard";
      if (route.view === "showcase") {
        if (!SHOWCASE) return show(h("p", {class: "notice"}, "There is no design showcase on this site. ", h("a", {href: "#/"}, "All boards")));
        if (!root.CarbonShowcase) throw new Error("showcase unavailable");
        setStamp("Verified signed feed");
        return await root.CarbonShowcase.render(app, route, getJson, setLabels);
      }
      if (route.view === "mine") { setLabels(["DEVELOPMENT"]); setStamp("Verified signed feed"); return show(minePage()); }
      if (route.view === "updates") {
        setLabels(["DEVELOPMENT"]); setStamp("Verified signed feed");
        document.title = "Updates · " + document.title;
        const updates = await optional("updates.json");
        return show(updates ? updatesPage(index, updates) : h("p", {class: "notice"}, "The updates could not be loaded. ", h("a", {href: "#/"}, "All boards")));
      }
      if (route.view === "home") {
        const net = route.net || "mainnet";
        const boards = {};
        const queues = {};
        const [, fees] = await Promise.all([
          Promise.all(index.boards.filter(b => b.slug).map(async b => {
            boards[b.slug] = await optional("data/v2/" + encodeURIComponent(b.slug) + ".json");
            queues[b.slug] = await optional("data/queue/" + encodeURIComponent(b.slug) + ".json");
          })),
          net === "mainnet" ? optional("data/fees.json") : Promise.resolve(null),
        ]);
        setLabels(index.fixture ? ["DEVELOPMENT", "FIXTURE"] : index.boards.length ? ["DEVELOPMENT"] : ["DEVELOPMENT", "TESTNET"]);
        const first = Object.values(boards).find(Boolean);
        setStamp(first ? footerStamp(first, now) : "No board published yet", first);
        // Fetched only when the index says a signed snapshot exists (S3).
        const network = index.network === true ? await optional("data/network.json") : null;
        return show(homePage(index, boards, {now, network, queues, fees, net}));
      }
      const entry = index.boards.find(b => b.slug === route.slug);
      if (!entry) {
        const alias = aliasEntry(index.boards, route.slug);
        if (alias) { location.replace(route.view === "miner" ? minerHref(alias.slug, route.hotkey) : boardHref(alias.slug)); return; }
      }
      if (!entry) return show(h("p", {class: "notice"}, "No such board. ", h("a", {href: "#/"}, "All boards")));
      const [board, queue, fees] = await Promise.all([
        getJson("data/v2/" + encodeURIComponent(route.slug) + ".json"),
        route.view === "board" ? optional("data/queue/" + encodeURIComponent(route.slug) + ".json") : Promise.resolve(null),
        route.view === "board" ? optional("data/fees/" + encodeURIComponent(route.slug) + ".json") : Promise.resolve(null),
      ]);
      board.feed_state = board.feed_state || {state: entry.state, code: entry.code};
      setLabels(labelsOf(board));
      setStamp(footerStamp(board, now), board);
      const ctx = {now, queue, fees, eraBefore: route.view === "board" ? eraBefore(board.slug, board.era) : null, classes: index.boards.map(b => b.device_class)};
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
  window.addEventListener("hashchange", () => { render().then(() => { window.scrollTo(0, 0); app.focus({preventScroll: true}); }); });
  if (!ticker) ticker = setInterval(tick, 1000);
  async function refreshFees() {
    const field = document.activeElement;
    if (document.hidden || app.getAttribute("aria-busy") === "true" || (field && field.tagName === "INPUT" && field.value)) return;
    const feePaths = [...used].filter(p => p === "data/fees.json" || p.startsWith("data/fees/"));
    if (!feePaths.length) return;
    let changed = false;
    try {
      for (const path of feePaths) {
        const response = await fetch(path, {cache: "no-cache"});
        if (!response.ok) return;
        const fresh = await response.json();
        const prev = cache.get(path);
        if (!prev || JSON.stringify(fresh) !== JSON.stringify(prev.value)) {
          cache.set(path, {at: Date.now(), value: fresh});
          changed = true;
        }
      }
    } catch { return; }
    if (!changed) return;
    const y = window.scrollY;
    await render();
    window.scrollTo(0, y);
  }
  setInterval(refreshFees, 30000);
  setInterval(refresh, 60000);
  render();
})(typeof globalThis !== "undefined" ? globalThis : this);
