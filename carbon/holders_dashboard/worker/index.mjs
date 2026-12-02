// carbon-holders Worker (`holders.carbonphysics.ai`).
//
// Serves:
//  1. `/api/metrics.json` — public CORS-enabled JSON telemetry endpoint for Taostats & external indexers
//     (live/modeled 90-day holder APR, short-term base APY/APR, Loyalty Vault on-chain & modeled balance,
//     Ignition Pool pot & countdown, and qualified holder count/float).
//  2. `/data/loyalty.json` — optional edge-cached proxy to `LOYALTY_JSON_URL` when the keeper feed is live.
//  3. Standalone Holdernomics static site built by `python -m carbon.holders_dashboard.build --out <dir>`.

const SECURITY_HEADERS = {
  "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer",
  "X-Frame-Options": "DENY",
  "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
};

const CORS_API_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
  "Access-Control-Allow-Headers": "Accept, Content-Type",
};

// Deployed Finney Mainnet (`chainId = 964`, `netuid = 116`) CarbonLoyaltyVault pins
const DEFAULT_FINNEY_RPC = "https://lite.chain.opentensor.ai";
const STAKING_V2 = "0x0000000000000000000000000000000000000805";
const LOYALTY_VAULT_ADDRESS = "0xa55494D4dB43f6280F181cB5e5872D4eb2dA26A8";
const LOYALTY_VAULT_COLDKEY_SS58 = "5GL7zk9X9896u8ybV3qUtsVRMhBtTUChKyUtNJYfzsnqeXYz";
const LOYALTY_VAULT_COLDKEY_HEX = "bcb2dff34a6bbb526d6037307bf37253ea14538ec5b20452acdc97e7e19e8655";
const LOYALTY_PARKING_HOTKEY_SS58 = "5G1kKmyK8LALwqVTSHzQNQBzYtTXjfXwF48ZYZk5v2YZvKuo";
const LOYALTY_SINK0_HEX = "596dfddc60367931333e100f84149a466018f18997569d9ccf2f1f969055e45e";
const LOYALTY_SINK1_HEX = "dca0d5426fdbdc490aa9358b92be3946371f8c84948efc8757f87185cb614000";
const NETUID_116_WORD = "0000000000000000000000000000000000000000000000000000000000000074";

const SEL_PARKED_STAKE_RAO = "0x5629f30e";
const SEL_FREE_RESERVOIR_RAO = "0x1d810308";
const SEL_ACTIVE_EPOCH = "0x9f6b4a3b";
const SEL_GET_STAKE = "0xe3b598fa";

// Baseline protocol & archive-verified holder constants (synced with `HOLDERNOMICS_CONFIG` in `holders.js`)
const PROTOCOL_DEFAULTS = {
  chainId: 964,
  netuid: 116,
  snapshotBlockFallback: 9632837,
  baseDailyPer1kAlpha: 3.20,
  tier2VaultDripBps: 400, // 4.0%/day uncapped participation
  tier2MaxAgeMultiplier: 1.5, // 1.0x at Day 90 -> 1.5x at Day 180
  vaultCircuitBreakerMaxDripBps: 600, // 6.0%/day immutable contract ceiling
  modeledLaunchReservoirAlpha: 18420.0,
  ignitionMaxPotAlpha: 30000.0,
  ignitionReservoirShareBps: 5000,
  ignitionEntryWindowDays: 30,
  ignitionHoldDays: 90,
  ignitionStreamDays: 90,
  ignitionGasDustBufferAlpha: 10,
  ignitionEntryCloseUtcIso: "2027-01-01T00:00:00Z",
  qualifiedHolderCount: 124,
  spotHolderCount: 101,
  bitstarterHolderCount: 24,
  qualifiedFloatAlpha: 246995.70,
  spotQualifiedFloatAlpha: 135884.59,
  bitstarterFloatAlpha: 111111.11,
  matured90DayFloatAlpha: 111111.11,
  minPrincipalAlpha: 50,
};

function withHeaders(response, extra = {}) {
  const out = new Response(response.body, response);
  for (const [k, v] of Object.entries({ ...SECURITY_HEADERS, ...extra })) {
    out.headers.set(k, v);
  }
  return out;
}

function roundTo(val, digits = 2) {
  const f = 10 ** digits;
  return Math.round((Number(val) || 0) * f) / f;
}

function parseHexBigInt(hex) {
  if (typeof hex !== "string" || !hex.startsWith("0x") || hex.length <= 2) return 0n;
  try {
    return BigInt(hex);
  } catch (_) {
    return 0n;
  }
}

async function readOnChainVaultTelemetry(rpcUrl, ttl) {
  const sink0Data = `${SEL_GET_STAKE}${LOYALTY_SINK0_HEX}${LOYALTY_VAULT_COLDKEY_HEX}${NETUID_116_WORD}`;
  const sink1Data = `${SEL_GET_STAKE}${LOYALTY_SINK1_HEX}${LOYALTY_VAULT_COLDKEY_HEX}${NETUID_116_WORD}`;
  const batch = [
    { jsonrpc: "2.0", id: 1, method: "eth_blockNumber", params: [] },
    { jsonrpc: "2.0", id: 2, method: "eth_call", params: [{ to: LOYALTY_VAULT_ADDRESS, data: SEL_PARKED_STAKE_RAO }, "latest"] },
    { jsonrpc: "2.0", id: 3, method: "eth_call", params: [{ to: LOYALTY_VAULT_ADDRESS, data: SEL_FREE_RESERVOIR_RAO }, "latest"] },
    { jsonrpc: "2.0", id: 4, method: "eth_call", params: [{ to: LOYALTY_VAULT_ADDRESS, data: SEL_ACTIVE_EPOCH }, "latest"] },
    { jsonrpc: "2.0", id: 5, method: "eth_call", params: [{ to: STAKING_V2, data: sink0Data }, "latest"] },
    { jsonrpc: "2.0", id: 6, method: "eth_call", params: [{ to: STAKING_V2, data: sink1Data }, "latest"] },
  ];

  const init = {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(batch),
    signal: AbortSignal.timeout(4000),
  };
  if (ttl > 0) {
    init.cf = { cacheTtl: ttl };
  }

  const res = await fetch(rpcUrl, init);
  if (!res.ok) throw new Error(`rpc_http_${res.status}`);
  const items = await res.json();
  if (!Array.isArray(items)) throw new Error("rpc_malformed_batch");

  const byId = new Map(items.map((x) => [x.id, x.result]));
  const blockNumber = Number(parseHexBigInt(byId.get(1)));
  const parkedRao = parseHexBigInt(byId.get(2));
  const freeResRao = parseHexBigInt(byId.get(3));
  const activeEpoch = Number(parseHexBigInt(byId.get(4)));
  const sink0Rao = parseHexBigInt(byId.get(5));
  const sink1Rao = parseHexBigInt(byId.get(6));
  const unparkedSinkRao = sink0Rao + sink1Rao;
  const totalOnChainRao = parkedRao + unparkedSinkRao;
  const totalFreeWithUnparkedRao = freeResRao + unparkedSinkRao;

  return {
    blockNumber: blockNumber > 0 ? blockNumber : null,
    activeEpoch,
    onChainParkedAlpha: Number(parkedRao) / 1e9,
    onChainUnparkedSinkAlpha: Number(unparkedSinkRao) / 1e9,
    onChainBalanceAlpha: Number(totalOnChainRao) / 1e9,
    onChainFreeReservoirAlpha: Number(totalFreeWithUnparkedRao) / 1e9,
  };
}

async function fetchLiveKeeperJson(env, ttl) {
  if (!env || !env.LOYALTY_JSON_URL || !String(env.LOYALTY_JSON_URL).startsWith("https://")) {
    return null;
  }
  try {
    const init = { signal: AbortSignal.timeout(6000) };
    if (ttl > 0) init.cf = { cacheTtl: ttl, cacheEverything: true };
    const upstream = await fetch(env.LOYALTY_JSON_URL, init);
    if (!upstream.ok) return null;
    const doc = await upstream.json();
    return doc && doc.schema === "carbon.loyalty.dashboard.v2" ? doc : null;
  } catch (_) {
    return null;
  }
}

export async function buildMetricsPayload(env = {}, nowMs = Date.now()) {
  const ttl = Math.max(0, Math.min(300, Number(env.CACHE_SECONDS ?? 60) || 0));
  const rpcUrl = env.FINNEY_RPC_URL && String(env.FINNEY_RPC_URL).startsWith("https://")
    ? String(env.FINNEY_RPC_URL)
    : DEFAULT_FINNEY_RPC;

  const [keeperDoc, chainVault] = await Promise.all([
    fetchLiveKeeperJson(env, ttl),
    readOnChainVaultTelemetry(rpcUrl, ttl).catch(() => null),
  ]);

  const snapshotBlock =
    (keeperDoc && Number(keeperDoc.snapshotBlock)) ||
    (chainVault && chainVault.blockNumber) ||
    PROTOCOL_DEFAULTS.snapshotBlockFallback;

  const qualifiedHolders =
    (keeperDoc && keeperDoc.summary && Number(keeperDoc.summary.eligibleHolders)) ||
    PROTOCOL_DEFAULTS.qualifiedHolderCount;
  const qualifiedFloatAlpha =
    (keeperDoc && keeperDoc.summary && Number(keeperDoc.summary.totalEligiblePrincipalAlpha)) ||
    PROTOCOL_DEFAULTS.qualifiedFloatAlpha;
  const maturedFloatAlpha =
    (keeperDoc && keeperDoc.summary && Number(keeperDoc.summary.totalMaturedPrincipalAlpha)) ||
    PROTOCOL_DEFAULTS.matured90DayFloatAlpha;

  const onChainBalanceAlpha = chainVault
    ? chainVault.onChainBalanceAlpha
    : keeperDoc && keeperDoc.vault
      ? Number(keeperDoc.vault.parkedAlpha) || 0
      : 0;
  const onChainFreeAlpha = chainVault
    ? chainVault.onChainFreeReservoirAlpha
    : keeperDoc && keeperDoc.vault
      ? Number(keeperDoc.vault.freeReservoirAlpha) || 0
      : 0;
  const activeEpoch = chainVault
    ? chainVault.activeEpoch
    : keeperDoc && keeperDoc.vault
      ? Number(keeperDoc.vault.activeEpoch) || 0
      : 0;

  // Use live reservoir once Stage A/B vault balance surpasses the launch model baseline or Epoch >= 1 is active
  const isLiveReservoir = activeEpoch > 0 || onChainFreeAlpha >= PROTOCOL_DEFAULTS.modeledLaunchReservoirAlpha;
  const effectiveReservoirAlpha = isLiveReservoir
    ? onChainFreeAlpha
    : Math.max(onChainFreeAlpha, PROTOCOL_DEFAULTS.modeledLaunchReservoirAlpha);
  const rateBasis = activeEpoch > 0 ? "realized_onchain" : isLiveReservoir ? "live_reservoir_modeled" : "modeled_launch";

  // Pure uncapped 4.0%/day participation math (matching `loyalty-engine.mjs` & `holders.js`)
  const baseDailyPer1k = PROTOCOL_DEFAULTS.baseDailyPer1kAlpha;
  const baseDailyRate = baseDailyPer1k / 1000;
  const shortTermBaseAprPct = baseDailyRate * 365 * 100;
  const shortTermBaseApyPct = (Math.pow(1 + baseDailyRate, 365) - 1) * 100;

  const dailyTier2PoolAlpha = effectiveReservoirAlpha * (PROTOCOL_DEFAULTS.tier2VaultDripBps / 10000);
  const safeMaturedFloat = Math.max(1, maturedFloatAlpha);
  const loyalty1xPer1k = (dailyTier2PoolAlpha / safeMaturedFloat) * 1000;
  const loyaltyMaxPer1k = loyalty1xPer1k * PROTOCOL_DEFAULTS.tier2MaxAgeMultiplier;
  const totalHolder1xPer1k = baseDailyPer1k + loyalty1xPer1k;
  const totalHolderMaxPer1k = baseDailyPer1k + loyaltyMaxPer1k;

  const holder90DayAprPct = (totalHolder1xPer1k / 1000) * 365 * 100;
  const holder180DayMaxAprPct = (totalHolderMaxPer1k / 1000) * 365 * 100;
  const holder90DayApyPct = (Math.pow(1 + totalHolder1xPer1k / 1000, 365) - 1) * 100;
  const holderMultiplierVsBase = totalHolderMaxPer1k / baseDailyPer1k;

  // Ignition Pool pot & countdown
  let closesAtMs = Date.parse(PROTOCOL_DEFAULTS.ignitionEntryCloseUtcIso);
  if (keeperDoc && keeperDoc.snapshotBlock && keeperDoc.ignitionPool && keeperDoc.ignitionPool.entryCutoffBlock) {
    const remBlocks = Number(keeperDoc.ignitionPool.entryCutoffBlock) - Number(keeperDoc.snapshotBlock);
    closesAtMs = nowMs + remBlocks * 12000;
  } else {
    const maxWindowMs = nowMs + PROTOCOL_DEFAULTS.ignitionEntryWindowDays * 86400000;
    closesAtMs = Math.min(closesAtMs, maxWindowMs);
  }
  const secondsRemaining = Math.max(0, Math.floor((closesAtMs - nowMs) / 1000));
  const lockedPotAlpha =
    keeperDoc && keeperDoc.ignitionPool && keeperDoc.ignitionPool.lockedPotAlpha !== null
      ? Number(keeperDoc.ignitionPool.lockedPotAlpha)
      : null;
  const ignitionPotAlpha =
    lockedPotAlpha !== null
      ? lockedPotAlpha
      : Math.min(
          PROTOCOL_DEFAULTS.ignitionMaxPotAlpha,
          Math.max(PROTOCOL_DEFAULTS.ignitionMaxPotAlpha, onChainFreeAlpha * 0.5)
        );

  return {
    schema: "carbon.holdernomics.metrics.v1",
    updatedAt: new Date(nowMs).toISOString(),
    network: "finney",
    chainId: PROTOCOL_DEFAULTS.chainId,
    netuid: PROTOCOL_DEFAULTS.netuid,
    snapshotBlock,

    // Top-level summary fields for direct indexer / Taostats ingestion
    rateBasis,
    apr90DayHolderPct: roundTo(holder90DayAprPct, 2),
    apr180DayHolderMaxPct: roundTo(holder180DayMaxAprPct, 2),
    apy90DayHolderPct: roundTo(holder90DayApyPct, 2),
    aprShortTermBasePct: roundTo(shortTermBaseAprPct, 2),
    apyShortTermBasePct: roundTo(shortTermBaseApyPct, 2),
    loyaltyVaultBalanceAlpha: roundTo(onChainBalanceAlpha, 4),
    loyaltyVaultModelReservoirAlpha: roundTo(effectiveReservoirAlpha, 2),
    ignitionPoolMaxPotAlpha: PROTOCOL_DEFAULTS.ignitionMaxPotAlpha,
    ignitionPoolPotAlpha: roundTo(ignitionPotAlpha, 2),
    ignitionClosesAtUtc: new Date(closesAtMs).toISOString(),
    ignitionSecondsRemaining: secondsRemaining,
    qualifiedHolderCount: qualifiedHolders,
    qualifiedFloatAlpha: roundTo(qualifiedFloatAlpha, 2),

    // Detailed structured breakdown
    rates: {
      basis: rateBasis,
      shortTermBaseDailyPer1kAlpha: roundTo(baseDailyPer1k, 2),
      shortTermBaseAprPct: roundTo(shortTermBaseAprPct, 2),
      shortTermBaseApyPct: roundTo(shortTermBaseApyPct, 2),
      loyalty90Day1xDailyPer1kAlpha: roundTo(loyalty1xPer1k, 2),
      loyalty180DayMaxDailyPer1kAlpha: roundTo(loyaltyMaxPer1k, 2),
      holder90DayTotal1xDailyPer1kAlpha: roundTo(totalHolder1xPer1k, 2),
      holder180DayTotalMaxDailyPer1kAlpha: roundTo(totalHolderMaxPer1k, 2),
      holder90DayAprPct: roundTo(holder90DayAprPct, 2),
      holder180DayMaxAprPct: roundTo(holder180DayMaxAprPct, 2),
      holderMultiplierVsBase: roundTo(holderMultiplierVsBase, 2),
      tier2VaultDripBps: PROTOCOL_DEFAULTS.tier2VaultDripBps,
      tier2PrincipalCapBps: null,
      vaultCircuitBreakerMaxDripBps: PROTOCOL_DEFAULTS.vaultCircuitBreakerMaxDripBps,
    },
    loyaltyVault: {
      address: LOYALTY_VAULT_ADDRESS,
      coldkeySs58: LOYALTY_VAULT_COLDKEY_SS58,
      parkingHotkeySs58: LOYALTY_PARKING_HOTKEY_SS58,
      sinkUids: [250, 251],
      activeEpoch,
      onChainBalanceAlpha: roundTo(onChainBalanceAlpha, 4),
      onChainParkedAlpha: roundTo(chainVault ? chainVault.onChainParkedAlpha : onChainBalanceAlpha, 4),
      onChainUnparkedSinkAlpha: roundTo(chainVault ? chainVault.onChainUnparkedSinkAlpha : 0, 4),
      onChainFreeReservoirAlpha: roundTo(onChainFreeAlpha, 4),
      effectiveReservoirAlpha: roundTo(effectiveReservoirAlpha, 2),
      overflowShareBps: 10000,
      burnPct: 0,
    },
    ignitionPool: {
      name: "The Ignition Pool",
      status: lockedPotAlpha !== null ? "locked" : secondsRemaining > 0 ? "entry_open" : "entry_closed",
      maxPotAlpha: PROTOCOL_DEFAULTS.ignitionMaxPotAlpha,
      reservoirShareBps: PROTOCOL_DEFAULTS.ignitionReservoirShareBps,
      lockedPotAlpha,
      targetPotAlpha: roundTo(ignitionPotAlpha, 2),
      entryWindowDays: PROTOCOL_DEFAULTS.ignitionEntryWindowDays,
      holdDurationDays: PROTOCOL_DEFAULTS.ignitionHoldDays,
      streamDurationDays: PROTOCOL_DEFAULTS.ignitionStreamDays,
      gasDustBufferAlpha: PROTOCOL_DEFAULTS.ignitionGasDustBufferAlpha,
      spotOnly: true,
      closesAtUtc: new Date(closesAtMs).toISOString(),
      secondsRemaining,
    },
    holders: {
      qualifiedHolderCount: qualifiedHolders,
      spotHolderCount: PROTOCOL_DEFAULTS.spotHolderCount,
      bitstarterHolderCount: PROTOCOL_DEFAULTS.bitstarterHolderCount,
      qualifiedFloatAlpha: roundTo(qualifiedFloatAlpha, 2),
      spotQualifiedFloatAlpha: PROTOCOL_DEFAULTS.spotQualifiedFloatAlpha,
      bitstarterFloatAlpha: PROTOCOL_DEFAULTS.bitstarterFloatAlpha,
      matured90DayFloatAlpha: roundTo(maturedFloatAlpha, 2),
      minPrincipalAlpha: PROTOCOL_DEFAULTS.minPrincipalAlpha,
    },
  };
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (url.pathname === "/api/metrics.json") {
      if (request.method === "OPTIONS") {
        return withHeaders(new Response(null, { status: 204 }), CORS_API_HEADERS);
      }
      if (request.method !== "GET" && request.method !== "HEAD") {
        return withHeaders(new Response("Method Not Allowed\n", { status: 405 }), CORS_API_HEADERS);
      }
      const ttl = Math.max(0, Math.min(300, Number(env.CACHE_SECONDS ?? 60) || 0));
      const payload = await buildMetricsPayload(env);
      const body = request.method === "HEAD" ? null : JSON.stringify(payload, null, 2) + "\n";
      return withHeaders(
        new Response(body, {
          status: 200,
          headers: { "Content-Type": "application/json; charset=utf-8" },
        }),
        {
          ...CORS_API_HEADERS,
          "Cache-Control": ttl ? `public, max-age=${ttl}` : "no-store",
        }
      );
    }

    if (request.method !== "GET" && request.method !== "HEAD") {
      return withHeaders(new Response("Method Not Allowed\n", { status: 405 }));
    }

    if (url.pathname === "/data/loyalty.json") {
      const ttl = Math.max(0, Math.min(300, Number(env.CACHE_SECONDS ?? 60) || 0));
      const doc = await fetchLiveKeeperJson(env, ttl);
      if (doc) {
        return withHeaders(
          new Response(request.method === "HEAD" ? null : JSON.stringify(doc) + "\n", {
            status: 200,
            headers: { "Content-Type": "application/json; charset=utf-8" },
          }),
          { "Cache-Control": ttl ? `public, max-age=${ttl}` : "no-store" }
        );
      }
    }

    const res = await env.ASSETS.fetch(request);
    return withHeaders(res);
  },
};
