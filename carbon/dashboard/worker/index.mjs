// carbon-dashboard Worker (DASHBOARD-01 D4, DASHBOARD_PLAN.md §6).
//
// Serves the static dashboard built by `python -m carbon.dashboard build` and
// keeps the leaderboard live: /data/index.json and /data/boards/<slug>.json
// and /data/v2/<slug>.json (board.v2, DASHBOARD-02 S1)
// are computed per request (edge-cached briefly) from each configured
// validator's signed score feed, fetched server-side, checked against the
// pinned feed keys and projected exactly as carbon/dashboard/feed.py does.
//
// Configuration, all as Worker secrets (never in the repository):
//   FEED_URLS  comma-separated https feed URLs (GET /carbon/v1/feed/<challenge>)
//   FEED_KEYS  comma-separated pinned validator feed public keys (64 hex)
// Optional var CACHE_SECONDS (default 60).
// Optional var CHALLENGE_NAMES: JSON object of Challenge id to display name, served at
//   /data/names.json (else the build's data/names.json, else the page title-cases the id).
//
// Fail closed:
// - a static build made from FIXTURE data is never served (503 everywhere);
// - the fixture key is never trusted;
// - a refused feed shows the last statically built board for it, marked
//   REFUSED with its reason, or nothing; never a partial board;
// - a feed URL whose door answers 404 (no feed published yet) adds no board: a Challenge named in
//   the display names then shows "Launching soon", so all the launch URLs can be set from day one.
//
// Design showcase replays stay static: they need Carbon's Python optimizer,
// so they are rebuilt and redeployed when the incumbent changes.

import {FETCH_HEADERS, FeedRefused, aliasSlugs, boardSlug, entry, panelSummary, parse, project, projectV2, restamp, trust} from "./feed.mjs";
// DASHBOARD-02 S3: /data/network.json from the signed network snapshots in
// the optional secret SNAPSHOT_URLS, checked against FEED_KEYS (404 unset).
import {liveNetwork} from "./snapshot.mjs";
// The door queue panel: /data/queue/<slug>.json from each door's public, unsigned queue document (queue.mjs).
import {doorPanels, queueUrl} from "./queue.mjs";
// Public submission buyback & burn panels: /data/fees.json and /data/fees/<slug>.json (fees.mjs).
import {DASHBOARD_FEES_SCHEMA, MIN_FEE_RAO, MIN_GAMMA_FEE_UNITS, SN116_RECEIVER, Sn116BurnLedger, doorFeesWithFallback, feesUrl, liveFees, minerGammaBalance, taoUsdSpot} from "./fees.mjs";
export {Sn116BurnLedger};
// Live Finney SN116 Miner Hold Bonus & Holdernomics endpoint: /api/miner-bonus.json (miner_bonus.mjs).
import {buildLiveMinerBonusPayload} from "./miner_bonus.mjs";

const CORS_API_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
  "Access-Control-Allow-Headers": "Accept, Content-Type",
};

const INDEX_SCHEMA = "carbon.dashboard.index.v1";
const MAX_FEED_BYTES = 16 * 2 ** 20;
const SECURITY_HEADERS = {
  "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer",
  "X-Frame-Options": "DENY",
  "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
};

function withHeaders(response, extra = {}) {
  const out = new Response(response.body, response);
  for (const [k, v] of Object.entries({...SECURITY_HEADERS, ...extra})) out.headers.set(k, v);
  return out;
}
function json(value, status = 200, seconds = 0) {
  return withHeaders(new Response(JSON.stringify(value) + "\n", {status, headers: {"Content-Type": "application/json; charset=utf-8"}}),
    {"Cache-Control": seconds ? `public, max-age=${seconds}` : "no-store"});
}
function plain(text, status) {
  return withHeaders(new Response(text + "\n", {status, headers: {"Content-Type": "text/plain; charset=utf-8"}}), {"Cache-Control": "no-store"});
}
async function asset(env, request, path) {
  const response = await env.ASSETS.fetch(new Request(new URL(path, request.url), {method: "GET"}));
  if (!response.ok) return null;
  try { return await response.json(); } catch { return null; }
}
const list = value => String(value || "").split(",").map(s => s.trim()).filter(Boolean);

// The optional var CHALLENGE_NAMES: a JSON object of Challenge id to display name (a plain label,
// as build.py's NAME_PATTERN). Anything else is ignored, so the page shows the title-cased id.
// A value may also be {name, status, door, about, order} (build.py STATUS_PATTERN, ABOUT_PATTERN, DOOR_PATTERN).
const NAME_PATTERN = /^[A-Za-z0-9][A-Za-z0-9 ._&'+-]{0,39}$/;
const STATUS_PATTERN = /^[A-Za-z0-9][A-Za-z0-9 ._&'+:,-]{0,59}$/;
const ABOUT_PATTERN = /^[A-Za-z0-9][A-Za-z0-9 ._&'+:,()\/-]{0,89}$/;
const DOOR_PATTERN = /^https:\/\/[A-Za-z0-9.-]+(:\d{1,5})?(\/[A-Za-z0-9._~\/-]*)?$/;
export function liveNames(env) {
  if (!env.CHALLENGE_NAMES) return null;
  try {
    const given = JSON.parse(env.CHALLENGE_NAMES);
    if (!given || typeof given !== "object" || Array.isArray(given)) return null;
    const names = {};
    for (const [id, value] of Object.entries(given)) {
      const entry = value && typeof value === "object" && !Array.isArray(value);
      const name = entry ? value.name : value;
      if (typeof name !== "string" || !NAME_PATTERN.test(name)) return null;
      if (entry) {
        if (Object.keys(value).some(k => !["name", "status", "door", "about", "order"].includes(k))) return null;
        if (value.status !== undefined && !(typeof value.status === "string" && STATUS_PATTERN.test(value.status))) return null;
        if (value.about !== undefined && !(typeof value.about === "string" && ABOUT_PATTERN.test(value.about))) return null;
        if (value.order !== undefined && !(Number.isSafeInteger(value.order) && value.order >= 1 && value.order <= 99)) return null;
        if (value.door !== undefined && !(typeof value.door === "string" && DOOR_PATTERN.test(value.door))) return null;
      }
      names[id] = value;
    }
    return Object.keys(names).length ? {schema: "carbon.dashboard.names.v1", names} : null;
  } catch { return null; }
}

export function config(env) {
  const urls = list(env.FEED_URLS);
  if (!urls.length || urls.some(u => !u.startsWith("https://"))) throw new FeedRefused("feed_not_configured");
  let pinned;
  try { pinned = trust(list(env.FEED_KEYS)); } catch { throw new FeedRefused("feed_keys_invalid"); }
  const seconds = Math.max(0, Math.min(600, Number(env.CACHE_SECONDS ?? 60) || 0));
  return {urls, pinned, seconds};
}

async function fetchFeed(url, seconds, fetcher) {
  const response = await fetcher(url, {headers: FETCH_HEADERS, cf: {cacheTtl: seconds, cacheEverything: true}, signal: AbortSignal.timeout(7000)});
  // 404: the validator's door serves no feed for this Challenge yet. The Challenge then shows as
  // "Launching soon" (liveSite skips it); any other failure is shown as a refused card.
  if (response.status === 404) throw new FeedRefused("feed_not_published");
  if (!response.ok) throw new FeedRefused("feed_unavailable", String(response.status));
  const body = await response.text();
  if (body.length > MAX_FEED_BYTES) throw new FeedRefused("feed_too_large");
  return parse(body);
}

// In-isolate last-good board cache keyed by feed URL so transient door restarts (5xx / timeout / connection reset,
// where fetchFeed throws before any document parses) keep serving the latest accepted board instead of dropping it.
const LAST_GOOD = new Map();

function cloneJson(value) {
  return JSON.parse(JSON.stringify(value));
}

function inferChallengeIdFromFeedUrl(feedUrl, env) {
  try {
    const parsed = new URL(feedUrl);
    const match = /\/carbon\/v1\/feed\/([A-Za-z0-9._-]+)\/?$/.exec(parsed.pathname);
    if (match) return match[1];
    const configured = liveNames(env)?.names || {};
    for (const [cid, meta] of Object.entries(configured)) {
      if (meta && typeof meta === "object" && typeof meta.door === "string") {
        try {
          if (new URL(meta.door).origin === parsed.origin) return cid;
        } catch { /* ignore malformed door */ }
      }
    }
  } catch { /* ignore malformed feedUrl */ }
  return null;
}

async function resolveBuiltSlugForFeedUrl(env, request, feedUrl, takenBoards) {
  const cid = inferChallengeIdFromFeedUrl(feedUrl, env);
  if (!cid) return null;
  const built = await asset(env, request, "/data/index.json");
  if (!built || built.fixture !== false || !Array.isArray(built.boards)) return null;
  let candidate = null;
  for (const row of built.boards) {
    const s = row && typeof row.slug === "string" ? row.slug : null;
    if (!s || takenBoards.has(s)) continue;
    const rowCid = row?.challenge?.id;
    if (rowCid === cid || s.startsWith(`${cid}--`) || s.startsWith(`${cid}-`)) {
      candidate = s;
    }
  }
  return candidate;
}

const CLOSED_SCHEMA = "carbon.dashboard.closed.v1";
const CLOSED_CODE = "version_closed";

// True when version a is newer than version b (dotted numbers, e.g. "1.2" > "1.1").
function newerVersion(a, b) {
  const pa = String(a ?? "").split(".").map(Number);
  const pb = String(b ?? "").split(".").map(Number);
  if (pa.some(Number.isNaN) || pb.some(Number.isNaN)) return false;
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const x = pa[i] ?? 0;
    const y = pb[i] ?? 0;
    if (x !== y) return x > y;
  }
  return false;
}

// Every board, as build.py's index and boards, from the live feeds.
export async function liveSite(env, request, fetcher = fetch, now = Math.floor(Date.now() / 1000)) {
  const {urls, pinned} = config(env);
  const seconds = config(env).seconds;
  const entries = new Map();
  const boards = new Map();
  const boardsV2 = new Map();
  // each board's feed URL (the door queue panel reads that door's queue: two versions of one Challenge are two doors)
  const feeds = new Map();
  const fetched = await Promise.all(
    urls.map(url => fetchFeed(url, seconds, fetcher).then(
      document => ({ok: true, document}),
      error => ({ok: false, error}),
    )),
  );
  let n = 0;
  for (let idx = 0; idx < urls.length; idx++) {
    const url = urls[idx];
    const outcome = fetched[idx];
    let document = outcome.ok ? outcome.document : null;
    try {
      if (!outcome.ok) throw outcome.error;
      const board = await project(document, pinned);
      if (boards.has(board.slug)) throw new FeedRefused("duplicate_board");
      board.feed_state = {state: "ACCEPTED", code: null};
      board.showcase_panel = panelSummary(board.showcase_panel);
      const projectedV2 = {...projectV2(board, now), feed_state: board.feed_state};
      boards.set(board.slug, board);
      boardsV2.set(board.slug, projectedV2);
      entries.set(board.slug, entry(board));
      feeds.set(board.slug, url);
      LAST_GOOD.set(url, {slug: board.slug, board: cloneJson(board), boardV2: cloneJson(projectedV2)});
    } catch (error) {
      if (error instanceof FeedRefused && error.code === "feed_not_published") { n += 1; continue; }
      const code = error instanceof FeedRefused ? error.code : "feed_unavailable";
      let slug = null;
      let older = null;
      let version = null;
      try {
        const deviceClass = document.device_class || (document.submissions?.[0]?.device_class) || "no-class";
        version = document.challenge.version;
        slug = boardSlug(document.challenge.id, deviceClass, version);
        older = boardSlug(document.challenge.id, deviceClass);
      } catch { slug = null; older = null; }

      const cached = document === null ? LAST_GOOD.get(url) : null;
      if (cached && !boards.has(cached.slug)) {
        const keptBoard = {...cloneJson(cached.board), feed_state: {state: "REFUSED", code}};
        const keptV2 = {...restamp(cloneJson(cached.boardV2), now), slug: cached.slug, feed_state: keptBoard.feed_state};
        boards.set(cached.slug, keptBoard);
        boardsV2.set(cached.slug, keptV2);
        entries.set(cached.slug, entry(keptBoard));
        feeds.set(cached.slug, url);
        n += 1;
        continue;
      }

      if (!slug && document === null) {
        slug = await resolveBuiltSlugForFeedUrl(env, request, url, boards);
      }
      let previous = slug && !boards.has(slug) ? await asset(env, request, `/data/boards/${slug}.json`) : null;
      let keptPath = `/data/v2/${slug}.json`;
      if (!previous && slug && older && older !== slug && !boards.has(slug)) {
        // the last good board of a build before the version was in the slug (Lead audit #3), if it is this version's
        const found = await asset(env, request, `/data/boards/${older}.json`);
        if (found && found.challenge && found.challenge.version === version) {
          previous = {...found, slug};
          keptPath = `/data/v2/${older}.json`;
        }
      }
      if (previous && previous.fixture === false) {
        previous.feed_state = {state: "REFUSED", code};
        boards.set(slug, previous);
        entries.set(slug, entry(previous));
        feeds.set(slug, url);
        const kept = await asset(env, request, keptPath);
        if (kept && kept.fixture === false) boardsV2.set(slug, {...restamp(kept, now), slug, feed_state: previous.feed_state});
      } else {
        entries.set(slug && !entries.has(slug) ? slug : `unreadable-${n}`, {slug: null, state: "REFUSED", code});
      }
    }
    n += 1;
  }
  // Boards of closed versions (their door takes no more submissions) stay on the page from the saved, signed boards built
  // into this site (data/closed.json), marked version_closed, until the first crown on a newer version of the same
  // Challenge. They need no feed URL: the door may be gone.
  const closed = await asset(env, request, "/data/closed.json");
  if (closed && closed.schema === CLOSED_SCHEMA && Array.isArray(closed.boards)) {
    for (const row of closed.boards) {
      const slug = row && typeof row.slug === "string" ? row.slug : null;
      if (!slug || boards.has(slug)) continue;
      const crowned = [...boards.values()].some(b => b.challenge && b.challenge.id === row.challenge_id
        && newerVersion(b.challenge.version, row.version) && b.incumbent !== null && b.incumbent !== undefined);
      if (crowned) continue;
      const saved = await asset(env, request, `/data/boards/${slug}.json`);
      if (!saved || saved.fixture !== false) continue;
      const keptBoard = {...saved, feed_state: {state: "REFUSED", code: CLOSED_CODE}};
      boards.set(slug, keptBoard);
      entries.set(slug, entry(keptBoard));
      const savedV2 = await asset(env, request, `/data/v2/${slug}.json`);
      if (savedV2 && savedV2.fixture === false) boardsV2.set(slug, {...restamp(savedV2, now), slug, feed_state: keptBoard.feed_state});
    }
  }
  const keys = [...entries.keys()].sort();
  // a version-less slug (links made before Lead audit #3) opens the newest version's board
  const aliases = aliasSlugs([...boards.values()]);
  const resolve = slug => (boards.has(slug) ? slug : aliases.get(slug));
  return {index: {schema: INDEX_SCHEMA, fixture: false, boards: keys.map(k => entries.get(k))}, boards, boardsV2, feeds, resolve};
}

function buildSubtensorServiceDocs(baseOrigin, namesDoc) {
  const origin = typeof baseOrigin === "string" && baseOrigin.startsWith("https://")
    ? baseOrigin.replace(/\/+$/u, "")
    : "https://dashboard.carbonphysics.ai";
  const nameMap = namesDoc && namesDoc.names && typeof namesDoc.names === "object" ? namesDoc.names : {};
  const challenges = Object.entries(nameMap)
    .map(([cid, meta]) => {
      const obj = meta && typeof meta === "object" && !Array.isArray(meta) ? meta : null;
      return {
        challenge_id: cid,
        name: obj && typeof obj.name === "string" ? obj.name : (typeof meta === "string" ? meta : cid),
        door: obj && typeof obj.door === "string" ? obj.door : null,
        intake_url: obj && typeof obj.door === "string" ? `${obj.door.replace(/\/+$/u, "")}/carbon/v1/construction/intake` : null,
        order: obj && Number.isSafeInteger(obj.order) ? obj.order : 99,
      };
    })
    .sort((a, b) => a.order - b.order || a.challenge_id.localeCompare(b.challenge_id));

  const servicesJson = {
    version: 1,
    name: "Carbon Subnet 116 — Blind JAX Physics Evaluation",
    description: "Blind 3D PDE reference-solver evaluation across 12 live Bittensor SN116 engineering challenges. Dual-rail miner submission fees: 2.25 gamma ($2.25 USD) via spend-gamma or 0.0125 TAO via stake-burn.",
    publishers: [{netuid: 116, hotkey: SN116_RECEIVER}],
    services: [{type: "openapi", endpoint: `${origin}/services/openapi.json`}],
    payments: [{type: "gamma", signature: "btauth/1", balance: `${origin}/api/gamma-balance.json`}],
    pricing: `${origin}/services/pricing.json`,
    docs: "https://github.com/carbonphysicsai/Carbon/blob/main/kits/README.md",
  };

  const pricingJson = {
    schema: "carbon.services.pricing.v1",
    netuid: 116,
    service_hotkey: SN116_RECEIVER,
    unit: "paid_official_exam_submission",
    free_pre_grading_refusal_credit: true,
    rails: {
      gamma: {
        enabled: true,
        recommended: true,
        amount_gamma: "2.25",
        amount_usd: "2.25",
        amount_gamma_units: MIN_GAMMA_FEE_UNITS,
        extrinsic: "SubtensorModule.spend_gamma",
        tx_gas_fee_tao: "0",
      },
      tao_burn_fallback: {
        enabled: true,
        amount_tao: "0.0125",
        amount_rao: MIN_FEE_RAO,
        extrinsic: "SubtensorModule.add_stake_burn",
      },
    },
    challenges,
  };

  const openapiJson = {
    openapi: "3.1.0",
    info: {
      title: "Carbon Subnet 116 Evaluation & Gamma Service API",
      version: "1.0.0",
      description: "Public service discovery, dual-rail Gamma/TAO submission pricing, hotkey Gamma credit telemetry, and live leaderboard feeds for Bittensor Subnet 116.",
    },
    servers: [{url: origin}],
    tags: [
      {name: "Pricing & Gamma", description: "Dual-rail 2.25 gamma ($2.25 USD) and 0.0125 TAO submission pricing and hotkey Gamma spend balance."},
      {name: "Leaderboards & Burns", description: "Signed 12-challenge leaderboard feeds and on-chain SN116 buyback-and-burn totals."},
    ],
    components: {
      securitySchemes: {
        btauth: {type: "apiKey", in: "header", name: "X-Bittensor-Signature"},
      },
    },
    paths: {
      "/services/pricing.json": {
        get: {
          operationId: "getSubmissionPricing",
          summary: "Read dual-rail Gamma ($2.25) and TAO (0.0125 TAO) submission pricing and active door intake URLs",
          tags: ["Pricing & Gamma"],
          security: [],
          responses: {"200": {description: "Dual-rail submission pricing and active SN116 doors"}},
        },
      },
      "/api/gamma-balance.json": {
        get: {
          operationId: "getMinerGammaBalance",
          summary: "Read on-chain SN116 Gamma minted and spent totals for a miner hotkey",
          tags: ["Pricing & Gamma"],
          security: [{btauth: []}, {}],
          parameters: [
            {
              name: "hotkey",
              in: "query",
              required: false,
              description: "Miner SS58 hotkey address",
              schema: {type: "string", example: SN116_RECEIVER},
            },
          ],
          responses: {"200": {description: "Miner Gamma spend and deposit balance record"}},
        },
      },
      "/data/index.json": {
        get: {
          operationId: "listActiveChallenges",
          summary: "List all active Subnet 116 physics challenges and board states",
          tags: ["Leaderboards & Burns"],
          security: [],
          responses: {"200": {description: "Active SN116 challenge index"}},
        },
      },
      "/data/fees.json": {
        get: {
          operationId: "getBuybackAndBurnStats",
          summary: "Read live on-chain SN116 TAO & Gamma buyback-and-burn aggregates",
          tags: ["Leaderboards & Burns"],
          security: [],
          responses: {"200": {description: "On-chain SN116 buyback-and-burn ledger"}},
        },
      },
    },
  };

  return {servicesJson, pricingJson, openapiJson};
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const isCorsRoute =
      url.pathname === "/services.json" ||
      url.pathname === "/services/openapi.json" ||
      url.pathname === "/services/pricing.json" ||
      url.pathname === "/api/gamma-balance.json" ||
      url.pathname === "/api/miner-bonus.json" ||
      url.pathname === "/data/fees.json" ||
      url.pathname.startsWith("/data/fees/");
    if (isCorsRoute && request.method === "OPTIONS") {
      return withHeaders(new Response(null, {status: 204}), {...CORS_API_HEADERS, "Cache-Control": "public, max-age=600"});
    }
    if (request.method !== "GET" && request.method !== "HEAD") return plain("Method not allowed", 405);
    const built = await asset(env, request, "/data/index.json");
    if (!built || built.fixture !== false) {
      return plain("This build is not servable: it carries fixture data or no production index.", 503);
    }
    if (
      url.pathname === "/services.json" ||
      url.pathname === "/services/openapi.json" ||
      url.pathname === "/services/pricing.json"
    ) {
      const namesDoc = liveNames(env) ?? await asset(env, request, "/data/names.json");
      const docs = buildSubtensorServiceDocs(url.origin, namesDoc);
      const bodyObj =
        url.pathname === "/services.json"
          ? docs.servicesJson
          : url.pathname === "/services/openapi.json"
            ? docs.openapiJson
            : docs.pricingJson;
      return withHeaders(
        new Response(JSON.stringify(bodyObj, null, 2) + "\n", {
          status: 200,
          headers: {"Content-Type": "application/json; charset=utf-8"},
        }),
        {...CORS_API_HEADERS, "Cache-Control": "public, max-age=60"},
      );
    }
    if (url.pathname === "/api/gamma-balance.json") {
      const hk = url.searchParams.get("hotkey") || "";
      const payload = await minerGammaBalance(hk, env);
      return withHeaders(
        new Response(JSON.stringify(payload) + "\n", {
          status: 200,
          headers: {"Content-Type": "application/json; charset=utf-8"},
        }),
        {...CORS_API_HEADERS, "Cache-Control": "no-store"},
      );
    }
    if (url.pathname === "/api/miner-bonus.json") {
      const seconds = Math.max(0, Math.min(300, Number(env.CACHE_SECONDS ?? 60) || 0));
      let keeperDoc = null;
      if (typeof env.LOYALTY_JSON_URL === "string" && env.LOYALTY_JSON_URL.startsWith("https://")) {
        try {
          const r = await fetch(env.LOYALTY_JSON_URL, {headers: FETCH_HEADERS, cf: {cacheTtl: seconds, cacheEverything: true}, signal: AbortSignal.timeout(4000)});
          if (r.ok) keeperDoc = await r.json();
        } catch { /* fall back to static loyalty.json */ }
      }
      if (!keeperDoc) keeperDoc = await asset(env, request, "/data/loyalty.json");
      const namesDoc = liveNames(env) ?? await asset(env, request, "/data/names.json");
      const nameMap = namesDoc && namesDoc.names && typeof namesDoc.names === "object" ? namesDoc.names : {};
      const labelFor = cid => {
        const entry = nameMap[cid];
        if (typeof entry === "string" && entry) return entry;
        if (entry && typeof entry === "object" && typeof entry.name === "string" && entry.name) return entry.name;
        return cid;
      };
      const challengeByHotkey = {};
      const kingSinceEpochByHotkey = {};
      const addIncumbent = (hk, cid, sinceEp = null) => {
        if (!hk || !cid) return;
        const lbl = labelFor(cid);
        if (!challengeByHotkey[hk]) challengeByHotkey[hk] = lbl;
        else if (!challengeByHotkey[hk].includes(lbl)) challengeByHotkey[hk] += " · " + lbl;
        if (Number.isSafeInteger(sinceEp) && sinceEp > 0) {
          kingSinceEpochByHotkey[hk] = kingSinceEpochByHotkey[hk]
            ? Math.min(kingSinceEpochByHotkey[hk], sinceEp)
            : sinceEp;
        }
      };
      if (LAST_GOOD.size > 0) {
        for (const cached of LAST_GOOD.values()) {
          const b = cached && cached.board;
          const v2 = cached && cached.boardV2;
          const sinceEp = v2 && v2.launch && Number.isSafeInteger(v2.launch.king_since_epoch) ? v2.launch.king_since_epoch : null;
          if (b && b.incumbent && b.challenge && b.challenge.id) addIncumbent(b.incumbent, b.challenge.id, sinceEp);
        }
      } else if (Array.isArray(built.boards)) {
        for (const b of built.boards) {
          if (b && b.incumbent && b.challenge && b.challenge.id) addIncumbent(b.incumbent, b.challenge.id);
        }
      }
      const queryKey = url.searchParams.get("key") || "";
      const payload = await buildLiveMinerBonusPayload(env, {keeperDoc, queryKey, challengeByHotkey, kingSinceEpochByHotkey});
      return withHeaders(
        new Response(JSON.stringify(payload) + "\n", {status: 200, headers: {"Content-Type": "application/json; charset=utf-8"}}),
        {...CORS_API_HEADERS, "Cache-Control": queryKey ? "no-store" : seconds ? `public, max-age=${seconds}` : "no-store"},
      );
    }
    const v2 = url.pathname.startsWith("/data/v2/");
    if (url.pathname === "/data/index.json" || url.pathname.startsWith("/data/boards/") || v2) {
      let site;
      try {
        site = await liveSite(env, request);
      } catch (error) {
        return plain("Feed not configured: " + (error.code || "error"), 503);
      }
      const seconds = config(env).seconds;
      // No signed network snapshot is served yet (S3), so the page never asks.
      if (url.pathname === "/data/index.json") return json({...site.index, brand_assets: built.brand_assets || [], network: false, showcase: built.showcase !== false}, 200, seconds);
      const prefix = v2 ? "/data/v2/" : "/data/boards/";
      const slug = decodeURIComponent(url.pathname.slice(prefix.length)).replace(/\.json$/, "");
      const board = (v2 ? site.boardsV2 : site.boards).get(site.resolve(slug));
      return board ? json(board, 200, seconds) : plain("No such board", 404);
    }
    if (url.pathname === "/data/names.json") {
      const names = liveNames(env) ?? await asset(env, request, "/data/names.json");
      return names ? json(names, 200, Math.max(0, Math.min(600, Number(env.CACHE_SECONDS ?? 60) || 0))) : plain("No display names", 404);
    }
    if (url.pathname === "/data/loyalty.json") {
      const loyalty = await asset(env, request, "/data/loyalty.json");
      return loyalty ? json(loyalty, 200, Math.max(0, Math.min(600, Number(env.CACHE_SECONDS ?? 60) || 0))) : plain("No loyalty snapshot", 404);
    }
    if (url.pathname === "/data/network.json") {
      let network;
      try { network = await liveNetwork(env); } catch (error) { return plain("Network snapshot not configured: " + (error.code || "error"), 503); }
      return network ? json(network.view, 200, network.seconds) : plain("Network snapshot not configured", 404);
    }
    if (url.pathname.startsWith("/data/queue/")) {
      let cfg;
      let site;
      try { cfg = config(env); site = await liveSite(env, request); } catch (error) { return plain("Feed not configured: " + (error.code || "error"), 503); }
      const slug = decodeURIComponent(url.pathname.slice("/data/queue/".length)).replace(/\.json$/, "");
      // the board's own door (two versions of one Challenge are two doors with one challenge id in their URLs)
      const key = site.resolve(slug);
      const feed = key ? site.feeds.get(key) : undefined;
      if (!feed || !queueUrl(feed)) return plain("No such board", 404);
      // v4 (counts of what actually runs + rows) when the door serves it; else the v1 counts and the v3 rows, each failing on its own
      return json(await doorPanels(feed, fetch, FETCH_HEADERS, cfg.seconds), 200, cfg.seconds);
    }
    if (url.pathname === "/data/fees.json") {
      let cfg;
      let site;
      try { cfg = config(env); site = await liveSite(env, request); } catch (error) { return plain("Feed not configured: " + (error.code || "error"), 503); }
      const ttl = cfg.seconds ? Math.min(30, cfg.seconds) : 0;
      const payload = await liveFees(site, fetch, FETCH_HEADERS, cfg.seconds, env);
      return withHeaders(
        new Response(JSON.stringify(payload) + "\n", {status: 200, headers: {"Content-Type": "application/json; charset=utf-8"}}),
        {...CORS_API_HEADERS, "Cache-Control": ttl ? `public, max-age=${ttl}` : "no-store"},
      );
    }
    if (url.pathname.startsWith("/data/fees/")) {
      let cfg;
      let site;
      try { cfg = config(env); site = await liveSite(env, request); } catch (error) { return plain("Feed not configured: " + (error.code || "error"), 503); }
      const slug = decodeURIComponent(url.pathname.slice("/data/fees/".length)).replace(/\.json$/, "");
      const key = site.resolve(slug);
      const feed = key ? site.feeds.get(key) : undefined;
      if (!feed || !feesUrl(feed)) return plain("No such board", 404);
      const board = key && site.boards ? site.boards.get(key) : null;
      const [tao_usd, panel] = await Promise.all([
        taoUsdSpot(fetch, FETCH_HEADERS, Math.max(60, cfg.seconds), env.TAO_USD_URL || null),
        doorFeesWithFallback(feed, fetch, FETCH_HEADERS, cfg.seconds, env, board),
      ]);
      const ttl = cfg.seconds ? Math.min(30, cfg.seconds) : 0;
      return withHeaders(
        new Response(JSON.stringify({schema: DASHBOARD_FEES_SCHEMA, tao_usd, panel}) + "\n", {status: 200, headers: {"Content-Type": "application/json; charset=utf-8"}}),
        {...CORS_API_HEADERS, "Cache-Control": ttl ? `public, max-age=${ttl}` : "no-store"},
      );
    }
    if (url.pathname.startsWith("/data/")) return plain("Not found", 404);
    return withHeaders(await env.ASSETS.fetch(request));
  },
};
