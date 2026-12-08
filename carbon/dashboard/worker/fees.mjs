// Public submission buyback & burn aggregator (carbon/challenge_validator/fees_public.py, schema carbon.fees.public.v1).
//
// Primary source: each fee-enabled door's GET /carbon/v1/fees/<challenge_id> (derived from FEED_URLS).
// Seamless live fallback: while a Mainnet SN116 door (*.carbonphysics.ai) still answers 404 (NOT_SERVED) prior to a
// validator door restart, the Worker indexes finalized Finney SN116 AddStakeBurn extrinsics directly over WebSocket
// JSON-RPC from an archive-verified checkpoint, persisting rolling block progress in isolate memory + caches.default.
// As soon as a door serves 200 on /carbon/v1/fees/<id>, the door's own response supersedes the fallback automatically.

export const FEES_SCHEMA = "carbon.fees.public.v1";
export const DASHBOARD_FEES_SCHEMA = "carbon.dashboard.fees.v1";
export const COINGECKO_TAO_USD_URL = "https://api.coingecko.com/api/v3/simple/price?ids=bittensor&vs_currencies=usd";
export const KRAKEN_TAO_USD_URL = "https://api.kraken.com/0/public/Ticker?pair=TAOUSD";
export const COINBASE_TAO_USD_URL = "https://api.coinbase.com/v2/prices/TAO-USD/spot";
export const FINNEY_WS_URLS = ["wss://entrypoint-finney.opentensor.ai:443", "wss://lite.chain.opentensor.ai:443"];
export const FINNEY_ARCHIVE_WS_URL = "wss://archive.chain.opentensor.ai:443";

const MAX_FEES_BYTES = 4096;
const MAX_TICKER_BYTES = 16384;
const FIELDS = ["all_time", "as_of", "challenge_id", "challenge_version", "exam", "latest_burn_block", "netuid", "schema"];
const BUCKET_FIELDS = ["alpha_burned_rao", "paid_burns", "tao_burned_rao", "unique_miners"];
const MAX_COUNT = 10 ** 9;
const MAX_RAO = Number.MAX_SAFE_INTEGER;
const MAX_BLOCK = 10 ** 12;
const MAX_TAO_USD = 10 ** 6;
const MIN_FEE_RAO = 25_000_000;
const EXAM_OPEN_BLOCK = 9_669_563;
const SN116_RECEIVER = "5DDLUnX2yicKLC1T5PN7bkwgU51buJt93XQFV1giqhDsGUTk";
const REMARK_PREFIX_HEX = "636172626f6e2e6665652e76327c3131367c"; // "carbon.fee.v2|116|"
const SYSTEM_EVENTS_KEY = "0x26aa394eea5630e07c48ae0c9558cef780d41e5e16056765bc8461851072c9d7";
const CHAIN_CACHE_KEY = "https://cache.carbon.internal/sn116-chain-burns-v1";
const CHAIN_REFRESH_MS = 25_000;
const MAX_CATCHUP_BLOCKS_PER_TICK = 360;

const ID = /^[a-z0-9][a-z0-9-]{0,63}$/u;
const VERSION = /^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$/u;
const UTC = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/u;

// Archive-verified finalized Finney SN116 checkpoint (block 9,674,749 @ 2026-12-08T03:40:47Z; 12-hex SHA-256 miner fingerprints only).
const SN116_SEED = {
  last_block: 9674749,
  as_of: "2026-12-08T03:40:47Z",
  challenges: {
    "ai-chip-cooling": {
      challenge_version: "1.1",
      latest_burn_block: 9674661,
      all_time: {
        paid_burns: 82, tao_burned_rao: 2050000000, alpha_burned_rao: 116742379565,
        miner_fps: ["020dafddab15","04988ca41b83","101611aa4ec3","18f502f25524","19afc446e142","1d13d69373f3","1d5fafd60c2d","1d8f30487230","249f652668c2","29d717772f57","2fdd222fc9e0","30cbd0408a4c","31680faeb4e0","36167519cac8","3e27e55f7899","41c8fe930ba3","446ba90d8fa6","49e3d2e9bfab","4b4f565f491f","5238125aa232","5576f2ebdd14","570441008564","57508cd07b7b","57be4adc00b5","6004995d9d88","61db6fc6258e","694c0af72428","7ae58645615c","7c9935b3db1f","8669cd4869d5","89aff9b48d98","8cea219a4fb2","9065d9204fb2","a6c5b2685c50","aa617ca3198e","ac81f90577be","b02d1a592798","bbd724b94d58","c31874dff6f2","c4ead3425ef7","caace63c974a","d3b777db2269","d6ec1f457718","d7d12877014c","e6e22b2ecde1","e96c425f9d69","e9f05e3af8c3","eebe14b0590e","fa4904e5210d","fb76e6ac69af"],
      },
      exam: {
        paid_burns: 72, tao_burned_rao: 1800000000, alpha_burned_rao: 100343350137,
        miner_fps: ["020dafddab15","04988ca41b83","101611aa4ec3","19afc446e142","1d13d69373f3","1d5fafd60c2d","1d8f30487230","249f652668c2","29d717772f57","2fdd222fc9e0","30cbd0408a4c","31680faeb4e0","36167519cac8","3e27e55f7899","41c8fe930ba3","446ba90d8fa6","49e3d2e9bfab","5238125aa232","5576f2ebdd14","570441008564","57be4adc00b5","6004995d9d88","61db6fc6258e","694c0af72428","7ae58645615c","7c9935b3db1f","8669cd4869d5","89aff9b48d98","8cea219a4fb2","9065d9204fb2","a6c5b2685c50","aa617ca3198e","ac81f90577be","b02d1a592798","bbd724b94d58","c31874dff6f2","c4ead3425ef7","caace63c974a","d6ec1f457718","d7d12877014c","e6e22b2ecde1","e9f05e3af8c3","eebe14b0590e","fa4904e5210d","fb76e6ac69af"],
      },
    },
    "electric-motor-magnetics": {
      challenge_version: "1.10",
      latest_burn_block: 9674717,
      all_time: {
        paid_burns: 95, tao_burned_rao: 2375000000, alpha_burned_rao: 138042318402,
        miner_fps: ["10eca1c602f4","130fd73a1935","15ec88db9710","19eaf4ca03df","22e43b323cf8","28a83880d88a","2d3b83214ea2","30cb3e89eb2a","338aac9b6b89","35f8f86d41c4","397d0d15cf77","3b3c03987e3b","40a4be085874","41300dbb7905","4fc2c11f2e57","50d9485deed0","511dd2ccb61a","53fee394b3e7","55689ed2f379","5e56826f31d7","62a9cb0e8699","62c2ec381aa6","668f6724a6a5","68217c6c265b","6d4ab847002b","6e60bfc46d0d","7181ffe3d5b9","789364604324","7994899f8a8a","7999c7bfb441","7a3d6180e0c4","7f28186fc4c2","81ef416d2766","92167aefd586","93618c2c7314","93fd5f8c7540","993ccb4543a0","a31f7a63b231","a3c6113fb9f8","abe4ef0de153","ac1653c90880","ac9b0b68fa81","b636da1046fa","b974aa06cbe6","bc2eba59177c","bd4f29e51a3d","c04c87c5390f","c129b170ec25","c5670f720268","cfe6636551ee","da7cf8004454","daf6a7e200ee","dba4ffb73e7a","de14aeb1a3ce","e099f674a8c5","e1cb3f79ce08","e36c5f6369f6","f26df7097fb3"],
      },
      exam: {
        paid_burns: 73, tao_burned_rao: 1825000000, alpha_burned_rao: 101971758052,
        miner_fps: ["130fd73a1935","15ec88db9710","19eaf4ca03df","22e43b323cf8","28a83880d88a","2d3b83214ea2","30cb3e89eb2a","338aac9b6b89","35f8f86d41c4","397d0d15cf77","40a4be085874","41300dbb7905","4fc2c11f2e57","50d9485deed0","511dd2ccb61a","55689ed2f379","5e56826f31d7","62a9cb0e8699","62c2ec381aa6","668f6724a6a5","68217c6c265b","6d4ab847002b","6e60bfc46d0d","7181ffe3d5b9","789364604324","7994899f8a8a","7999c7bfb441","7a3d6180e0c4","7f28186fc4c2","81ef416d2766","92167aefd586","93618c2c7314","93fd5f8c7540","a31f7a63b231","a3c6113fb9f8","abe4ef0de153","ac1653c90880","ac9b0b68fa81","b636da1046fa","b974aa06cbe6","bc2eba59177c","bd4f29e51a3d","c04c87c5390f","cfe6636551ee","da7cf8004454","daf6a7e200ee","dba4ffb73e7a","de14aeb1a3ce","e1cb3f79ce08","e36c5f6369f6","f26df7097fb3"],
      },
    },
    "f08-ribbed-bracket": {
      challenge_version: "2.1",
      latest_burn_block: 9674524,
      all_time: {
        paid_burns: 72, tao_burned_rao: 1800000000, alpha_burned_rao: 104884746146,
        miner_fps: ["01e6107878df","05f149c5f2fd","0771f80344ee","090797fd4710","0c0b41b92779","0f2132013b49","10b12b00dedb","11356baf6aa6","200f5b0f52a1","245fb9b044d1","25d053b34e17","28f20662347e","338252facd20","3415ca20c8a0","399d06e75638","3c751042e9cb","3ec94e04823f","4273ba0276e6","494164db34cc","4bad027e3d18","4c0660e811b2","504252c65a62","551558bb2b1a","5c45dc41eb27","62f8d6f7ed1f","631092f4d8b4","6e23303f11a2","6e967fd0b241","78cce4dfd94b","7977e7838d3f","825d17058b99","8ad3cefd0ae8","987100d76a70","9e101f289792","a829d862d481","acb41b5b92ad","ace7a128cd55","b0c1db859cfe","b48bdebc8721","b65815d39327","c41c537ce6ad","c9ec6a942eaf","cdcecac15b23","d1ac53987d0a","dcf5657187eb","e08be70ccbac","e4b1d45a672a","f3a20f535e21","f3b36d92f55e","f6c779436f46","fa037754e711"],
      },
      exam: {
        paid_burns: 58, tao_burned_rao: 1450000000, alpha_burned_rao: 81917161883,
        miner_fps: ["01e6107878df","05f149c5f2fd","0771f80344ee","090797fd4710","0c0b41b92779","0f2132013b49","10b12b00dedb","11356baf6aa6","245fb9b044d1","25d053b34e17","28f20662347e","338252facd20","3415ca20c8a0","399d06e75638","3ec94e04823f","4273ba0276e6","494164db34cc","4bad027e3d18","4c0660e811b2","504252c65a62","62f8d6f7ed1f","631092f4d8b4","6e23303f11a2","6e967fd0b241","78cce4dfd94b","825d17058b99","8ad3cefd0ae8","9e101f289792","a829d862d481","ace7a128cd55","b0c1db859cfe","b65815d39327","c9ec6a942eaf","cdcecac15b23","d1ac53987d0a","dcf5657187eb","e08be70ccbac","e4b1d45a672a","f3a20f535e21","f3b36d92f55e","f6c779436f46","fa037754e711"],
      },
    },
  },
};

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
  return {url: `${url.origin}/carbon/v1/fees/${m[1]}`, challengeId: decodeURIComponent(m[1]), host: url.hostname};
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

// ---- Live WebSocket Finney SN116 finalized-block fallback indexer ----
let MEM_CHAIN_STATE = null;
let INFLIGHT_CHAIN_SYNC = null;

function cloneSeed() {
  return JSON.parse(JSON.stringify({...SN116_SEED, checked_ms: 0}));
}

async function minerFingerprint(cid, hotkey) {
  const bytes = new TextEncoder().encode(`sn116:${cid}:${hotkey}`);
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  let hex = "";
  for (let i = 0; i < 6; i++) hex += digest[i].toString(16).padStart(2, "0");
  return hex;
}

function u32LeHex(n) {
  const b = new Uint8Array(4);
  new DataView(b.buffer).setUint32(0, n, true);
  return [...b].map(x => x.toString(16).padStart(2, "0")).join("");
}

function readU64LeHex(hex16) {
  let val = 0n;
  for (let i = 7; i >= 0; i--) {
    val = (val << 8n) | BigInt(parseInt(hex16.slice(i * 2, i * 2 + 2), 16));
  }
  return Number(val);
}

function readU16LeHex(hex4) {
  return parseInt(hex4.slice(0, 2), 16) | (parseInt(hex4.slice(2, 4), 16) << 8);
}

function extractAsciiRemarks(extHex) {
  const clean = extHex.startsWith("0x") ? extHex.slice(2) : extHex;
  const out = [];
  let idx = clean.indexOf(REMARK_PREFIX_HEX);
  while (idx >= 0) {
    // Decode up to 180 ASCII bytes starting at idx
    const slice = clean.slice(idx, Math.min(clean.length, idx + 360));
    let ascii = "";
    for (let i = 0; i + 1 < slice.length; i += 2) {
      const code = parseInt(slice.slice(i, i + 2), 16);
      if (code < 0x20 || code > 0x7e) break;
      ascii += String.fromCharCode(code);
    }
    const m = /^carbon\.fee\.v2\|116\|([a-z0-9-]+)\|([1-9A-HJ-NP-Za-km-z]{46,48})\|([1-9A-HJ-NP-Za-km-z]{46,48})/.exec(ascii);
    if (m && m[2] === SN116_RECEIVER) out.push({cid: m[1], hotkey: m[3]});
    idx = clean.indexOf(REMARK_PREFIX_HEX, idx + REMARK_PREFIX_HEX.length);
  }
  return out;
}

function openWsRpc(wsUrl, timeoutMs = 5500) {
  return new Promise((resolve, reject) => {
    if (typeof WebSocket === "undefined") { reject(new Error("no_websocket")); return; }
    let ws;
    try { ws = new WebSocket(wsUrl); } catch (err) { reject(err); return; }
    let nextId = 1;
    const pending = new Map();
    const timer = setTimeout(() => {
      try { ws.close(); } catch { /* ignore */ }
      reject(new Error("ws_open_timeout"));
    }, timeoutMs);

    const failAll = reason => {
      for (const [, p] of pending) p.reject(reason);
      pending.clear();
    };

    ws.addEventListener("open", () => {
      clearTimeout(timer);
      resolve({
        call(method, params = [], callTimeoutMs = 4500) {
          return new Promise((res, rej) => {
            const id = nextId++;
            const t = setTimeout(() => {
              pending.delete(id);
              rej(new Error("rpc_timeout_" + method));
            }, callTimeoutMs);
            pending.set(id, {
              resolve: val => { clearTimeout(t); res(val); },
              reject: err => { clearTimeout(t); rej(err); },
            });
            ws.send(JSON.stringify({jsonrpc: "2.0", id, method, params}));
          });
        },
        close() {
          failAll(new Error("ws_closed"));
          try { ws.close(); } catch { /* ignore */ }
        },
      });
    });
    ws.addEventListener("message", ev => {
      try {
        const msg = JSON.parse(typeof ev.data === "string" ? ev.data : new TextDecoder().decode(ev.data));
        const entry = pending.get(msg.id);
        if (!entry) return;
        pending.delete(msg.id);
        if (msg.error) entry.reject(new Error(msg.error.message || "rpc_error"));
        else entry.resolve(msg.result);
      } catch { /* ignore non-RPC frames */ }
    });
    ws.addEventListener("error", () => { clearTimeout(timer); failAll(new Error("ws_error")); reject(new Error("ws_error")); });
    ws.addEventListener("close", () => { clearTimeout(timer); failAll(new Error("ws_closed")); });
  });
}

async function loadCachedChainState() {
  if (MEM_CHAIN_STATE && MEM_CHAIN_STATE.last_block >= SN116_SEED.last_block) return MEM_CHAIN_STATE;
  try {
    if (typeof caches !== "undefined" && caches.default) {
      const hit = await caches.default.match(CHAIN_CACHE_KEY);
      if (hit && hit.ok) {
        const parsed = await hit.json();
        if (isDict(parsed) && Number.isSafeInteger(parsed.last_block) && parsed.last_block >= SN116_SEED.last_block && isDict(parsed.challenges)) {
          MEM_CHAIN_STATE = parsed;
          return parsed;
        }
      }
    }
  } catch { /* ignore Cache API unavailability in Node */ }
  MEM_CHAIN_STATE = cloneSeed();
  return MEM_CHAIN_STATE;
}

async function saveCachedChainState(state) {
  MEM_CHAIN_STATE = state;
  try {
    if (typeof caches !== "undefined" && caches.default) {
      await caches.default.put(
        CHAIN_CACHE_KEY,
        new Response(JSON.stringify(state), {
          headers: {"Content-Type": "application/json", "Cache-Control": "public, max-age=604800"},
        }),
      );
    }
  } catch { /* ignore Cache API unavailability in Node */ }
}

async function syncSn116ChainState(wsUrls = FINNEY_WS_URLS) {
  const state = await loadCachedChainState();
  const nowMs = Date.now();
  if (nowMs - (state.checked_ms || 0) < CHAIN_REFRESH_MS) return state;

  let client = null;
  for (const u of wsUrls) {
    try { client = await openWsRpc(u, 4500); break; } catch { client = null; }
  }
  if (!client) return state;

  let archClient = null;
  try {
    const headHash = await client.call("chain_getFinalizedHead", []);
    const hdr = await client.call("chain_getHeader", [headHash]);
    const head = hdr && typeof hdr.number === "string" ? parseInt(hdr.number, 16) : NaN;
    if (!Number.isSafeInteger(head) || head <= state.last_block) {
      state.checked_ms = nowMs;
      state.as_of = new Date(nowMs).toISOString().slice(0, 19) + "Z";
      await saveCachedChainState(state);
      return state;
    }

    const endBlock = Math.min(head, state.last_block + MAX_CATCHUP_BLOCKS_PER_TICK);
    const blocks = [];
    for (let b = state.last_block + 1; b <= endBlock; b++) blocks.push(b);

    for (let i = 0; i < blocks.length; i += 25) {
      const chunk = blocks.slice(i, i + 25);
      const hashes = await Promise.all(chunk.map(b => client.call("chain_getBlockHash", [b])));
      const bodies = await Promise.all(hashes.map(bh => client.call("chain_getBlock", [bh])));
      for (let j = 0; j < chunk.length; j++) {
        const bnum = chunk[j];
        const bh = hashes[j];
        const exts = bodies[j] && bodies[j].block && Array.isArray(bodies[j].block.extrinsics) ? bodies[j].block.extrinsics : [];
        for (let eidx = 0; eidx < exts.length; eidx++) {
          const low = String(exts[eidx] || "").toLowerCase();
          if (!low.includes(REMARK_PREFIX_HEX)) continue;
          const remarks = extractAsciiRemarks(low);
          if (remarks.length !== 1) continue;
          const {cid, hotkey} = remarks[0];
          const cState = state.challenges[cid];
          if (!cState) continue;

          let evRaw = null;
          try {
            evRaw = await client.call("state_getStorage", [SYSTEM_EVENTS_KEY, bh]);
          } catch {
            evRaw = null;
          }
          if (!evRaw) {
            if (!archClient) archClient = await openWsRpc(FINNEY_ARCHIVE_WS_URL, 5000);
            evRaw = await archClient.call("state_getStorage", [SYSTEM_EVENTS_KEY, bh]);
          }
          if (typeof evRaw !== "string") continue;
          const evHex = (evRaw.startsWith("0x") ? evRaw.slice(2) : evRaw).toLowerCase();
          const idxLe = u32LeHex(eidx);
          if (!evHex.includes("00" + idxLe + "0000") || evHex.includes("00" + idxLe + "0001")) continue;
          const pos = evHex.indexOf("00" + idxLe + "0702");
          if (pos < 0 || pos + 14 + 128 + 36 > evHex.length) continue;
          const pe = pos + 14 + 128;
          const amt = readU64LeHex(evHex.slice(pe, pe + 16));
          const alp = readU64LeHex(evHex.slice(pe + 16, pe + 32));
          const net = readU16LeHex(evHex.slice(pe + 32, pe + 36));
          if (net !== 116 || amt < MIN_FEE_RAO) continue;

          const fp = await minerFingerprint(cid, hotkey);
          cState.all_time.paid_burns += 1;
          cState.all_time.tao_burned_rao += amt;
          cState.all_time.alpha_burned_rao += alp;
          if (!cState.all_time.miner_fps.includes(fp)) cState.all_time.miner_fps.push(fp);
          if (bnum >= EXAM_OPEN_BLOCK) {
            cState.exam.paid_burns += 1;
            cState.exam.tao_burned_rao += amt;
            cState.exam.alpha_burned_rao += alp;
            if (!cState.exam.miner_fps.includes(fp)) cState.exam.miner_fps.push(fp);
          }
          if (!cState.latest_burn_block || bnum > cState.latest_burn_block) cState.latest_burn_block = bnum;
        }
      }
      state.last_block = chunk[chunk.length - 1];
    }

    state.checked_ms = Date.now();
    state.as_of = new Date(state.checked_ms).toISOString().slice(0, 19) + "Z";
    await saveCachedChainState(state);
  } catch {
    // Keep last verified checkpoint on transient RPC timeout
  } finally {
    client.close();
    if (archClient) archClient.close();
  }
  return state;
}

export async function sn116ChainState(wsUrls = FINNEY_WS_URLS) {
  if (!INFLIGHT_CHAIN_SYNC) {
    INFLIGHT_CHAIN_SYNC = syncSn116ChainState(wsUrls).finally(() => { INFLIGHT_CHAIN_SYNC = null; });
  }
  return INFLIGHT_CHAIN_SYNC;
}

function isLiveSn116Door(target, env = {}) {
  if (!target) return false;
  if (env && env.FINNEY_WS_URL) return target.challengeId in SN116_SEED.challenges;
  return target.host.endsWith("-door-116.carbonphysics.ai") && (target.challengeId in SN116_SEED.challenges);
}

function panelFromChainState(state, challengeId) {
  const c = state && state.challenges && state.challenges[challengeId];
  if (!c) return null;
  return {
    state: "ACCEPTED",
    code: null,
    fees: {
      netuid: 116,
      challenge_id: challengeId,
      challenge_version: c.challenge_version,
      all_time: {
        paid_burns: c.all_time.paid_burns,
        unique_miners: c.all_time.miner_fps.length,
        tao_burned_rao: c.all_time.tao_burned_rao,
        alpha_burned_rao: c.all_time.alpha_burned_rao,
      },
      exam: {
        paid_burns: c.exam.paid_burns,
        unique_miners: c.exam.miner_fps.length,
        tao_burned_rao: c.exam.tao_burned_rao,
        alpha_burned_rao: c.exam.alpha_burned_rao,
      },
      latest_burn_block: c.latest_burn_block,
      as_of: state.as_of,
    },
  };
}

export async function doorFeesWithFallback(feedUrl, fetcher, headers, ttl, env = {}) {
  const panel = await doorFees(feedUrl, fetcher, headers, ttl);
  if (panel.state !== "NOT_SERVED") return panel;
  const target = feesUrl(feedUrl);
  if (!isLiveSn116Door(target, env)) return panel;
  const wsList = env.FINNEY_WS_URL ? [env.FINNEY_WS_URL, ...FINNEY_WS_URLS] : FINNEY_WS_URLS;
  const state = await sn116ChainState(wsList);
  return panelFromChainState(state, target.challengeId) || panel;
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
  // 1. CoinGecko: {bittensor: {usd: 153.02}}
  if (isDict(doc.bittensor) && "usd" in doc.bittensor) {
    const p = validPrice(doc.bittensor.usd);
    if (p !== null) return p;
  }
  // 2. Kraken: {error: [], result: {TAOUSD: {c: ["151.50", ...]}}}
  if (Array.isArray(doc.error) && doc.error.length === 0 && isDict(doc.result)) {
    for (const pair of Object.values(doc.result)) {
      if (isDict(pair) && Array.isArray(pair.c) && pair.c.length > 0) {
        const p = validPrice(pair.c[0]);
        if (p !== null) return p;
      }
    }
  }
  // 3. Coinbase: {data: {base: "TAO", currency: "USD", amount: "151.50"}}
  if (isDict(doc.data) && (!doc.data.currency || doc.data.currency === "USD")) {
    const p = validPrice(doc.data.amount);
    if (p !== null) return p;
  }
  // 4. Minimal custom HTTPS feed: {tao_usd: 151.5}
  if ("tao_usd" in doc) return validPrice(doc.tao_usd);
  return null;
}

let MEM_TAO_USD = {price: null, at_ms: 0};

// Fetch live spot TAO/USD (60s edge-cached + isolate-cached); returns number or null, never throws.
export async function taoUsdSpot(fetcher, headers, ttl = 60, customUrl = null) {
  const cacheTtl = Math.max(30, Math.min(600, Number(ttl) || 60));
  if (!customUrl && MEM_TAO_USD.price !== null && Date.now() - MEM_TAO_USD.at_ms < cacheTtl * 1000) {
    return MEM_TAO_USD.price;
  }
  const candidates = [];
  if (typeof customUrl === "string" && customUrl.trim()) {
    try {
      const u = new URL(customUrl.trim());
      if (u.protocol === "https:") candidates.push(u.toString());
    } catch { /* ignore invalid custom URL */ }
  } else {
    candidates.push(COINGECKO_TAO_USD_URL, KRAKEN_TAO_USD_URL, COINBASE_TAO_USD_URL);
  }
  for (const url of candidates) {
    try {
      const response = await fetcher(url, {headers, cf: {cacheTtl, cacheEverything: true}, signal: AbortSignal.timeout(3500)});
      if (!response.ok) continue;
      const price = parseTaoUsdTicker(await response.text());
      if (price !== null) {
        if (!customUrl) MEM_TAO_USD = {price, at_ms: Date.now()};
        return price;
      }
    } catch {
      // Try next ticker source
    }
  }
  return !customUrl ? MEM_TAO_USD.price : null;
}

// Build the aggregated /data/fees.json payload across a liveSite's configured doors (netuid 116 aggregate + per-slug panels).
export async function liveFees(site, fetcher, headers, ttl, env = {}) {
  const entries = [...site.feeds.entries()];
  const [spot, ...rawPanels] = await Promise.all([
    taoUsdSpot(fetcher, headers, Math.max(60, ttl), env.TAO_USD_URL || null),
    ...entries.map(([, feedUrl]) => doorFees(feedUrl, fetcher, headers, ttl)),
  ]);

  let chainState = null;
  const needsFallback = entries.some(([, feedUrl], idx) => rawPanels[idx].state === "NOT_SERVED" && isLiveSn116Door(feesUrl(feedUrl), env));
  if (needsFallback) {
    const wsList = env.FINNEY_WS_URL ? [env.FINNEY_WS_URL, ...FINNEY_WS_URLS] : FINNEY_WS_URLS;
    chainState = await sn116ChainState(wsList);
  }

  const boards = {};
  const seenDoors = new Set();
  const allSum = {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0};
  const examSum = {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0};
  let latestBlock = null;
  let newestAsOf = null;
  let acceptedMainnet = 0;

  for (let i = 0; i < entries.length; i++) {
    const [slug, feedUrl] = entries[i];
    let panel = rawPanels[i];
    if (panel.state === "NOT_SERVED" && chainState) {
      const target = feesUrl(feedUrl);
      if (isLiveSn116Door(target, env)) {
        panel = panelFromChainState(chainState, target.challengeId) || panel;
      }
    }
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
