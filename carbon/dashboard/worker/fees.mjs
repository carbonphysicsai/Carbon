// Public submission buyback & burn aggregator (carbon/challenge_validator/fees_public.py, schema carbon.fees.public.v1).
//
// Each fee-enabled door serves GET /carbon/v1/fees/<challenge_id> with closed aggregate counts of finalized paid
// on-chain Subtensor AddStakeBurn extrinsics (all_time and current exam). The Worker derives /carbon/v1/fees/<id>
// from each configured FEED_URLS (/carbon/v1/feed/<id>), validates the closed shape, pairs it with a 60s edge-cached
// server-side TAO/USD spot ticker (so the browser keeps connect-src 'self'), and serves /data/fees.json and
// /data/fees/<slug>.json. Fail-isolated: a missing door (404), refused fee body, or unreachable price ticker never
// throws or affects any signed score board.

export const FEES_SCHEMA = "carbon.fees.public.v1";
export const DASHBOARD_FEES_SCHEMA = "carbon.dashboard.fees.v1";
export const KRAKEN_TAO_USD_URL = "https://api.kraken.com/0/public/Ticker?pair=TAOUSD";
export const COINBASE_TAO_USD_URL = "https://api.coinbase.com/v2/prices/TAO-USD/spot";

const MAX_FEES_BYTES = 4096;
const MAX_TICKER_BYTES = 16384;
const FIELDS = ["all_time", "as_of", "challenge_id", "challenge_version", "exam", "latest_burn_block", "netuid", "schema"];
const BUCKET_FIELDS = ["alpha_burned_rao", "paid_burns", "tao_burned_rao", "unique_miners"];
const MAX_COUNT = 10 ** 9;
const MAX_RAO = Number.MAX_SAFE_INTEGER;
const MAX_BLOCK = 10 ** 12;
const MAX_TAO_USD = 10 ** 6;
const ID = /^[a-z0-9][a-z0-9-]{0,63}$/u;
const VERSION = /^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$/u;
const UTC = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/u;

export class FeesRefused extends Error {
  constructor(code) { super(code); this.code = code; }
}

const isDict = v => v !== null && typeof v === "object" && !Array.isArray(v);
const sameKeys = (o, names) => isDict(o) && Object.keys(o).sort().join("\u0000") === [...names].sort().join("\u0000");
const intIn = (v, min, max) => Number.isSafeInteger(v) && v >= min && v <= max;

function checkBucket(raw) {
  if (!sameKeys(raw, BUCKET_FIELDS)) throw new FeesRefused("fees_bucket_fields");
  const {paid_burns, unique_miners, tao_burned_rao, alpha_burned_rao} = raw;
  if (!intIn(paid_burns, 0, MAX_COUNT) || !intIn(unique_miners, 0, paid_burns)
      || !intIn(tao_burned_rao, 0, MAX_RAO) || !intIn(alpha_burned_rao, 0, MAX_RAO)) {
    throw new FeesRefused("fees_bucket_values");
  }
  if (paid_burns === 0 && (tao_burned_rao !== 0 || alpha_burned_rao !== 0)) {
    throw new FeesRefused("fees_zero_burns_nonzero_rao");
  }
  return {paid_burns, unique_miners, tao_burned_rao, alpha_burned_rao};
}

// Validate a raw JSON text against carbon.fees.public.v1 for challengeId, or throw FeesRefused.
export function checkFees(text, challengeId) {
  if (typeof text !== "string" || text.length > MAX_FEES_BYTES) throw new FeesRefused("fees_too_large");
  let doc;
  try { doc = JSON.parse(text); } catch { throw new FeesRefused("fees_not_json"); }
  if (!sameKeys(doc, FIELDS) || doc.schema !== FEES_SCHEMA) throw new FeesRefused("fees_fields");
  if (!ID.test(challengeId) || doc.challenge_id !== challengeId
      || typeof doc.challenge_version !== "string" || !VERSION.test(doc.challenge_version)) {
    throw new FeesRefused("fees_challenge");
  }
  if (!intIn(doc.netuid, 1, 65535)) throw new FeesRefused("fees_netuid");
  const all_time = checkBucket(doc.all_time);
  const exam = checkBucket(doc.exam);
  for (const k of BUCKET_FIELDS) {
    if (exam[k] > all_time[k]) throw new FeesRefused("fees_exam_exceeds_all_time");
  }
  const latest = doc.latest_burn_block;
  if (all_time.paid_burns === 0) {
    if (latest !== null) throw new FeesRefused("fees_latest_block");
  } else if (!intIn(latest, 1, MAX_BLOCK)) {
    throw new FeesRefused("fees_latest_block");
  }
  if (typeof doc.as_of !== "string" || !UTC.test(doc.as_of)) throw new FeesRefused("fees_time");
  return {
    netuid: doc.netuid,
    challenge_id: doc.challenge_id,
    challenge_version: doc.challenge_version,
    all_time,
    exam,
    latest_burn_block: latest,
    as_of: doc.as_of,
  };
}

// Derive GET /carbon/v1/fees/<id> from a door's GET /carbon/v1/feed/<id> URL; null for any other shape.
export function feesUrl(feedUrl) {
  let url;
  try { url = new URL(feedUrl); } catch { return null; }
  const m = /^\/carbon\/v1\/feed\/([^/]+)$/u.exec(url.pathname);
  if (url.protocol !== "https:" || !m) return null;
  return {url: `${url.origin}/carbon/v1/fees/${m[1]}`, challengeId: decodeURIComponent(m[1])};
}

// Fetch and check one door's public fee aggregate; never throws.
export async function doorFees(feedUrl, fetcher, headers, ttl) {
  const target = feesUrl(feedUrl);
  if (!target) return {state: "UNAVAILABLE", code: "fees_url", fees: null};
  try {
    const response = await fetcher(target.url, {headers, cf: {cacheTtl: ttl, cacheEverything: true}, signal: AbortSignal.timeout(8000)});
    if (response.status === 404) return {state: "NOT_SERVED", code: null, fees: null};
    if (!response.ok) return {state: "UNAVAILABLE", code: "fees_http_" + response.status, fees: null};
    return {state: "ACCEPTED", code: null, fees: checkFees(await response.text(), target.challengeId)};
  } catch (error) {
    return {state: "UNAVAILABLE", code: error instanceof FeesRefused ? error.code : "fees_unreachable", fees: null};
  }
}

function validPrice(raw) {
  const n = typeof raw === "string" || typeof raw === "number" ? Number(raw) : NaN;
  if (!Number.isFinite(n) || n <= 0 || n > MAX_TAO_USD) return null;
  return Math.round(n * 100) / 100;
}

export function parseTaoUsdTicker(text) {
  if (typeof text !== "string" || text.length > MAX_TICKER_BYTES) return null;
  let doc;
  try { doc = JSON.parse(text); } catch { return null; }
  if (!isDict(doc)) return null;
  // 1. Kraken: {error: [], result: {TAOUSD: {c: ["151.50", ...]}}}
  if (Array.isArray(doc.error) && doc.error.length === 0 && isDict(doc.result)) {
    for (const pair of Object.values(doc.result)) {
      if (isDict(pair) && Array.isArray(pair.c) && pair.c.length > 0) {
        const p = validPrice(pair.c[0]);
        if (p !== null) return p;
      }
    }
  }
  // 2. Coinbase: {data: {base: "TAO", currency: "USD", amount: "151.50"}}
  if (isDict(doc.data) && (!doc.data.currency || doc.data.currency === "USD")) {
    const p = validPrice(doc.data.amount);
    if (p !== null) return p;
  }
  // 3. Minimal custom HTTPS feed: {tao_usd: 151.5}
  if ("tao_usd" in doc) return validPrice(doc.tao_usd);
  return null;
}

// Fetch live spot TAO/USD (60s edge-cached); returns number or null, never throws.
export async function taoUsdSpot(fetcher, headers, ttl = 60, customUrl = null) {
  const cacheTtl = Math.max(30, Math.min(600, Number(ttl) || 60));
  const candidates = [];
  if (typeof customUrl === "string" && customUrl.trim()) {
    try {
      const u = new URL(customUrl.trim());
      if (u.protocol === "https:") candidates.push(u.toString());
    } catch { /* ignore invalid custom URL */ }
  }
  candidates.push(KRAKEN_TAO_USD_URL, COINBASE_TAO_USD_URL);
  for (const url of candidates) {
    try {
      const response = await fetcher(url, {headers, cf: {cacheTtl, cacheEverything: true}, signal: AbortSignal.timeout(4000)});
      if (!response.ok) continue;
      const price = parseTaoUsdTicker(await response.text());
      if (price !== null) return price;
    } catch {
      // Try next ticker source
    }
  }
  return null;
}

// Build the aggregated /data/fees.json payload across a liveSite's configured doors (netuid 116 aggregate + per-slug panels).
export async function liveFees(site, fetcher, headers, ttl, env = {}) {
  const entries = [...site.feeds.entries()];
  const [spot, ...panels] = await Promise.all([
    taoUsdSpot(fetcher, headers, Math.max(60, ttl), env.TAO_USD_URL || null),
    ...entries.map(([, feedUrl]) => doorFees(feedUrl, fetcher, headers, ttl)),
  ]);

  const boards = {};
  const seenDoors = new Set();
  const allSum = {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0};
  const examSum = {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0};
  let latestBlock = null;
  let newestAsOf = null;
  let acceptedMainnet = 0;

  for (let i = 0; i < entries.length; i++) {
    const [slug] = entries[i];
    const panel = panels[i];
    boards[slug] = panel;
    if (panel.state !== "ACCEPTED" || !panel.fees || panel.fees.netuid !== 116) continue;
    const f = panel.fees;
    const doorKey = `${f.netuid}:${f.challenge_id}:${f.challenge_version}`;
    if (seenDoors.has(doorKey)) continue;
    seenDoors.add(doorKey);
    acceptedMainnet += 1;
    allSum.paid_burns += f.all_time.paid_burns;
    allSum.tao_burned_rao += f.all_time.tao_burned_rao;
    allSum.alpha_burned_rao += f.all_time.alpha_burned_rao;
    examSum.paid_burns += f.exam.paid_burns;
    examSum.tao_burned_rao += f.exam.tao_burned_rao;
    examSum.alpha_burned_rao += f.exam.alpha_burned_rao;
    if (f.latest_burn_block !== null && (latestBlock === null || f.latest_burn_block > latestBlock)) {
      latestBlock = f.latest_burn_block;
    }
    if (newestAsOf === null || f.as_of > newestAsOf) newestAsOf = f.as_of;
  }

  return {
    schema: DASHBOARD_FEES_SCHEMA,
    netuid: 116,
    tao_usd: spot,
    subnet: acceptedMainnet > 0 ? {
      boards_counted: acceptedMainnet,
      all_time: allSum,
      exam: examSum,
      latest_burn_block: latestBlock,
      as_of: newestAsOf,
    } : null,
    boards,
  };
}
