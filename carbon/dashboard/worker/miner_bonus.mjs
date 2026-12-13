// worker/miner_bonus.mjs
var DEFAULT_FINNEY_RPC = "https://lite.chain.opentensor.ai";
var STAKING_V2 = "0x0000000000000000000000000000000000000805";
var LOYALTY_VAULT_ADDRESS = "0xa55494D4dB43f6280F181cB5e5872D4eb2dA26A8";
var LOYALTY_VAULT_COLDKEY = "5GL7zk9X9896u8ybV3qUtsVRMhBtTUChKyUtNJYfzsnqeXYz";
var TREASURY_VAULT_COLDKEY = "5HVHGgWc1RvFFCkS678oB4DBjR8ZumAiAFsVXDf3aJCNbY8T";
var OWNER_COLDKEY = "5D5RwyMPFaKLwChEcfb5yPA6VENHxJBagcHkP5aztfg8Ynj9";
var LOYALTY_VAULT_COLDKEY_HEX = "bcb2dff34a6bbb526d6037307bf37253ea14538ec5b20452acdc97e7e19e8655";
var LOYALTY_SINK0_HEX = "596dfddc60367931333e100f84149a466018f18997569d9ccf2f1f969055e45e";
var LOYALTY_SINK1_HEX = "dca0d5426fdbdc490aa9358b92be3946371f8c84948efc8757f87185cb614000";
var NETUID_116_WORD = "0000000000000000000000000000000000000000000000000000000000000074";
var SEL_PARKED_STAKE_RAO = "0x5629f30e";
var SEL_GET_STAKE = "0xe3b598fa";
var EXCLUDED_COLDKEYS = /* @__PURE__ */ new Set([
  OWNER_COLDKEY,
  TREASURY_VAULT_COLDKEY,
  LOYALTY_VAULT_COLDKEY
]);
var POLICY_V11 = {
  version: "mainnet-winner-v11",
  holdMode: "lot_vest_v1",
  netuid: 116,
  totalSlots: 8,
  etaoAnchorBps: 4100,
  holdCapBps: 4e3,
  proveLockEpochs: 600,
  dripEpochs: 1200,
  holdWindowEpochs: 1800,
  windowBonusRateBps: 5e3,
  freeSellBps: 2e3,
  zeroBonusSoldBps: 5e3,
  reignGapEpochs: 40
};
var VERIFIED_CROWN_LOTS = [
  {
    id: "uid-354-motor",
    uid: 354,
    hotkey: "5HKf8RVX7tzCZGf4vmpSFpmetFNxaRcdd3R36rN6UjQ3CLjx",
    coldkey: "5GNT77U8rC81CAzJu6r2FzkwYHiBFEAtiBnVdSE6WAejoGCd",
    challenge: "Motor Magnetics",
    cleanHoldStartEpoch: 26659,
    initialCrownAlpha: 147.613555174,
    verifiedCleanStakeAlpha: 2787.085643292
  }
];
var B2B_IV = [
  0x6a09e667f3bcc908n,
  0xbb67ae8584caa73bn,
  0x3c6ef372fe94f82bn,
  0xa54ff53a5f1d36f1n,
  0x510e527fade682d1n,
  0x9b05688c2b3e6c1fn,
  0x1f83d9abfb41bd6bn,
  0x5be0cd19137e2179n
];
var B2B_SIGMA = [
  [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15],
  [14, 10, 4, 8, 9, 15, 13, 6, 1, 12, 0, 2, 11, 7, 5, 3],
  [11, 8, 12, 0, 5, 2, 15, 13, 10, 14, 3, 6, 7, 1, 9, 4],
  [7, 9, 3, 1, 13, 12, 11, 14, 2, 6, 5, 10, 4, 0, 15, 8],
  [9, 0, 5, 7, 2, 4, 10, 15, 14, 1, 11, 12, 6, 8, 3, 13],
  [2, 12, 6, 10, 0, 11, 8, 3, 4, 13, 7, 5, 15, 14, 1, 9],
  [12, 5, 1, 15, 14, 13, 4, 10, 0, 7, 6, 3, 9, 2, 8, 11],
  [13, 11, 7, 14, 12, 1, 3, 9, 5, 0, 15, 4, 8, 6, 2, 10],
  [6, 15, 14, 9, 11, 3, 0, 8, 12, 2, 13, 7, 1, 4, 10, 5],
  [10, 2, 8, 4, 7, 6, 1, 5, 15, 11, 9, 14, 3, 12, 13, 0],
  [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15],
  [14, 10, 4, 8, 9, 15, 13, 6, 1, 12, 0, 2, 11, 7, 5, 3]
];
var MASK64 = 0xffffffffffffffffn;
var rotr64 = (x, n) => (x >> BigInt(n) | x << BigInt(64 - n) & MASK64) & MASK64;
function blake2b512(input) {
  const h = B2B_IV.slice();
  h[0] ^= 0x01010040n;
  const v = new Array(16);
  const m = new Array(16);
  const block = new Uint8Array(128);
  const len = input.length;
  let offset = 0;
  function compress(last) {
    for (let i = 0; i < 8; i++) {
      v[i] = h[i];
      v[i + 8] = B2B_IV[i];
    }
    v[12] ^= BigInt(offset);
    if (last) v[14] = ~v[14] & MASK64;
    for (let i = 0; i < 16; i++) {
      const p = i * 8;
      let w = 0n;
      for (let j = 7; j >= 0; j--) w = w << 8n | BigInt(block[p + j]);
      m[i] = w;
    }
    for (let r = 0; r < 12; r++) {
      const s = B2B_SIGMA[r];
      const G = (a, b, c, d, x, y) => {
        v[a] = v[a] + v[b] + x & MASK64;
        v[d] = rotr64(v[d] ^ v[a], 32);
        v[c] = v[c] + v[d] & MASK64;
        v[b] = rotr64(v[b] ^ v[c], 24);
        v[a] = v[a] + v[b] + y & MASK64;
        v[d] = rotr64(v[d] ^ v[a], 16);
        v[c] = v[c] + v[d] & MASK64;
        v[b] = rotr64(v[b] ^ v[c], 63);
      };
      G(0, 4, 8, 12, m[s[0]], m[s[1]]);
      G(1, 5, 9, 13, m[s[2]], m[s[3]]);
      G(2, 6, 10, 14, m[s[4]], m[s[5]]);
      G(3, 7, 11, 15, m[s[6]], m[s[7]]);
      G(0, 5, 10, 15, m[s[8]], m[s[9]]);
      G(1, 6, 11, 12, m[s[10]], m[s[11]]);
      G(2, 7, 8, 13, m[s[12]], m[s[13]]);
      G(3, 4, 9, 14, m[s[14]], m[s[15]]);
    }
    for (let i = 0; i < 8; i++) h[i] = (h[i] ^ v[i] ^ v[i + 8]) & MASK64;
  }
  let pos = 0;
  while (len - pos > 128) {
    block.set(input.subarray(pos, pos + 128), 0);
    pos += 128;
    offset += 128;
    compress(false);
  }
  block.fill(0);
  const rem = len - pos;
  if (rem > 0) block.set(input.subarray(pos), 0);
  offset += rem;
  compress(true);
  const out = new Uint8Array(64);
  for (let i = 0; i < 8; i++) {
    let w = h[i];
    for (let j = 0; j < 8; j++) {
      out[i * 8 + j] = Number(w & 0xffn);
      w >>= 8n;
    }
  }
  return out;
}
var BASE58_ALPH = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz";
var SS58_PREFIX = new Uint8Array([83, 83, 53, 56, 80, 82, 69]);
function base58Encode(bytes) {
  let v = 0n;
  for (let i = 0; i < bytes.length; i++) v = v << 8n | BigInt(bytes[i]);
  let out = "";
  while (v > 0n) {
    out = BASE58_ALPH[Number(v % 58n)] + out;
    v /= 58n;
  }
  for (let i = 0; i < bytes.length && bytes[i] === 0; i++) out = "1" + out;
  return out;
}
function pubkeyBytesToSs58(pk) {
  const pre = new Uint8Array(7 + 33);
  pre.set(SS58_PREFIX, 0);
  pre[7] = 42;
  pre.set(pk, 8);
  const hash2 = blake2b512(pre);
  const full = new Uint8Array(35);
  full[0] = 42;
  full.set(pk, 1);
  full[33] = hash2[0];
  full[34] = hash2[1];
  return base58Encode(full);
}
function ss58ToPubkeyHex(addr) {
  if (typeof addr !== "string" || !/^[1-9A-HJ-NP-Za-km-z]{46,50}$/.test(addr)) return null;
  let v = 0n;
  for (const ch of addr) {
    const idx = BASE58_ALPH.indexOf(ch);
    if (idx < 0) return null;
    v = v * 58n + BigInt(idx);
  }
  const bytes = [];
  while (v > 0n) {
    bytes.push(Number(v & 0xffn));
    v >>= 8n;
  }
  bytes.reverse();
  let pad = 0;
  for (const ch of addr) {
    if (ch === "1") pad++;
    else break;
  }
  const full = new Uint8Array(pad + bytes.length);
  full.set(bytes, pad);
  if (full.length !== 35 || full[0] !== 42) return null;
  return Array.from(full.subarray(1, 33), (x) => x.toString(16).padStart(2, "0")).join("");
}
function bytesToHex(bytes) {
  let out = "";
  for (let i = 0; i < bytes.length; i++) out += bytes[i].toString(16).padStart(2, "0");
  return out;
}
function hexToBytes(h) {
  const s = typeof h === "string" && h.startsWith("0x") ? h.slice(2) : String(h || "");
  if (s.length % 2 !== 0) return new Uint8Array(0);
  const out = new Uint8Array(s.length / 2);
  for (let i = 0; i < out.length; i++) out[i] = parseInt(s.slice(i * 2, i * 2 + 2), 16);
  return out;
}
function parseHexBigInt(hex) {
  if (typeof hex !== "string" || !hex.startsWith("0x") || hex.length <= 2) return 0n;
  try {
    return BigInt(hex);
  } catch {
    return 0n;
  }
}
function readCompact(b, o) {
  const mode = b[o] & 3;
  if (mode === 0) return [BigInt(b[o] >> 2), o + 1];
  if (mode === 1) return [BigInt((b[o] | b[o + 1] << 8) >>> 2), o + 2];
  if (mode === 2) return [BigInt((b[o] | b[o + 1] << 8 | b[o + 2] << 16 | b[o + 3] << 24) >>> 2), o + 4];
  const len = (b[o] >> 2) + 4;
  let v = 0n;
  for (let i = 0; i < len; i++) v |= BigInt(b[o + 1 + i]) << BigInt(8 * i);
  return [v, o + 1 + len];
}
function readCompactVecU8(b, o) {
  let len;
  [len, o] = readCompact(b, o);
  const n = Number(len);
  const chars = new Uint8Array(n);
  for (let i = 0; i < n; i++) {
    let c;
    [c, o] = readCompact(b, o);
    chars[i] = Number(c);
  }
  return [new TextDecoder().decode(chars), o];
}
function decodeDynamicInfo(hex) {
  const b = hexToBytes(hex);
  if (!b.length || b[0] !== 1) return null;
  let o = 1;
  let netuid;
  [netuid, o] = readCompact(b, o);
  o += 64;
  let name, sym;
  [name, o] = readCompactVecU8(b, o);
  [sym, o] = readCompactVecU8(b, o);
  const keys = [
    "tempo",
    "lastStep",
    "blocksSinceLastStep",
    "emission",
    "alphaIn",
    "alphaOut",
    "taoIn",
    "alphaOutEmission",
    "alphaInEmission",
    "taoInEmission",
    "pendingAlphaEmission",
    "pendingRootEmission"
  ];
  const out = { netuid: Number(netuid), name, sym };
  for (const k of keys) {
    let val;
    [val, o] = readCompact(b, o);
    out[k] = val;
  }
  return out;
}
function decodeNeuronsLite(hex) {
  const b = hexToBytes(hex);
  if (!b.length) return [];
  let o = 0;
  let count2;
  [count2, o] = readCompact(b, o);
  const n = Number(count2);
  const out = [];
  for (let i = 0; i < n && o < b.length; i++) {
    const hkBytes = b.subarray(o, o + 32);
    o += 32;
    const ckBytes = b.subarray(o, o + 32);
    o += 32;
    let uid, netuid;
    [uid, o] = readCompact(b, o);
    [netuid, o] = readCompact(b, o);
    const active = b[o] !== 0;
    o += 1;
    o += 34;
    o += 31;
    let stakeLen;
    [stakeLen, o] = readCompact(b, o);
    let totalStakeRao = 0n;
    let selfStakeRao = 0n;
    const stakers = [];
    const ckHex = bytesToHex(ckBytes);
    for (let s = 0; s < Number(stakeLen); s++) {
      const stakerHex = bytesToHex(b.subarray(o, o + 32));
      o += 32;
      let amt;
      [amt, o] = readCompact(b, o);
      totalStakeRao += amt;
      if (amt > 0n) stakers.push([stakerHex, amt]);
      if (stakerHex === ckHex) selfStakeRao += amt;
    }
    let rank, emission, incentive, consensus, trust2, vtrust, dividends, lastUpdate;
    [rank, o] = readCompact(b, o);
    [emission, o] = readCompact(b, o);
    [incentive, o] = readCompact(b, o);
    [consensus, o] = readCompact(b, o);
    [trust2, o] = readCompact(b, o);
    [vtrust, o] = readCompact(b, o);
    [dividends, o] = readCompact(b, o);
    [lastUpdate, o] = readCompact(b, o);
    const vpermit = b[o] !== 0;
    o += 1;
    let pruningScore;
    [pruningScore, o] = readCompact(b, o);
    out.push({
      uid: Number(uid),
      netuid: Number(netuid),
      active,
      hkHex: bytesToHex(hkBytes),
      ckHex,
      hkBytes: new Uint8Array(hkBytes),
      ckBytes: new Uint8Array(ckBytes),
      totalStakeRao,
      selfStakeRao,
      stakers,
      incentive: Number(incentive),
      emissionRao: emission,
      dividends: Number(dividends),
      vpermit,
      lastUpdate: Number(lastUpdate)
    });
  }
  return out;
}
function encodeCompactHex(n) {
  const v = Number(n) >>> 0;
  if (v < 64) return (v << 2).toString(16).padStart(2, "0");
  if (v < 16384) {
    const w = (v << 2) | 1;
    return (w & 0xff).toString(16).padStart(2, "0") + ((w >>> 8) & 0xff).toString(16).padStart(2, "0");
  }
  const w = ((v << 2) | 2) >>> 0;
  return [w & 0xff, (w >>> 8) & 0xff, (w >>> 16) & 0xff, (w >>> 24) & 0xff]
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}
function decodeStakeAvailabilityHex(rawHex, outRaoByHex) {
  if (typeof rawHex !== "string" || !rawHex.startsWith("0x") || rawHex.length <= 6) return 0;
  try {
    const buf = hexToBytes(rawHex);
    if (buf.length < 2) return 0;
    let o = 0;
    let cnt;
    [cnt, o] = readCompact(buf, o);
    const n = Number(cnt);
    let decoded = 0;
    for (let i = 0; i < n && o + 32 <= buf.length; i++) {
      const ckHex = bytesToHex(buf.subarray(o, o + 32));
      o += 32;
      let sc;
      [sc, o] = readCompact(buf, o);
      const sCount = Number(sc);
      let sn116Rao = 0n;
      for (let j = 0; j < sCount && o + 2 <= buf.length; j++) {
        const nu = buf[o] | (buf[o + 1] << 8);
        o += 2;
        let tot, locked, avail;
        [tot, o] = readCompact(buf, o);
        [locked, o] = readCompact(buf, o);
        [avail, o] = readCompact(buf, o);
        void locked;
        void avail;
        if (nu === POLICY_V11.netuid) sn116Rao = tot;
      }
      outRaoByHex.set(ckHex, sn116Rao);
      decoded++;
    }
    return decoded;
  } catch {
    return 0;
  }
}
async function fetchColdkeySn116Stakes(rpcUrl, ckHexList, ttl, fetcher) {
  const unique = [...new Set(ckHexList.filter((h) => typeof h === "string" && /^[0-9a-f]{64}$/.test(h)))];
  const out = /* @__PURE__ */ new Map();
  if (!unique.length) return out;
  const chunkSize = 50;
  const reqs = [];
  for (let i = 0; i < unique.length; i += chunkSize) {
    const slice = unique.slice(i, i + chunkSize);
    const callHex = "0x" + encodeCompactHex(slice.length) + slice.join("") + "01047400";
    reqs.push(
      rpcCall(
        rpcUrl,
        { jsonrpc: "2.0", id: 200 + Math.floor(i / chunkSize), method: "state_call", params: ["StakeInfoRuntimeApi_get_stake_availability_for_coldkeys", callHex] },
        ttl,
        fetcher
      ).catch(() => null)
    );
  }
  const responses = await Promise.all(reqs);
  for (const res of responses) {
    if (res && typeof res.result === "string") {
      decodeStakeAvailabilityHex(res.result, out);
    }
  }
  return out;
}
function computeMinerForfeitedAlpha(crownEarnedAlpha, soldPct) {
  const earned = Math.max(0, Number(crownEarnedAlpha) || 0);
  const sold = Math.max(0, Math.min(100, Number(soldPct) || 0));
  const maxBonus = earned * (POLICY_V11.windowBonusRateBps / 1e4);
  const freePct = POLICY_V11.freeSellBps / 100;
  const cutoffPct = POLICY_V11.zeroBonusSoldBps / 100;
  const retainedRatio = 1 - sold / 100;
  const rateKeepRatio = sold >= cutoffPct ? 0 : sold <= freePct ? 1 : Math.max(0, (cutoffPct - sold) / (cutoffPct - freePct));
  return maxBonus * (1 - retainedRatio * rateKeepRatio);
}
function computeLiveImpliedSoldPct(crownEarnedAlpha, liveStakeAlpha) {
  const earned = Math.max(0, Number(crownEarnedAlpha) || 0);
  const live = Math.max(0, Number(liveStakeAlpha) || 0);
  if (earned <= 0) return 0;
  const shortfall = Math.max(0, earned - live);
  if (shortfall <= 0.05) return 0;
  return Math.min(100, Math.max(0, roundTo((shortfall / earned) * 100, 2)));
}
var DO_INSTANCE_NAME = "sn116-mainnet-v1";
async function readMinerWatermarks(env) {
  if (!env || !env.BURN_LEDGER || typeof env.BURN_LEDGER.idFromName !== "function") return {};
  try {
    const stub = env.BURN_LEDGER.get(env.BURN_LEDGER.idFromName(DO_INSTANCE_NAME));
    const res = await stub.fetch("https://burn-ledger.internal/miner-watermarks");
    if (!res || !res.ok) return {};
    const parsed = await res.json();
    if (parsed && parsed.schema === "carbon.miner_bonus.watermarks.v1" && parsed.miners && typeof parsed.miners === "object") {
      return parsed.miners;
    }
  } catch {
    // Ignore DO read errors so live Finney reads still succeed
  }
  return {};
}
async function persistMinerWatermarks(env, minersByColdkey) {
  if (!env || !env.BURN_LEDGER || typeof env.BURN_LEDGER.idFromName !== "function") return;
  if (!minersByColdkey || Object.keys(minersByColdkey).length === 0) return;
  try {
    const stub = env.BURN_LEDGER.get(env.BURN_LEDGER.idFromName(DO_INSTANCE_NAME));
    await stub.fetch("https://burn-ledger.internal/miner-watermarks", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ miners: minersByColdkey })
    });
  } catch {
    // Best-effort persistence
  }
}
function roundTo(val, digits = 2) {
  const f = 10 ** digits;
  return Math.round((Number(val) || 0) * f) / f;
}
async function rpcCall(rpcUrl, body, ttl, fetcher) {
  const init = {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(7e3)
  };
  if (ttl > 0) init.cf = { cacheTtl: ttl };
  const res = await fetcher(rpcUrl, init);
  if (!res.ok) throw new Error(`rpc_http_${res.status}`);
  return res.json();
}
export async function buildLiveMinerBonusPayload(env = {}, { keeperDoc = null, queryKey = "", challengeByHotkey = null, kingSinceEpochByHotkey = null, fetcher = fetch, nowMs = Date.now() } = {}) {
  const ttl = Math.max(0, Math.min(300, Number(env.CACHE_SECONDS ?? 60) || 0));
  const rpcUrl = env.FINNEY_RPC_URL && String(env.FINNEY_RPC_URL).startsWith("https://") ? String(env.FINNEY_RPC_URL) : DEFAULT_FINNEY_RPC;
  const sink0Data = `${SEL_GET_STAKE}${LOYALTY_SINK0_HEX}${LOYALTY_VAULT_COLDKEY_HEX}${NETUID_116_WORD}`;
  const sink1Data = `${SEL_GET_STAKE}${LOYALTY_SINK1_HEX}${LOYALTY_VAULT_COLDKEY_HEX}${NETUID_116_WORD}`;
  const evmBatch = [
    { jsonrpc: "2.0", id: 1, method: "eth_blockNumber", params: [] },
    { jsonrpc: "2.0", id: 2, method: "eth_call", params: [{ to: LOYALTY_VAULT_ADDRESS, data: SEL_PARKED_STAKE_RAO }, "latest"] },
    { jsonrpc: "2.0", id: 3, method: "eth_call", params: [{ to: STAKING_V2, data: sink0Data }, "latest"] },
    { jsonrpc: "2.0", id: 4, method: "eth_call", params: [{ to: STAKING_V2, data: sink1Data }, "latest"] }
  ];
  const [batchRes, dynRes, metaRes, persistedWatermarks] = await Promise.all([
    rpcCall(rpcUrl, evmBatch, ttl, fetcher).catch(() => null),
    rpcCall(rpcUrl, { jsonrpc: "2.0", id: 10, method: "state_call", params: ["SubnetInfoRuntimeApi_get_dynamic_info", "0x7400"] }, ttl, fetcher).catch(() => null),
    rpcCall(rpcUrl, { jsonrpc: "2.0", id: 11, method: "state_call", params: ["NeuronInfoRuntimeApi_get_neurons_lite", "0x7400"] }, ttl, fetcher).catch(() => null),
    readMinerWatermarks(env)
  ]);
  let snapshotBlock = null;
  let loyaltyVaultAlpha = 0;
  if (Array.isArray(batchRes)) {
    const byId = new Map(batchRes.map((x) => [x.id, x.result]));
    const blk = Number(parseHexBigInt(byId.get(1)));
    if (blk > 0) snapshotBlock = blk;
    const parked = parseHexBigInt(byId.get(2));
    const s0 = parseHexBigInt(byId.get(3));
    const s1 = parseHexBigInt(byId.get(4));
    loyaltyVaultAlpha = Number(parked + s0 + s1) / 1e9;
  }
  const dyn = dynRes && dynRes.result ? decodeDynamicInfo(dynRes.result) : null;
  const neurons = metaRes && metaRes.result ? decodeNeuronsLite(metaRes.result) : [];
  const livePollOk = Boolean(snapshotBlock && (dyn || neurons.length > 0));
  const tempo = dyn && Number(dyn.tempo) > 0 ? Number(dyn.tempo) : 360;
  const currentEpoch = snapshotBlock ? Math.floor(snapshotBlock / tempo) : null;
  const epochsPerDay = 7200 / tempo;
  const alphaOutPerBlock = dyn ? Number(dyn.alphaOutEmission) / 1e9 : 1;
  const epochAlphaOut = alphaOutPerBlock * tempo;
  const epochMinerPoolAlpha = epochAlphaOut * (POLICY_V11.etaoAnchorBps / 1e4);
  const dailyMinerPoolAlpha = epochMinerPoolAlpha * epochsPerDay;
  const dailySlotShareAlpha = dailyMinerPoolAlpha / POLICY_V11.totalSlots;
  const maxDailyBonusCeilingAlpha = dailyMinerPoolAlpha * (POLICY_V11.holdCapBps / 1e4);
  const metagraphColdkeyStakeRao = /* @__PURE__ */ new Map();
  const byHotkeyHex = /* @__PURE__ */ new Map();
  const byColdkeyHex = /* @__PURE__ */ new Map();
  for (const n of neurons) {
    byHotkeyHex.set(n.hkHex, n);
    if (!byColdkeyHex.has(n.ckHex)) byColdkeyHex.set(n.ckHex, []);
    byColdkeyHex.get(n.ckHex).push(n);
    for (const [stakerHex, amt] of n.stakers) {
      metagraphColdkeyStakeRao.set(stakerHex, (metagraphColdkeyStakeRao.get(stakerHex) || 0n) + amt);
    }
  }
  const excludedHex = new Set([...EXCLUDED_COLDKEYS].map(ss58ToPubkeyHex).filter(Boolean));
  const treasuryHex = ss58ToPubkeyHex(TREASURY_VAULT_COLDKEY);
  const qk = String(queryKey || "").trim();
  const qHex = qk ? ss58ToPubkeyHex(qk) : null;
  const stakeQueryHexes = [];
  if (treasuryHex) stakeQueryHexes.push(treasuryHex);
  if (qHex) stakeQueryHexes.push(qHex);
  if (keeperDoc && keeperDoc.minerBonus && Array.isArray(keeperDoc.minerBonus.miners)) {
    for (const row of keeperDoc.minerBonus.miners) {
      const h = row && row.coldkey ? ss58ToPubkeyHex(row.coldkey) : null;
      if (h) stakeQueryHexes.push(h);
    }
  }
  for (const ck of Object.keys(persistedWatermarks || {})) {
    const h = ss58ToPubkeyHex(ck);
    if (h) stakeQueryHexes.push(h);
  }
  for (const n of neurons) {
    if (n.uid !== 0 && n.incentive > 0 && !excludedHex.has(n.ckHex)) {
      stakeQueryHexes.push(n.ckHex);
    }
  }
  const authStakeRaoByHex = livePollOk ? await fetchColdkeySn116Stakes(rpcUrl, stakeQueryHexes, ttl, fetcher) : /* @__PURE__ */ new Map();
  const hasAuthStake = authStakeRaoByHex.size > 0;
  const resolveStakeInfo = (ckHex) => {
    if (!ckHex) return { known: false, alpha: 0 };
    if (hasAuthStake && authStakeRaoByHex.has(ckHex)) {
      return { known: true, alpha: Number(authStakeRaoByHex.get(ckHex) || 0n) / 1e9 };
    }
    if (neurons.length > 0 && (metagraphColdkeyStakeRao.has(ckHex) || byColdkeyHex.has(ckHex))) {
      return { known: true, alpha: Number(metagraphColdkeyStakeRao.get(ckHex) || 0n) / 1e9 };
    }
    return { known: false, alpha: 0 };
  };
  const resolveChallenge = (hotkey, fallbackChallenge) => {
    if (challengeByHotkey && hotkey && typeof challengeByHotkey[hotkey] === "string" && challengeByHotkey[hotkey]) {
      return challengeByHotkey[hotkey];
    }
    return fallbackChallenge || "Subnet 116 Active Crown";
  };
  const treasuryStake = resolveStakeInfo(treasuryHex);
  const treasuryVaultAlpha = treasuryStake.known ? treasuryStake.alpha : 0;
  const miners = [];
  const seenColdkeyHex = /* @__PURE__ */ new Set();
  const watermarkUpdates = {};
  const recordWatermark = (m, startEpoch) => {
    if (!m || !m.coldkey) return;
    watermarkUpdates[m.coldkey] = {
      uid: Number.isSafeInteger(m.uid) ? m.uid : null,
      hotkey: m.hotkey || null,
      challenge: m.challenge || "Subnet 116 Active Crown",
      crownEarnedAlpha: roundTo(Number(m.crownEarnedAlpha) || 0, 2),
      soldPct: roundTo(Number(m.soldPct) || 0, 2),
      firstSeenEpoch: Number.isSafeInteger(startEpoch) && startEpoch > 0 ? startEpoch : null,
      lastSeenEpoch: currentEpoch,
      liveStakeAlpha: roundTo(Number(m.liveStakeAlpha) || 0, 2)
    };
  };
  if (keeperDoc && keeperDoc.minerBonus && Array.isArray(keeperDoc.minerBonus.miners) && keeperDoc.minerBonus.miners.length > 0) {
    for (const row of keeperDoc.minerBonus.miners) {
      if (!row || typeof row !== "object") continue;
      const merged = { ...row };
      const hkHex = ss58ToPubkeyHex(row.hotkey);
      const ckHex = ss58ToPubkeyHex(row.coldkey);
      if (ckHex) seenColdkeyHex.add(ckHex);
      const wm = row.coldkey && persistedWatermarks && persistedWatermarks[row.coldkey] ? persistedWatermarks[row.coldkey] : null;
      if (neurons.length > 0) {
        const ckNeurons = ckHex ? (byColdkeyHex.get(ckHex) || []) : [];
        const bestNeuron = (hkHex && byHotkeyHex.get(hkHex)) || ckNeurons.slice().sort((a, b) => (
          (b.incentive - a.incentive) ||
          (b.emissionRao > a.emissionRao ? 1 : b.emissionRao < a.emissionRao ? -1 : 0) ||
          (a.uid - b.uid)
        ))[0] || null;
        if (bestNeuron) {
          merged.uid = bestNeuron.uid;
          if (!merged.hotkey) merged.hotkey = pubkeyBytesToSs58(bestNeuron.hkBytes);
          merged.incentivePct = roundTo(bestNeuron.incentive / 65535 * 100, 2);
          merged.emissionPerEpochAlpha = roundTo(Number(bestNeuron.emissionRao) / 1e9, 4);
          merged.isCrown = bestNeuron.incentive > 0 || ckNeurons.some((x) => x.incentive > 0);
        } else {
          merged.isCrown = false;
          merged.incentivePct = 0;
          merged.emissionPerEpochAlpha = 0;
        }
      }
      const stakeInfo = resolveStakeInfo(ckHex);
      if (stakeInfo.known) {
        merged.liveStakeAlpha = roundTo(stakeInfo.alpha, 2);
      } else if (neurons.length > 0 && ckHex && !hasAuthStake) {
        merged.liveStakeAlpha = roundTo(Number(metagraphColdkeyStakeRao.get(ckHex) || 0n) / 1e9, 2);
      }
      const earnedBase = Math.max(
        Number(row.crownEarnedAlpha) || 0,
        Number(wm && wm.maxCrownEarnedAlpha) || 0,
        merged.isCrown && stakeInfo.known ? stakeInfo.alpha : 0
      );
      merged.crownEarnedAlpha = roundTo(earnedBase, 2);
      const prevSoldPct = Math.max(Number(row.soldPct) || 0, Number(wm && wm.maxSoldPct) || 0);
      const liveImpliedSoldPct = stakeInfo.known ? computeLiveImpliedSoldPct(earnedBase, stakeInfo.alpha) : 0;
      merged.soldPct = roundTo(Math.min(100, Math.max(prevSoldPct, liveImpliedSoldPct)), 2);
      const startEpoch = Number.isFinite(Number(row.cleanHoldStartEpoch)) && Number(row.cleanHoldStartEpoch) > 0
        ? Number(row.cleanHoldStartEpoch)
        : (wm && Number.isSafeInteger(wm.firstSeenEpoch) ? wm.firstSeenEpoch : null);
      if (merged.soldPct >= 50) {
        merged.epochsCompleted = 0;
        merged.holdDays = 0;
      } else if (currentEpoch !== null && startEpoch !== null && startEpoch > 0) {
        const liveEpochs = Math.max(Number(row.epochsCompleted) || 0, currentEpoch - startEpoch);
        merged.epochsCompleted = liveEpochs;
        merged.holdDays = Math.floor(liveEpochs / epochsPerDay);
      }
      merged.challenge = resolveChallenge(merged.hotkey, merged.challenge);
      if (stakeInfo.known) recordWatermark(merged, startEpoch);
      miners.push(merged);
    }
  } else {
    for (const lot of VERIFIED_CROWN_LOTS) {
      const hkHex = ss58ToPubkeyHex(lot.hotkey);
      const ckHex = ss58ToPubkeyHex(lot.coldkey);
      if (!hkHex || !ckHex) continue;
      seenColdkeyHex.add(ckHex);
      const wm = persistedWatermarks && persistedWatermarks[lot.coldkey] ? persistedWatermarks[lot.coldkey] : null;
      const neuron = byHotkeyHex.get(hkHex) || null;
      const stakeInfo = resolveStakeInfo(ckHex);
      const liveStakeAlpha = stakeInfo.known ? stakeInfo.alpha : lot.verifiedCleanStakeAlpha;
      const baselineAlpha = Math.max(lot.initialCrownAlpha, lot.verifiedCleanStakeAlpha, Number(wm && wm.maxCrownEarnedAlpha) || 0);
      const impliedSold = stakeInfo.known ? computeLiveImpliedSoldPct(baselineAlpha, liveStakeAlpha) : 0;
      const soldPct = roundTo(Math.min(100, Math.max(Number(wm && wm.maxSoldPct) || 0, impliedSold)), 2);
      const epochsCompleted = soldPct >= 50 ? 0 : (currentEpoch !== null ? Math.max(0, currentEpoch - lot.cleanHoldStartEpoch) : 0);
      const holdDays = Math.floor(epochsCompleted / epochsPerDay);
      const crownEarnedAlpha = soldPct === 0 ? roundTo(Math.max(baselineAlpha, liveStakeAlpha), 2) : roundTo(baselineAlpha, 2);
      const emissionPerEpochAlpha = neuron ? Number(neuron.emissionRao) / 1e9 : 0;
      const incentivePct = neuron ? roundTo(neuron.incentive / 65535 * 100, 2) : 0;
      const item = {
        id: lot.id,
        uid: neuron ? neuron.uid : lot.uid,
        hotkey: lot.hotkey,
        coldkey: lot.coldkey,
        challenge: resolveChallenge(lot.hotkey, lot.challenge),
        isCrown: neuron ? neuron.incentive > 0 : true,
        crownEarnedAlpha,
        liveStakeAlpha: roundTo(liveStakeAlpha, 2),
        soldPct,
        epochsCompleted,
        holdDays,
        cleanHoldStartEpoch: lot.cleanHoldStartEpoch,
        incentivePct,
        emissionPerEpochAlpha: roundTo(emissionPerEpochAlpha, 4),
        source: "finney_live_v11_lot"
      };
      if (stakeInfo.known) recordWatermark(item, lot.cleanHoldStartEpoch);
      miners.push(item);
    }
  }
  // Include live active crowns AND previously observed crowns persisted in DO watermarks
  const liveCrownNeuronsByCk = /* @__PURE__ */ new Map();
  for (const n of neurons) {
    if (n.uid === 0 || n.incentive <= 0) continue;
    if (excludedHex.has(n.ckHex) || seenColdkeyHex.has(n.ckHex)) continue;
    const prev = liveCrownNeuronsByCk.get(n.ckHex);
    if (!prev || n.incentive > prev.incentive || (n.incentive === prev.incentive && n.emissionRao > prev.emissionRao)) {
      liveCrownNeuronsByCk.set(n.ckHex, n);
    }
  }
  const extraColdkeys = new Set([...liveCrownNeuronsByCk.keys()]);
  for (const ck of Object.keys(persistedWatermarks || {})) {
    const h = ss58ToPubkeyHex(ck);
    if (h && !excludedHex.has(h) && !seenColdkeyHex.has(h)) extraColdkeys.add(h);
  }
  for (const ckHex of extraColdkeys) {
    seenColdkeyHex.add(ckHex);
    const n = liveCrownNeuronsByCk.get(ckHex) || (byColdkeyHex.get(ckHex) || [])[0] || null;
    const ck = n ? pubkeyBytesToSs58(n.ckBytes) : pubkeyBytesToSs58(hexToBytes(ckHex));
    const wm = persistedWatermarks && persistedWatermarks[ck] ? persistedWatermarks[ck] : null;
    const isCrown = Boolean(liveCrownNeuronsByCk.has(ckHex));
    const hk = n ? pubkeyBytesToSs58(n.hkBytes) : (wm && wm.hotkey ? wm.hotkey : null);
    const uid = n ? n.uid : (wm && Number.isSafeInteger(wm.uid) ? wm.uid : null);
    const stakeInfo = resolveStakeInfo(ckHex);
    const liveStakeAlpha = stakeInfo.known ? stakeInfo.alpha : (n ? Number(n.selfStakeRao || n.totalStakeRao) / 1e9 : (Number(wm && wm.lastLiveStakeAlpha) || 0));
    const earnedAlpha = Math.max(
      Number(wm && wm.maxCrownEarnedAlpha) || 0,
      isCrown ? liveStakeAlpha : 0
    );
    if (earnedAlpha <= 0 && !isCrown) continue;
    const impliedSold = stakeInfo.known ? computeLiveImpliedSoldPct(earnedAlpha, liveStakeAlpha) : 0;
    const soldPct = roundTo(Math.min(100, Math.max(Number(wm && wm.maxSoldPct) || 0, impliedSold)), 2);
    const boardStartEp = kingSinceEpochByHotkey && hk && Number.isSafeInteger(kingSinceEpochByHotkey[hk]) && kingSinceEpochByHotkey[hk] > 0
      ? kingSinceEpochByHotkey[hk]
      : null;
    const wmStartEp = wm && Number.isSafeInteger(wm.firstSeenEpoch) && wm.firstSeenEpoch > 0 ? wm.firstSeenEpoch : null;
    const startCandidates = [wmStartEp, boardStartEp, currentEpoch].filter((x) => Number.isSafeInteger(x) && x > 0);
    const startEpoch = startCandidates.length ? Math.min(...startCandidates) : null;
    const epochsCompleted = soldPct >= 50
      ? 0
      : (currentEpoch !== null && startEpoch !== null && startEpoch > 0 ? Math.max(0, currentEpoch - startEpoch) : 0);
    const holdDays = Math.floor(epochsCompleted / epochsPerDay);
    const item = {
      id: uid !== null ? "uid-" + uid : "ck-" + ck.slice(0, 10),
      uid,
      hotkey: hk,
      coldkey: ck,
      challenge: resolveChallenge(hk, wm && wm.challenge ? wm.challenge : "Subnet 116 Active Crown"),
      isCrown,
      crownEarnedAlpha: roundTo(earnedAlpha, 2),
      liveStakeAlpha: roundTo(liveStakeAlpha, 2),
      soldPct,
      epochsCompleted,
      holdDays,
      cleanHoldStartEpoch: startEpoch,
      incentivePct: n ? roundTo(n.incentive / 65535 * 100, 2) : 0,
      emissionPerEpochAlpha: n ? roundTo(Number(n.emissionRao) / 1e9, 4) : 0,
      source: isCrown ? "finney_live_metagraph" : "finney_live_watermark"
    };
    if (stakeInfo.known || isCrown) recordWatermark(item, startEpoch);
    miners.push(item);
  }
  if (livePollOk && hasAuthStake) {
    await persistMinerWatermarks(env, watermarkUpdates);
  }
  const activeCrowns = miners.filter((m) => m.isCrown);
  let activeDecayedDailyAlpha = 0;
  for (const m of activeCrowns) {
    const kingDailyAlpha = (Number(m.emissionPerEpochAlpha) || 0) * epochsPerDay;
    activeDecayedDailyAlpha += Math.max(0, dailySlotShareAlpha - kingDailyAlpha);
  }
  const activeDailyBonusPoolAlpha = activeCrowns.length > 0 ? Math.min(maxDailyBonusCeilingAlpha, activeDecayedDailyAlpha) : maxDailyBonusCeilingAlpha;
  let keyLookup = null;
  if (qk && qHex && (neurons.length > 0 || hasAuthStake)) {
    const hitHk = byHotkeyHex.get(qHex);
    const hitCk = byColdkeyHex.get(qHex);
    if (hitHk || hitCk && hitCk.length > 0) {
      const ref = hitHk || hitCk[0];
      const ckHex = ref.ckHex;
      const matchedUids = (byColdkeyHex.get(ckHex) || [ref]).map((x) => x.uid);
      const stakeInfo = resolveStakeInfo(ckHex);
      const totalStakeAlpha = stakeInfo.known ? stakeInfo.alpha : Number(ref.selfStakeRao || ref.totalStakeRao) / 1e9;
      keyLookup = {
        query: qk,
        registeredOnSn116: true,
        uid: ref.uid,
        uids: matchedUids,
        hotkey: pubkeyBytesToSs58(ref.hkBytes),
        coldkey: pubkeyBytesToSs58(ref.ckBytes),
        liveStakeAlpha: roundTo(totalStakeAlpha, 4),
        incentivePct: roundTo(ref.incentive / 65535 * 100, 2),
        emissionPerEpochAlpha: roundTo(Number(ref.emissionRao) / 1e9, 4),
        isExcludedProtocolKey: excludedHex.has(ckHex)
      };
    } else if (hasAuthStake && authStakeRaoByHex.has(qHex)) {
      const totalStakeAlpha = Number(authStakeRaoByHex.get(qHex) || 0n) / 1e9;
      keyLookup = {
        query: qk,
        registeredOnSn116: totalStakeAlpha > 0,
        uid: null,
        uids: [],
        hotkey: null,
        coldkey: qk,
        liveStakeAlpha: roundTo(totalStakeAlpha, 4),
        incentivePct: 0,
        emissionPerEpochAlpha: 0,
        isExcludedProtocolKey: excludedHex.has(qHex)
      };
    } else {
      keyLookup = { query: qk, registeredOnSn116: false };
    }
  }
  const freePct = POLICY_V11.freeSellBps / 100;
  const minersAtFullRate = miners.filter((m) => (Number(m.soldPct) || 0) <= freePct).length;
  const keeperForfeited = keeperDoc && keeperDoc.minerBonus && Number.isFinite(Number(keeperDoc.minerBonus.forfeitedTotalAlpha)) ? Number(keeperDoc.minerBonus.forfeitedTotalAlpha) : 0;
  const keeperRowsForfeited = keeperDoc && keeperDoc.minerBonus && Array.isArray(keeperDoc.minerBonus.miners)
    ? keeperDoc.minerBonus.miners.reduce((sum, r) => sum + computeMinerForfeitedAlpha(r && r.crownEarnedAlpha, r && r.soldPct), 0)
    : 0;
  const historicalOffset = Math.max(0, keeperForfeited - keeperRowsForfeited);
  const liveForfeited = miners.reduce((sum, m) => sum + computeMinerForfeitedAlpha(m.crownEarnedAlpha, m.soldPct), 0);
  const forfeitedTotalAlpha = roundTo(Math.max(keeperForfeited, historicalOffset + liveForfeited), 2);
  const policyVersion = keeperDoc && typeof keeperDoc.policy === "string" && keeperDoc.policy ? keeperDoc.policy : POLICY_V11.version;
  const holdMode = keeperDoc && typeof keeperDoc.holdMode === "string" && keeperDoc.holdMode ? keeperDoc.holdMode : POLICY_V11.holdMode;
  return {
    schema: "carbon.miner_bonus.live.v1",
    policy: policyVersion,
    holdMode,
    network: "finney",
    netuid: POLICY_V11.netuid,
    livePollOk,
    updatedAt: new Date(nowMs).toISOString(),
    snapshotBlock,
    currentEpoch,
    tempo,
    emissions: {
      alphaOutPerBlock: roundTo(alphaOutPerBlock, 4),
      epochAlphaOut: roundTo(epochAlphaOut, 2),
      epochMinerPoolAlpha: roundTo(epochMinerPoolAlpha, 2),
      dailyMinerPoolAlpha: roundTo(dailyMinerPoolAlpha, 2),
      dailySlotShareAlpha: roundTo(dailySlotShareAlpha, 2),
      maxDailyBonusCeilingAlpha: roundTo(maxDailyBonusCeilingAlpha, 2),
      activeDailyBonusPoolAlpha: roundTo(activeDailyBonusPoolAlpha, 2)
    },
    vaults: {
      loyaltyVaultColdkey: LOYALTY_VAULT_COLDKEY,
      loyaltyVaultAlpha: roundTo(loyaltyVaultAlpha, 2),
      treasuryVaultColdkey: TREASURY_VAULT_COLDKEY,
      treasuryVaultAlpha: roundTo(treasuryVaultAlpha, 2)
    },
    minerBonus: {
      dailyBonusPoolAlpha: roundTo(activeDailyBonusPoolAlpha, 2),
      maxDailyBonusCeilingAlpha: roundTo(maxDailyBonusCeilingAlpha, 2),
      forfeitedTotalAlpha: roundTo(forfeitedTotalAlpha, 2),
      minersAtFullRate,
      activeCrownCount: activeCrowns.length,
      miners
    },
    keyLookup
  };
}
