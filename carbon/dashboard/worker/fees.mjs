// Public submission buyback & burn aggregator (carbon/challenge_validator/fees_public.py, schema carbon.fees.public.v1).
//
// Source today: the chain. No door serves a fees route; every door answers 404 on /carbon/v1/fees/<challenge_id>, and the
// Worker indexes finalized Finney SN116 AddStakeBurn extrinsics directly over WebSocket JSON-RPC from an archive-verified
// checkpoint, persisting rolling block progress in isolate memory + caches.default. That chain view is the fee view.
// The Worker still asks each Mainnet SN116 door (*.carbonphysics.ai) first, and uses the chain whenever the door answers
// 404 (NOT_SERVED) or cannot answer at all (5xx, timeout, connection error: see fallbackEligible), so a door that is down
// or restarting never drops a board from the counts. The door request is optional and unused while no door serves the
// route; if one ever answers 200, its own response would be used for that door.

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
export const MIN_FEE_RAO = 12_500_000;
export const MIN_GAMMA_FEE_UNITS = 2_250_000_000; // 2.25 gamma ($2.25 USD, 1e9 units per gamma)
const EXAM_OPEN_BLOCK = 9_669_563;
export const SN116_RECEIVER = "5DDLUnX2yicKLC1T5PN7bkwgU51buJt93XQFV1giqhDsGUTk";
export const SN116_RECEIVER_PUBHEX = "32d17acda5f8986ace23ca8bdd4ba281dfde067451e2b5beebb6efc39fbf4761";
const SN116_NETUID_LE_HEX = "7400"; // u16 LE for netuid 116
const GAMMA_MINT_116_RE = /07a6[0-9a-f]{64}7400/u;
const GAMMA_MINT_STAKE_116_RE = /07a7[0-9a-f]{128}7400/u;
const GAMMA_SPEND_116_HEX = "07a8" + SN116_RECEIVER_PUBHEX + SN116_NETUID_LE_HEX;
const REMARK_PREFIX_HEX = "636172626f6e2e6665652e76327c3131367c"; // "carbon.fee.v2|116|"
const SYSTEM_EVENTS_KEY = "0x26aa394eea5630e07c48ae0c9558cef780d41e5e16056765bc8461851072c9d7";
const CHAIN_CACHE_KEY = "https://cache.carbon.internal/sn116-chain-burns-v3";
const CHAIN_REFRESH_MS = 20_000;
const DO_READ_CACHE_MS = 15_000;
const DO_ALARM_IDLE_MS = 60_000;
const DO_ALARM_CATCHUP_MS = 2_000;
const DO_INSTANCE_NAME = "sn116-mainnet-v1";
const DO_STATE_KEY = "sn116_chain_state_v2";
const DO_MINER_WATERMARKS_KEY = "sn116_miner_bonus_watermarks_v1";
const MAX_CATCHUP_BLOCKS_PER_TICK = 600;
const RETIRED_CHALLENGE_SLUGS = {
  "ai-chip-cooling": "ai-chip-cooling-1.1--no-class",
};

const ID = /^[a-z0-9][a-z0-9-]{0,63}$/u;
const VERSION = /^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$/u;
const UTC = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/u;

// Exact reconciled SN116 checkpoint exported from M2 SQLite burn ledger at block 9,685,413.
const SN116_SEED = {
  last_block: 9685413,
  as_of: "2026-12-09T15:13:20Z",
  challenges: {
    "ai-chip-cooling": {
      challenge_version: "1.1",
      latest_burn_block: 9683132,
      all_time: {
        paid_burns: 123, tao_burned_rao: 3075000000, alpha_burned_rao: 165815421907,
        miner_fps: ["020dafddab15","04988ca41b83","101611aa4ec3","18f502f25524","19afc446e142","1d13d69373f3","1d5fafd60c2d","1d8f30487230","249f652668c2","29d717772f57","2fdd222fc9e0","30cbd0408a4c","31680faeb4e0","36167519cac8","3bf5b1c59412","3e27e55f7899","41c8fe930ba3","446ba90d8fa6","49e3d2e9bfab","4b4f565f491f","4eb18e949f20","5238125aa232","5576f2ebdd14","570441008564","57508cd07b7b","57be4adc00b5","6004995d9d88","61db6fc6258e","61dcae6852bb","694c0af72428","6bdc8565148d","76b4c4995401","7ae58645615c","7c9935b3db1f","8669cd4869d5","89aff9b48d98","8bceb4f6a741","8c85db473a80","8cea219a4fb2","9065d9204fb2","938c83dab27b","a6c5b2685c50","aa617ca3198e","ac81f90577be","b02d1a592798","bbd724b94d58","c31874dff6f2","c4ead3425ef7","caace63c974a","d3b777db2269","d6ec1f457718","d7d12877014c","e6e22b2ecde1","e96c425f9d69","e9f05e3af8c3","eebe14b0590e","fa4904e5210d","fb76e6ac69af"],
      },
      exam: {
        paid_burns: 113, tao_burned_rao: 2825000000, alpha_burned_rao: 149416392479,
        miner_fps: ["020dafddab15","04988ca41b83","101611aa4ec3","19afc446e142","1d13d69373f3","1d5fafd60c2d","1d8f30487230","249f652668c2","29d717772f57","2fdd222fc9e0","30cbd0408a4c","31680faeb4e0","36167519cac8","3bf5b1c59412","3e27e55f7899","41c8fe930ba3","446ba90d8fa6","49e3d2e9bfab","4eb18e949f20","5238125aa232","5576f2ebdd14","570441008564","57be4adc00b5","6004995d9d88","61db6fc6258e","61dcae6852bb","694c0af72428","6bdc8565148d","76b4c4995401","7ae58645615c","7c9935b3db1f","8669cd4869d5","89aff9b48d98","8bceb4f6a741","8c85db473a80","8cea219a4fb2","9065d9204fb2","938c83dab27b","a6c5b2685c50","aa617ca3198e","ac81f90577be","b02d1a592798","bbd724b94d58","c31874dff6f2","c4ead3425ef7","caace63c974a","d6ec1f457718","d7d12877014c","e6e22b2ecde1","e9f05e3af8c3","eebe14b0590e","fa4904e5210d","fb76e6ac69af"],
      },
    },
    "ai-coldplate-nextstate-twin": {
      challenge_version: "1.1",
      latest_burn_block: 9685396,
      all_time: {
        paid_burns: 12, tao_burned_rao: 300000000, alpha_burned_rao: 16771207198,
        miner_fps: ["07bdd276e49e","3b4934588698","4b98b7d73e55","4f710ed8701b","53e168d5241b","70a32f6d59dd","81109d0c78b6","a3f854d07f1b","cc87ec8e2fb5","d314b3bc000b","e7287b16d32b","fcb6015bc0ff"],
      },
      exam: {
        paid_burns: 12, tao_burned_rao: 300000000, alpha_burned_rao: 16771207198,
        miner_fps: ["07bdd276e49e","3b4934588698","4b98b7d73e55","4f710ed8701b","53e168d5241b","70a32f6d59dd","81109d0c78b6","a3f854d07f1b","cc87ec8e2fb5","d314b3bc000b","e7287b16d32b","fcb6015bc0ff"],
      },
    },
    "coupled-actuator-nextstate-twin": {
      challenge_version: "1.1",
      latest_burn_block: 9685404,
      all_time: {
        paid_burns: 9, tao_burned_rao: 225000000, alpha_burned_rao: 12832411189,
        miner_fps: ["16cf262863b2","1ac7c0a98cc3","492486da2988","7ee5a584b667","8d880ea81e98","98803128281a","dbe2bf8107d8","de1005ea8b1f","f7ab2e147fbd"],
      },
      exam: {
        paid_burns: 9, tao_burned_rao: 225000000, alpha_burned_rao: 12832411189,
        miner_fps: ["16cf262863b2","1ac7c0a98cc3","492486da2988","7ee5a584b667","8d880ea81e98","98803128281a","dbe2bf8107d8","de1005ea8b1f","f7ab2e147fbd"],
      },
    },
    "f08-ribbed-bracket": {
      challenge_version: "2.2",
      latest_burn_block: 9685377,
      all_time: {
        paid_burns: 104, tao_burned_rao: 2600000000, alpha_burned_rao: 146110432200,
        miner_fps: ["01e6107878df","05f149c5f2fd","0771f80344ee","090797fd4710","0a893fac5612","0c0b41b92779","0f2132013b49","10b12b00dedb","11356baf6aa6","12f347457210","200f5b0f52a1","245fb9b044d1","25d053b34e17","28f20662347e","298833dd782e","338252facd20","3415ca20c8a0","399d06e75638","3bae68edf462","3c751042e9cb","3ec94e04823f","3f53a3cca139","4273ba0276e6","494164db34cc","4a66448a938b","4bad027e3d18","4c0660e811b2","4f393a6b1308","504252c65a62","52e8de291d3b","551558bb2b1a","5c45dc41eb27","5d7562847750","614da9e33666","62f8d6f7ed1f","631092f4d8b4","6e23303f11a2","6e967fd0b241","78cce4dfd94b","7977e7838d3f","825d17058b99","8ad3cefd0ae8","987100d76a70","9e101f289792","a829d862d481","acb41b5b92ad","ace7a128cd55","b0c1db859cfe","b48bdebc8721","b65815d39327","c41c537ce6ad","c9ec6a942eaf","cdcecac15b23","d1ac53987d0a","d38a7881b1cd","d7bbf5fd0ca9","dcf5657187eb","e08be70ccbac","e4b1d45a672a","e8d4cb2f551d","f16be7270ca3","f3a20f535e21","f3b36d92f55e","f6c779436f46","fa037754e711","fe5f32638b6d"],
      },
      exam: {
        paid_burns: 90, tao_burned_rao: 2250000000, alpha_burned_rao: 123142847937,
        miner_fps: ["01e6107878df","05f149c5f2fd","0771f80344ee","090797fd4710","0a893fac5612","0c0b41b92779","0f2132013b49","10b12b00dedb","11356baf6aa6","12f347457210","245fb9b044d1","25d053b34e17","28f20662347e","298833dd782e","338252facd20","3415ca20c8a0","399d06e75638","3bae68edf462","3ec94e04823f","3f53a3cca139","4273ba0276e6","494164db34cc","4a66448a938b","4bad027e3d18","4c0660e811b2","4f393a6b1308","504252c65a62","52e8de291d3b","5d7562847750","614da9e33666","62f8d6f7ed1f","631092f4d8b4","6e23303f11a2","6e967fd0b241","78cce4dfd94b","825d17058b99","8ad3cefd0ae8","9e101f289792","a829d862d481","ace7a128cd55","b0c1db859cfe","b65815d39327","c9ec6a942eaf","cdcecac15b23","d1ac53987d0a","d38a7881b1cd","d7bbf5fd0ca9","dcf5657187eb","e08be70ccbac","e4b1d45a672a","e8d4cb2f551d","f16be7270ca3","f3a20f535e21","f3b36d92f55e","f6c779436f46","fa037754e711","fe5f32638b6d"],
      },
    },
    "electric-motor-magnetics": {
      challenge_version: "1.12",
      latest_burn_block: 9685401,
      all_time: {
        paid_burns: 164, tao_burned_rao: 4100000000, alpha_burned_rao: 221211934920,
        miner_fps: ["023b531cbd27","06811fc6931f","10eca1c602f4","130fd73a1935","156af0172205","15ec88db9710","19eaf4ca03df","21043501164a","22e43b323cf8","28854d701389","28a83880d88a","2d3b83214ea2","30cb3e89eb2a","338aac9b6b89","35f8f86d41c4","393fcb5491fd","397d0d15cf77","3b3c03987e3b","40a4be085874","41300dbb7905","47f0ddea668c","48741860bee3","4d91f4a9c28d","4fc2c11f2e57","50d9485deed0","511dd2ccb61a","53fee394b3e7","54623b7870a8","55689ed2f379","591077cc90f4","5e56826f31d7","62a9cb0e8699","62c2ec381aa6","668f6724a6a5","68217c6c265b","6d4ab847002b","6e60bfc46d0d","7181ffe3d5b9","789364604324","7994899f8a8a","7999c7bfb441","7a3bba5290fb","7a3d6180e0c4","7a6fcb19b191","7c4a6fb1bd69","7f28186fc4c2","81ef416d2766","92167aefd586","93618c2c7314","93fd5f8c7540","955961cec35f","993ccb4543a0","9b8ea9a36133","a31f7a63b231","a3c6113fb9f8","abe4ef0de153","ac1653c90880","ac9b0b68fa81","b636da1046fa","b974aa06cbe6","bc2eba59177c","bd4f29e51a3d","c04c87c5390f","c129b170ec25","c5670f720268","cd13b89eb884","cfe6636551ee","da7cf8004454","daf6a7e200ee","dba4ffb73e7a","de14aeb1a3ce","deaab3c5f768","e035f2588164","e099f674a8c5","e1cb3f79ce08","e1df40a22ad6","e25874c0b473","e36c5f6369f6","f26df7097fb3","fc7b49f102c3","fe5d891a9465"],
      },
      exam: {
        paid_burns: 142, tao_burned_rao: 3550000000, alpha_burned_rao: 185141374570,
        miner_fps: ["023b531cbd27","06811fc6931f","130fd73a1935","156af0172205","15ec88db9710","19eaf4ca03df","21043501164a","22e43b323cf8","28854d701389","28a83880d88a","2d3b83214ea2","30cb3e89eb2a","338aac9b6b89","35f8f86d41c4","393fcb5491fd","397d0d15cf77","40a4be085874","41300dbb7905","47f0ddea668c","48741860bee3","4d91f4a9c28d","4fc2c11f2e57","50d9485deed0","511dd2ccb61a","54623b7870a8","55689ed2f379","591077cc90f4","5e56826f31d7","62a9cb0e8699","62c2ec381aa6","668f6724a6a5","68217c6c265b","6d4ab847002b","6e60bfc46d0d","7181ffe3d5b9","789364604324","7994899f8a8a","7999c7bfb441","7a3bba5290fb","7a3d6180e0c4","7a6fcb19b191","7c4a6fb1bd69","7f28186fc4c2","81ef416d2766","92167aefd586","93618c2c7314","93fd5f8c7540","955961cec35f","9b8ea9a36133","a31f7a63b231","a3c6113fb9f8","abe4ef0de153","ac1653c90880","ac9b0b68fa81","b636da1046fa","b974aa06cbe6","bc2eba59177c","bd4f29e51a3d","c04c87c5390f","c129b170ec25","cd13b89eb884","cfe6636551ee","da7cf8004454","daf6a7e200ee","dba4ffb73e7a","de14aeb1a3ce","deaab3c5f768","e035f2588164","e099f674a8c5","e1cb3f79ce08","e1df40a22ad6","e25874c0b473","e36c5f6369f6","f26df7097fb3","fc7b49f102c3","fe5d891a9465"],
      },
    },
    "cowos-pinfin-jet-coldplate": {
      challenge_version: "1.0",
      latest_burn_block: null,
      all_time: {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0, miner_fps: []},
      exam: {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0, miner_fps: []},
    },
    "package-warpage-tim-mechanics": {
      challenge_version: "1.0",
      latest_burn_block: null,
      all_time: {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0, miner_fps: []},
      exam: {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0, miner_fps: []},
    },
    "strainwave-flexspline-mechanics": {
      challenge_version: "1.0",
      latest_burn_block: null,
      all_time: {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0, miner_fps: []},
      exam: {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0, miner_fps: []},
    },
    "cycloidal-gear-tooth-elastohydrodynamic-contact": {
      challenge_version: "1.0",
      latest_burn_block: null,
      all_time: {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0, miner_fps: []},
      exam: {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0, miner_fps: []},
    },
    "high-speed-centrifugal-refrigerant-impeller": {
      challenge_version: "1.0",
      latest_burn_block: null,
      all_time: {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0, miner_fps: []},
      exam: {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0, miner_fps: []},
    },
    "bolted-flange-contact-fretting-mechanics": {
      challenge_version: "1.0",
      latest_burn_block: null,
      all_time: {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0, miner_fps: []},
      exam: {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0, miner_fps: []},
    },
  },
};
const CORE_V2_CHALLENGE_IDS = [
  "ai-chip-cooling",
  "ai-coldplate-nextstate-twin",
  "coupled-actuator-nextstate-twin",
  "f08-ribbed-bracket",
  "electric-motor-magnetics",
];
const SEED_CHALLENGE_IDS = Object.keys(SN116_SEED.challenges);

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
    const response = await fetcher(target.url, {headers, cf: {cacheTtl: ttl, cacheEverything: true}, signal: AbortSignal.timeout(3500)});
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

function emptyGammaState() {
  return {
    mint_count: 0,
    tao_burned_rao: 0,
    alpha_burned_rao: 0,
    gamma_minted_units: 0,
    unattributed_spends: 0,
    gamma_spent_units: 0,
    latest_block: null,
    hotkeys: {},
  };
}

const B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz";
export function ss58ToPubHex(ss58) {
  if (typeof ss58 !== "string" || !/^[1-9A-HJ-NP-Za-km-z]{46,50}$/u.test(ss58)) return null;
  const bytes = [0];
  for (let i = 0; i < ss58.length; i++) {
    const val = B58_ALPHABET.indexOf(ss58[i]);
    if (val < 0) return null;
    let carry = val;
    for (let j = 0; j < bytes.length; j++) {
      carry += bytes[j] * 58;
      bytes[j] = carry & 0xff;
      carry >>= 8;
    }
    while (carry > 0) {
      bytes.push(carry & 0xff);
      carry >>= 8;
    }
  }
  for (let i = 0; i < ss58.length && ss58[i] === "1"; i++) bytes.push(0);
  bytes.reverse();
  if (bytes.length === 35) return bytes.slice(1, 33).map(b => b.toString(16).padStart(2, "0")).join("");
  if (bytes.length === 36) return bytes.slice(2, 34).map(b => b.toString(16).padStart(2, "0")).join("");
  return null;
}

function cloneSeed() {
  return JSON.parse(JSON.stringify({...SN116_SEED, gamma: emptyGammaState(), checked_ms: 0}));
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

let MEM_DO_READ = {state: null, at_ms: 0};

export function upgradeStoredChainState(parsed) {
  if (!isDict(parsed) || !Number.isSafeInteger(parsed.last_block) || parsed.last_block < SN116_SEED.last_block) {
    return parsed;
  }
  if (!isDict(parsed.challenges) || !CORE_V2_CHALLENGE_IDS.every(cid => isDict(parsed.challenges[cid]))) {
    return parsed;
  }
  let changed = false;
  const next = {...parsed, challenges: {...parsed.challenges}};
  for (const cid of SEED_CHALLENGE_IDS) {
    if (!isDict(next.challenges[cid])) {
      next.challenges[cid] = JSON.parse(JSON.stringify(SN116_SEED.challenges[cid]));
      changed = true;
    }
  }
  if (!isDict(next.gamma)) {
    next.gamma = emptyGammaState();
    changed = true;
  } else if (!isDict(next.gamma.hotkeys)) {
    next.gamma = {...emptyGammaState(), ...next.gamma, hotkeys: {}};
    changed = true;
  }
  return changed ? next : parsed;
}

export function isValidChainState(parsed) {
  return isDict(parsed)
    && Number.isSafeInteger(parsed.last_block)
    && parsed.last_block >= SN116_SEED.last_block
    && isDict(parsed.challenges)
    && SEED_CHALLENGE_IDS.every(cid => isDict(parsed.challenges[cid]));
}

async function loadCachedChainState() {
  if (isValidChainState(MEM_CHAIN_STATE)) return MEM_CHAIN_STATE;
  try {
    if (typeof caches !== "undefined" && caches.default) {
      const hit = await caches.default.match(CHAIN_CACHE_KEY);
      if (hit && hit.ok) {
        const parsed = upgradeStoredChainState(await hit.json());
        if (isValidChainState(parsed)) {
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
  if (!isValidChainState(state)) return;
  if (isValidChainState(MEM_CHAIN_STATE) && state.last_block < MEM_CHAIN_STATE.last_block) return;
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

// Decode successful SN116 fee-related events for extrinsic `eidx` from raw SCALE `System.Events` hex:
// - Event 0x07a0 (`SubtensorModule::GammaMinted { netuid, coldkey, hotkey, daily_spend_cap, tao, alpha, value, gamma }`)
// - Event 0x07a5 (`SubtensorModule::GammaSpent { netuid, hotkey, service, amount }`)
// - Event 0x0702 (`SubtensorModule::StakeAdded` inside `add_stake_burn` accompanied by `carbon.fee.v2|116|` remark)
export function decodeSn116ExtrinsicEvents(evHexRaw, eidx, remarks = []) {
  const evHex = (evHexRaw.startsWith("0x") ? evHexRaw.slice(2) : evHexRaw).toLowerCase();
  const idxLe = u32LeHex(eidx);
  if (!evHex.includes("00" + idxLe + "0000") || evHex.includes("00" + idxLe + "0001")) {
    return {gammaMints: [], gammaSpends: [], stakeBurns: []};
  }
  const gammaMints = [];
  const mintTag = "00" + idxLe + "07a0";
  let mPos = evHex.indexOf(mintTag);
  while (mPos >= 0) {
    const p = mPos + 14;
    if (p + 134 <= evHex.length) {
      const net = readU16LeHex(evHex.slice(p, p + 4));
      const hotkeyHex = evHex.slice(p + 68, p + 132);
      const capFlag = evHex.slice(p + 132, p + 134);
      const q = capFlag === "00" ? p + 134 : capFlag === "01" ? p + 150 : -1;
      if (net === 116 && q > 0 && q + 64 <= evHex.length) {
        const tao = readU64LeHex(evHex.slice(q, q + 16));
        const alpha = readU64LeHex(evHex.slice(q + 16, q + 32));
        const valTao = readU64LeHex(evHex.slice(q + 32, q + 48));
        const gamma = readU64LeHex(evHex.slice(q + 48, q + 64));
        const taoBurned = tao > 0 ? tao : valTao;
        if (gamma > 0 && (taoBurned > 0 || alpha > 0)) {
          gammaMints.push({hotkeyHex, taoBurned, alpha, gamma});
        }
      }
    }
    mPos = evHex.indexOf(mintTag, mPos + mintTag.length);
  }

  const gammaSpends = [];
  const spendTag = "00" + idxLe + "07a5";
  let sPos = evHex.indexOf(spendTag);
  while (sPos >= 0) {
    const p = sPos + 14;
    if (p + 148 <= evHex.length) {
      const net = readU16LeHex(evHex.slice(p, p + 4));
      const hotkeyHex = evHex.slice(p + 4, p + 68);
      const serviceHex = evHex.slice(p + 68, p + 132);
      const amount = readU64LeHex(evHex.slice(p + 132, p + 148));
      if (net === 116 && serviceHex === SN116_RECEIVER_PUBHEX && amount > 0) {
        gammaSpends.push({hotkeyHex, amount});
      }
    }
    sPos = evHex.indexOf(spendTag, sPos + spendTag.length);
  }

  const stakeBurns = [];
  if (remarks.length === 1 && ID.test(remarks[0].cid) && gammaMints.length === 0) {
    const pos = evHex.indexOf("00" + idxLe + "0702");
    if (pos >= 0 && pos + 14 + 128 + 36 <= evHex.length) {
      const pe = pos + 14 + 128;
      const amt = readU64LeHex(evHex.slice(pe, pe + 16));
      const alp = readU64LeHex(evHex.slice(pe + 16, pe + 32));
      const net = readU16LeHex(evHex.slice(pe + 32, pe + 36));
      if (net === 116 && amt >= MIN_FEE_RAO) {
        stakeBurns.push({cid: remarks[0].cid, hotkey: remarks[0].hotkey, amt, alp});
      }
    }
  }
  return {gammaMints, gammaSpends, stakeBurns};
}

// Advance `state` monotonically against finalized Finney blocks up to MAX_CATCHUP_BLOCKS_PER_TICK.
// Calls `onCheckpoint(state)` periodically and on completion so progress is persisted durably.
export async function advanceSn116ChainState(state, wsUrls = FINNEY_WS_URLS, onCheckpoint = null) {
  const nowMs = Date.now();
  let client = null;
  for (const u of wsUrls) {
    try { client = await openWsRpc(u, 4500); break; } catch { client = null; }
  }
  if (!client) return {state, head: null};

  let archClient = null;
  let head = null;
  try {
    const headHash = await client.call("chain_getFinalizedHead", []);
    const hdr = await client.call("chain_getHeader", [headHash]);
    const parsedHead = hdr && typeof hdr.number === "string" ? parseInt(hdr.number, 16) : NaN;
    if (!Number.isSafeInteger(parsedHead)) return {state, head: null};
    head = parsedHead;
    if (head <= state.last_block) {
      state.checked_ms = nowMs;
      state.as_of = new Date(nowMs).toISOString().slice(0, 19) + "Z";
      if (onCheckpoint) await onCheckpoint(state);
      return {state, head};
    }

    const endBlock = Math.min(head, state.last_block + MAX_CATCHUP_BLOCKS_PER_TICK);
    const blocks = [];
    for (let b = state.last_block + 1; b <= endBlock; b++) blocks.push(b);

    for (let i = 0; i < blocks.length; i += 30) {
      const chunk = blocks.slice(i, i + 30);
      const hashes = await Promise.all(chunk.map(b => client.call("chain_getBlockHash", [b])));
      const bodies = await Promise.all(hashes.map(bh => client.call("chain_getBlock", [bh])));
      for (let j = 0; j < chunk.length; j++) {
        const bnum = chunk[j];
        const bh = hashes[j];
        const exts = bodies[j] && bodies[j].block && Array.isArray(bodies[j].block.extrinsics) ? bodies[j].block.extrinsics : [];
        let blockEvRaw = null;
        for (let eidx = 0; eidx < exts.length; eidx++) {
          const low = String(exts[eidx] || "").toLowerCase();
          const hasRemark = low.includes(REMARK_PREFIX_HEX);
          const hasGammaCandidate =
            low.includes(GAMMA_SPEND_116_HEX) ||
            GAMMA_MINT_116_RE.test(low) ||
            GAMMA_MINT_STAKE_116_RE.test(low);
          if (!hasRemark && !hasGammaCandidate) continue;
          const remarks = hasRemark ? extractAsciiRemarks(low) : [];
          if (!hasGammaCandidate && (remarks.length !== 1 || !ID.test(remarks[0].cid))) continue;

          if (blockEvRaw === null) {
            try {
              blockEvRaw = await client.call("state_getStorage", [SYSTEM_EVENTS_KEY, bh]);
            } catch {
              blockEvRaw = null;
            }
            if (!blockEvRaw) {
              if (!archClient) archClient = await openWsRpc(FINNEY_ARCHIVE_WS_URL, 8000);
              blockEvRaw = await archClient.call("state_getStorage", [SYSTEM_EVENTS_KEY, bh], 8000);
            }
          }
          if (typeof blockEvRaw !== "string") continue;
          const {gammaMints, gammaSpends, stakeBurns} = decodeSn116ExtrinsicEvents(blockEvRaw, eidx, remarks);

          if (!isDict(state.gamma)) state.gamma = emptyGammaState();
          if (!isDict(state.gamma.hotkeys)) state.gamma.hotkeys = {};

          for (const gm of gammaMints) {
            state.gamma.mint_count += 1;
            state.gamma.tao_burned_rao += gm.taoBurned;
            state.gamma.alpha_burned_rao += gm.alpha;
            state.gamma.gamma_minted_units += gm.gamma;
            const hkRec = state.gamma.hotkeys[gm.hotkeyHex] || {minted_units: 0, spent_units: 0};
            hkRec.minted_units += gm.gamma;
            state.gamma.hotkeys[gm.hotkeyHex] = hkRec;
            if (!state.gamma.latest_block || bnum > state.gamma.latest_block) state.gamma.latest_block = bnum;
          }

          for (const gs of gammaSpends) {
            state.gamma.gamma_spent_units += gs.amount;
            const hkRec = state.gamma.hotkeys[gs.hotkeyHex] || {minted_units: 0, spent_units: 0};
            hkRec.spent_units += gs.amount;
            state.gamma.hotkeys[gs.hotkeyHex] = hkRec;
            if (gs.amount >= MIN_GAMMA_FEE_UNITS) {
              if (remarks.length === 1 && ID.test(remarks[0].cid)) {
                const {cid, hotkey} = remarks[0];
                let cState = state.challenges[cid];
                if (!isDict(cState)) {
                  cState = {
                    challenge_version: "1.0",
                    latest_burn_block: null,
                    all_time: {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0, miner_fps: []},
                    exam: {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0, miner_fps: []},
                  };
                  state.challenges[cid] = cState;
                }
                const fp = await minerFingerprint(cid, hotkey);
                cState.all_time.paid_burns += 1;
                if (!cState.all_time.miner_fps.includes(fp)) cState.all_time.miner_fps.push(fp);
                if (bnum >= EXAM_OPEN_BLOCK) {
                  cState.exam.paid_burns += 1;
                  if (!cState.exam.miner_fps.includes(fp)) cState.exam.miner_fps.push(fp);
                }
                if (!cState.latest_burn_block || bnum > cState.latest_burn_block) cState.latest_burn_block = bnum;
              } else {
                state.gamma.unattributed_spends += 1;
              }
              if (!state.gamma.latest_block || bnum > state.gamma.latest_block) state.gamma.latest_block = bnum;
            }
          }

          for (const sb of stakeBurns) {
            let cState = state.challenges[sb.cid];
            if (!isDict(cState)) {
              cState = {
                challenge_version: "1.0",
                latest_burn_block: null,
                all_time: {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0, miner_fps: []},
                exam: {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0, miner_fps: []},
              };
              state.challenges[sb.cid] = cState;
            }
            const fp = await minerFingerprint(sb.cid, sb.hotkey);
            cState.all_time.paid_burns += 1;
            cState.all_time.tao_burned_rao += sb.amt;
            cState.all_time.alpha_burned_rao += sb.alp;
            if (!cState.all_time.miner_fps.includes(fp)) cState.all_time.miner_fps.push(fp);
            if (bnum >= EXAM_OPEN_BLOCK) {
              cState.exam.paid_burns += 1;
              cState.exam.tao_burned_rao += sb.amt;
              cState.exam.alpha_burned_rao += sb.alp;
              if (!cState.exam.miner_fps.includes(fp)) cState.exam.miner_fps.push(fp);
            }
            if (!cState.latest_burn_block || bnum > cState.latest_burn_block) cState.latest_burn_block = bnum;
          }
        }
      }
      state.last_block = chunk[chunk.length - 1];
      if (onCheckpoint && ((i + 30) % 60 === 0)) {
        state.checked_ms = Date.now();
        state.as_of = new Date(state.checked_ms).toISOString().slice(0, 19) + "Z";
        await onCheckpoint(state);
      }
    }

    state.checked_ms = Date.now();
    state.as_of = new Date(state.checked_ms).toISOString().slice(0, 19) + "Z";
    if (onCheckpoint) await onCheckpoint(state);
  } catch {
    // Keep last verified checkpoint on transient RPC timeout; flush any completed chunks
    if (onCheckpoint && state.last_block > SN116_SEED.last_block) {
      try { await onCheckpoint(state); } catch { /* ignore */ }
    }
  } finally {
    client.close();
    if (archClient) archClient.close();
  }
  return {state, head};
}

// Global SQLite-backed Durable Object (`env.BURN_LEDGER`): single planet-wide monotonic burn ledger
// persisted on disk so idle overnight eviction or cold edge PoPs can never roll the counter backwards.
export class Sn116BurnLedger {
  constructor(ctx, env = {}) {
    this.ctx = ctx;
    this.env = env || {};
    this.mem = null;
    this.minerWm = null;
    this.inflight = null;
  }

  async _loadMinerWatermarks() {
    if (this.minerWm && isDict(this.minerWm.miners)) return this.minerWm;
    const stored = await this.ctx.storage.get(DO_MINER_WATERMARKS_KEY);
    if (isDict(stored) && isDict(stored.miners)) {
      this.minerWm = stored;
      return this.minerWm;
    }
    this.minerWm = {schema: "carbon.miner_bonus.watermarks.v1", updated_ms: 0, miners: {}};
    return this.minerWm;
  }

  async _mergeMinerWatermarks(payload) {
    const cur = await this._loadMinerWatermarks();
    const updates = isDict(payload) && isDict(payload.miners) ? payload.miners : {};
    let changed = false;
    const nextMiners = {...cur.miners};
    for (const [ck, obs] of Object.entries(updates)) {
      if (typeof ck !== "string" || !/^[1-9A-HJ-NP-Za-km-z]{46,50}$/.test(ck) || !isDict(obs)) continue;
      const prev = isDict(nextMiners[ck]) ? nextMiners[ck] : {};
      const maxCrownEarnedAlpha = Math.max(
        Number(prev.maxCrownEarnedAlpha) || 0,
        Number(obs.crownEarnedAlpha) || 0,
      );
      const maxSoldPct = Math.min(100, Math.max(
        Number(prev.maxSoldPct) || 0,
        Number(obs.soldPct) || 0,
      ));
      const prevFirst = Number.isSafeInteger(prev.firstSeenEpoch) && prev.firstSeenEpoch > 0 ? prev.firstSeenEpoch : null;
      const obsFirst = Number.isSafeInteger(obs.firstSeenEpoch) && obs.firstSeenEpoch > 0 ? obs.firstSeenEpoch : null;
      const firstSeenEpoch = prevFirst !== null && obsFirst !== null ? Math.min(prevFirst, obsFirst) : (prevFirst ?? obsFirst);
      const nextChallenge = (typeof obs.challenge === "string" && obs.challenge && obs.challenge !== "Subnet 116 Active Crown")
        ? obs.challenge
        : (prev.challenge || obs.challenge || "Subnet 116 Active Crown");
      const merged = {
        uid: Number.isSafeInteger(obs.uid) ? obs.uid : (Number.isSafeInteger(prev.uid) ? prev.uid : null),
        hotkey: typeof obs.hotkey === "string" && obs.hotkey ? obs.hotkey : (prev.hotkey || null),
        challenge: nextChallenge,
        maxCrownEarnedAlpha: Math.round(maxCrownEarnedAlpha * 100) / 100,
        maxSoldPct: Math.round(maxSoldPct * 100) / 100,
        firstSeenEpoch,
        lastSeenEpoch: Math.max(Number(prev.lastSeenEpoch) || 0, Number(obs.lastSeenEpoch) || 0) || null,
        lastLiveStakeAlpha: Number.isFinite(Number(obs.liveStakeAlpha)) ? Math.round(Number(obs.liveStakeAlpha) * 100) / 100 : (prev.lastLiveStakeAlpha ?? null),
      };
      if (JSON.stringify(prev) !== JSON.stringify(merged)) {
        nextMiners[ck] = merged;
        changed = true;
      }
    }
    if (changed) {
      this.minerWm = {schema: "carbon.miner_bonus.watermarks.v1", updated_ms: Date.now(), miners: nextMiners};
      await this.ctx.storage.put(DO_MINER_WATERMARKS_KEY, this.minerWm);
    }
    return this.minerWm;
  }

  async _load() {
    if (isValidChainState(this.mem)) return this.mem;
    const rawStored = await this.ctx.storage.get(DO_STATE_KEY);
    const stored = upgradeStoredChainState(rawStored);
    if (isValidChainState(stored)) {
      this.mem = stored;
      if (stored !== rawStored) await this.ctx.storage.put(DO_STATE_KEY, this.mem);
      return this.mem;
    }
    this.mem = cloneSeed();
    await this.ctx.storage.put(DO_STATE_KEY, this.mem);
    return this.mem;
  }

  async _save(next) {
    if (!isValidChainState(next)) return;
    if (isValidChainState(this.mem) && next.last_block < this.mem.last_block) return;
    this.mem = JSON.parse(JSON.stringify(next));
    await this.ctx.storage.put(DO_STATE_KEY, this.mem);
  }

  async _scheduleNext(behind) {
    try {
      if (typeof this.ctx.storage.setAlarm === "function") {
        await this.ctx.storage.setAlarm(Date.now() + (behind ? DO_ALARM_CATCHUP_MS : DO_ALARM_IDLE_MS));
      }
    } catch { /* ignore in test stubs without alarm support */ }
  }

  async sync(force = false) {
    if (this.inflight) return this.inflight;
    this.inflight = (async () => {
      const current = await this._load();
      if (!force && Date.now() - (current.checked_ms || 0) < CHAIN_REFRESH_MS) {
        return current;
      }
      const wsList = this.env.FINNEY_WS_URL ? [this.env.FINNEY_WS_URL, ...FINNEY_WS_URLS] : FINNEY_WS_URLS;
      const working = JSON.parse(JSON.stringify(current));
      const {state, head} = await advanceSn116ChainState(working, wsList, s => this._save(s));
      const behind = Number.isSafeInteger(head) && state.last_block < head;
      await this._scheduleNext(behind);
      return this.mem || state;
    })().finally(() => {
      this.inflight = null;
    });
    return this.inflight;
  }

  async fetch(request) {
    const url = new URL(request.url);
    if (url.pathname === "/miner-watermarks") {
      if (request.method === "POST") {
        let body = null;
        try { body = await request.json(); } catch { body = null; }
        const state = await this._mergeMinerWatermarks(body);
        return new Response(JSON.stringify(state), {
          status: 200,
          headers: {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"},
        });
      }
      const state = await this._loadMinerWatermarks();
      return new Response(JSON.stringify(state), {
        status: 200,
        headers: {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"},
      });
    }
    const force = url.searchParams.get("force") === "1";
    const state = await this.sync(force);
    return new Response(JSON.stringify(state), {
      status: 200,
      headers: {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"},
    });
  }

  async alarm() {
    try {
      await this.sync(true);
    } catch {
      await this._scheduleNext(false);
    }
  }
}

async function syncSn116ChainState(wsUrls = FINNEY_WS_URLS) {
  const state = await loadCachedChainState();
  if (Date.now() - (state.checked_ms || 0) < CHAIN_REFRESH_MS) return state;
  const {state: updated} = await advanceSn116ChainState(state, wsUrls, s => saveCachedChainState(s));
  return updated;
}

export async function sn116ChainState(wsUrls = FINNEY_WS_URLS, env = {}) {
  if (env && env.BURN_LEDGER && typeof env.BURN_LEDGER.idFromName === "function") {
    const nowMs = Date.now();
    if (
      isValidChainState(MEM_DO_READ.state) &&
      nowMs - MEM_DO_READ.at_ms < DO_READ_CACHE_MS
    ) {
      return MEM_DO_READ.state;
    }
    try {
      const stub = env.BURN_LEDGER.get(env.BURN_LEDGER.idFromName(DO_INSTANCE_NAME));
      const res = await stub.fetch("https://burn-ledger.internal/state");
      if (res && res.ok) {
        const parsed = await res.json();
        if (isValidChainState(parsed)) {
          if (!isValidChainState(MEM_DO_READ.state) || parsed.last_block >= MEM_DO_READ.state.last_block) {
            MEM_DO_READ = {state: parsed, at_ms: Date.now()};
          }
          await saveCachedChainState(MEM_DO_READ.state);
          return MEM_DO_READ.state;
        }
      }
    } catch {
      if (isValidChainState(MEM_DO_READ.state)) return MEM_DO_READ.state;
    }
  }
  if (!INFLIGHT_CHAIN_SYNC) {
    INFLIGHT_CHAIN_SYNC = syncSn116ChainState(wsUrls).finally(() => { INFLIGHT_CHAIN_SYNC = null; });
  }
  return INFLIGHT_CHAIN_SYNC;
}

function isCarbonMainnetHost(host) {
  return typeof host === "string"
    && (host === "carbonphysics.ai" || host.endsWith(".carbonphysics.ai"))
    && !/(^|[.-])test(net)?([.-]|$)/iu.test(host);
}

export function isLiveSn116Door(target, env = {}, board = null) {
  if (!target || !ID.test(target.challengeId)) return false;
  if (board && isDict(board.launch) && typeof board.launch.network === "string" && board.launch.network !== "mainnet") {
    return false;
  }
  return Boolean((env && env.FINNEY_WS_URL) || isCarbonMainnetHost(target.host));
}

function panelFromChainState(state, challengeId, liveVersion = null, allowEmpty = false) {
  let c = state && state.challenges && state.challenges[challengeId];
  if (!c) {
    if (!allowEmpty) return null;
    c = {
      challenge_version: liveVersion && VERSION.test(liveVersion) ? liveVersion : "1.0",
      latest_burn_block: null,
      all_time: {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0, miner_fps: []},
      exam: {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0, miner_fps: []},
    };
  }
  const ver = liveVersion && VERSION.test(liveVersion) ? liveVersion : c.challenge_version;
  return {
    state: "ACCEPTED",
    code: null,
    fees: {
      netuid: 116,
      challenge_id: challengeId,
      challenge_version: ver,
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
      as_of: (state && state.as_of) || SN116_SEED.as_of,
    },
  };
}

// A door that does not serve fees yet (404) or cannot answer (5xx, timeout, connection error) is filled in from the
// chain, so one door being down or restarting never drops a board from the counts or the totals. A door that answers
// with something else (a refused or malformed document, a 4xx other than 404) stays a refusal.
export function fallbackEligible(panel) {
  if (!panel) return false;
  if (panel.state === "NOT_SERVED") return true;
  return panel.state === "UNAVAILABLE" && (panel.code === "fees_unreachable" || /^fees_http_5\d\d$/u.test(String(panel.code)));
}

export async function doorFeesWithFallback(feedUrl, fetcher, headers, ttl, env = {}, board = null) {
  const panel = await doorFees(feedUrl, fetcher, headers, ttl);
  if (!fallbackEligible(panel)) return panel;
  const target = feesUrl(feedUrl);
  if (!isLiveSn116Door(target, env, board)) return panel;
  const wsList = env.FINNEY_WS_URL ? [env.FINNEY_WS_URL, ...FINNEY_WS_URLS] : FINNEY_WS_URLS;
  const state = await sn116ChainState(wsList, env);
  const liveVer = board && board.challenge && typeof board.challenge.version === "string" ? board.challenge.version : null;
  const isSignedMainnet = Boolean(board && isDict(board.launch) && board.launch.network === "mainnet");
  return panelFromChainState(state, target.challengeId, liveVer, isSignedMainnet) || panel;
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

  const boardOf = slug => (site && site.boards && typeof site.boards.get === "function" ? site.boards.get(slug) : null);
  let chainState = null;
  const hasSn116Doors = entries.some(([slug, feedUrl]) => isLiveSn116Door(feesUrl(feedUrl), env, boardOf(slug)));
  const needsFallback = entries.some(([slug, feedUrl], idx) => fallbackEligible(rawPanels[idx]) && isLiveSn116Door(feesUrl(feedUrl), env, boardOf(slug)));
  if (needsFallback || (hasSn116Doors && env && (env.BURN_LEDGER || env.FINNEY_WS_URL))) {
    const wsList = env.FINNEY_WS_URL ? [env.FINNEY_WS_URL, ...FINNEY_WS_URLS] : FINNEY_WS_URLS;
    chainState = await sn116ChainState(wsList, env);
  } else if (hasSn116Doors) {
    chainState = cloneSeed();
  }

  const boards = {};
  const seenDoors = new Set();
  const allSum = {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0};
  const examSum = {paid_burns: 0, tao_burned_rao: 0, alpha_burned_rao: 0};
  let latestBlock = null;
  let newestAsOf = null;
  let acceptedMainnet = 0;

  const seenChallengeIds = new Set();
  const addPanel = panel => {
    if (!panel || panel.state !== "ACCEPTED" || !panel.fees || panel.fees.netuid !== 116) return;
    const f = panel.fees;
    const doorKey = `${f.netuid}:${f.challenge_id}:${f.challenge_version}`;
    if (seenDoors.has(doorKey)) return;
    seenDoors.add(doorKey);
    seenChallengeIds.add(f.challenge_id);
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
  };

  for (let i = 0; i < entries.length; i++) {
    const [slug, feedUrl] = entries[i];
    const board = boardOf(slug);
    let panel = rawPanels[i];
    if (fallbackEligible(panel) && chainState) {
      const target = feesUrl(feedUrl);
      if (isLiveSn116Door(target, env, board)) {
        const liveVer = board && board.challenge && typeof board.challenge.version === "string" ? board.challenge.version : null;
        const isSignedMainnet = Boolean(board && isDict(board.launch) && board.launch.network === "mainnet");
        panel = panelFromChainState(chainState, target.challengeId, liveVer, isSignedMainnet) || panel;
      }
    }
    boards[slug] = panel;
    addPanel(panel);
  }

  if (hasSn116Doors || acceptedMainnet > 0) {
    const stateForRetired = chainState || cloneSeed();
    for (const [cid, retiredSlug] of Object.entries(RETIRED_CHALLENGE_SLUGS)) {
      if (!seenChallengeIds.has(cid) && !Object.prototype.hasOwnProperty.call(boards, retiredSlug)) {
        const retiredPanel = panelFromChainState(stateForRetired, cid);
        if (retiredPanel) {
          boards[retiredSlug] = retiredPanel;
          addPanel(retiredPanel);
        }
      }
    }
    if (hasSn116Doors && stateForRetired && isDict(stateForRetired.challenges)) {
      for (const [cid, c] of Object.entries(stateForRetired.challenges)) {
        if (seenChallengeIds.has(cid) || !isDict(c) || !isDict(c.all_time) || !(c.all_time.paid_burns > 0)) continue;
        const retiredSlug = `${cid}-${c.challenge_version || "1.0"}--no-class`;
        if (!Object.prototype.hasOwnProperty.call(boards, retiredSlug)) {
          const retiredPanel = panelFromChainState(stateForRetired, cid);
          if (retiredPanel) {
            boards[retiredSlug] = retiredPanel;
            addPanel(retiredPanel);
          }
        }
      }
    }
  }

  const gState = chainState && isDict(chainState.gamma) ? chainState.gamma : emptyGammaState();
  if (acceptedMainnet > 0) {
    allSum.paid_burns += Number(gState.unattributed_spends) || 0;
    examSum.paid_burns += Number(gState.unattributed_spends) || 0;
    allSum.tao_burned_rao += Number(gState.tao_burned_rao) || 0;
    examSum.tao_burned_rao += Number(gState.tao_burned_rao) || 0;
    allSum.alpha_burned_rao += Number(gState.alpha_burned_rao) || 0;
    examSum.alpha_burned_rao += Number(gState.alpha_burned_rao) || 0;
    if (Number.isSafeInteger(gState.latest_block) && gState.latest_block > 0 && (latestBlock === null || gState.latest_block > latestBlock)) {
      latestBlock = gState.latest_block;
    }
    if (newestAsOf === null && chainState && typeof chainState.as_of === "string") {
      newestAsOf = chainState.as_of;
    }
  }

  return {
    schema: DASHBOARD_FEES_SCHEMA,
    netuid: 116,
    tao_usd: spot,
    gamma: {
      enabled: true,
      service_hotkey: SN116_RECEIVER,
      fee_gamma: "2.25",
      fee_gamma_units: MIN_GAMMA_FEE_UNITS,
      fallback_fee_tao: "0.0125",
      fallback_fee_rao: MIN_FEE_RAO,
      mint_count: Number(gState.mint_count) || 0,
      tao_burned_rao: Number(gState.tao_burned_rao) || 0,
      alpha_burned_rao: Number(gState.alpha_burned_rao) || 0,
      gamma_minted_units: Number(gState.gamma_minted_units) || 0,
      gamma_spent_units: Number(gState.gamma_spent_units) || 0,
      paid_spends: Number(gState.unattributed_spends) || 0,
      latest_block: Number.isSafeInteger(gState.latest_block) ? gState.latest_block : null,
    },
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

export async function minerGammaBalance(hotkeySs58, env = {}) {
  const cleanHk = typeof hotkeySs58 === "string" ? hotkeySs58.trim() : "";
  const pubHex = ss58ToPubHex(cleanHk);
  let mintedUnits = 0;
  let spentUnits = 0;
  let asOf = SN116_SEED.as_of;
  if (pubHex) {
    const wsList = env.FINNEY_WS_URL ? [env.FINNEY_WS_URL, ...FINNEY_WS_URLS] : FINNEY_WS_URLS;
    const state = await sn116ChainState(wsList, env);
    if (state && typeof state.as_of === "string") asOf = state.as_of;
    const rec = state && isDict(state.gamma) && isDict(state.gamma.hotkeys) ? state.gamma.hotkeys[pubHex] : null;
    if (isDict(rec)) {
      mintedUnits = Number(rec.minted_units) || 0;
      spentUnits = Number(rec.spent_units) || 0;
    }
  }
  const fmtGammaUsd = units => (Math.max(0, units) / 1e9).toFixed(2);
  // Per Subtensor services.mdx: `credited_usd` reflects gamma spent at this service hotkey;
  // `deposit_minted_usd` and `deposit_unspent_usd` expose on-chain deposit minting telemetry.
  return {
    hotkey: pubHex ? cleanHk : "",
    netuid: 116,
    service_hotkey: SN116_RECEIVER,
    submission_fee_usd: "2.25",
    submission_fee_gamma: "2.25",
    fallback_fee_tao: "0.0125",
    credited_usd: fmtGammaUsd(spentUnits),
    used_usd: fmtGammaUsd(spentUnits),
    remaining_usd: "0.00",
    deposit_minted_usd: fmtGammaUsd(mintedUnits),
    deposit_unspent_usd: fmtGammaUsd(Math.max(0, mintedUnits - spentUnits)),
    as_of: asOf,
  };
}
