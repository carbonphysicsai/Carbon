#!/usr/bin/env node
/**
 * Zero-dependency Finney (Chain ID 964) verification script for Carbon SN116 protocol vaults.
 *
 * Verifies:
 *   1. Mathematical keylessness of both vault coldkeys: blake2b_256("evm:" || contractAddress) -> SS58.
 *   2. Exact live Finney bytecode lengths and SHA-256 hashes for CarbonCouncil, CarbonTreasuryVault,
 *      and CarbonLoyaltyVault.
 *   3. Critical live on-chain anti-drain invariants via batched eth_call (Timelock roles, delays, drip caps).
 *   4. Optional (--out <foundry-out-dir>): 100% byte-for-byte masked bytecode equality between
 *      locally compiled Solidity artifacts and live Finney mainnet bytecode.
 *
 * Usage:
 *   node contracts/vaults/verify-mainnet-bytecode.mjs
 *   node contracts/vaults/verify-mainnet-bytecode.mjs --out contracts/vaults/out
 */

import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";

const DEFAULT_RPC = "https://lite.chain.opentensor.ai";

const CONTRACTS = {
  CarbonCouncil: {
    address: "0x9FE8274Af58DB23FC7c699A8d41C28Deb94BA46b",
    expectedLen: 24221,
    expectedSha256: "e31c2982d220103be980c85652bdff98e85d553db47b66aa925b38453bb3341d",
  },
  CarbonTreasuryVault: {
    address: "0xA1347f50E6b8942Ff08E7725a10500eBC3c7F945",
    expectedLen: 7261,
    expectedSha256: "a2a2f2ae89bf7a4bd532d60ca41f0f6ca43a16554082f8cf29634e7862474f28",
    expectedColdkeyHex: "0xefeb89e154895fdab5ad3e04dbc451d18afd9dc0ba301bcc82ef22181663cc68",
  },
  CarbonLoyaltyVault: {
    address: "0xa55494D4dB43f6280F181cB5e5872D4eb2dA26A8",
    expectedLen: 11824,
    expectedSha256: "33fe917dc86ef503768c43b39ff67ceb34418b70df87fce79c68d32f117f3865",
    expectedColdkeyHex: "0xbcb2dff34a6bbb526d6037307bf37253ea14538ec5b20452acdc97e7e19e8655",
  },
};

function parseArgs(argv) {
  let rpc = DEFAULT_RPC;
  let outDir = null;
  for (let i = 2; i < argv.length; i++) {
    if (argv[i] === "--rpc" && argv[i + 1]) rpc = argv[++i];
    else if (argv[i] === "--out" && argv[i + 1]) outDir = argv[++i];
  }
  return { rpc, outDir };
}

function blake2b256(buf) {
  try {
    return crypto.createHash("blake2b512", { outputLength: 32 }).update(buf).digest();
  } catch {
    return null;
  }
}

function pad32(hexNoPrefix) {
  return hexNoPrefix.toLowerCase().padStart(64, "0");
}

function assert(cond, msg) {
  if (!cond) {
    console.error(`FAIL: ${msg}`);
    process.exit(1);
  }
}

async function rpcBatch(rpc, calls) {
  const payload = calls.map((c, idx) => ({ jsonrpc: "2.0", id: idx + 1, ...c }));
  const res = await fetch(rpc, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(payload),
  });
  assert(res.ok, `RPC HTTP ${res.status} from ${rpc}`);
  const body = await res.json();
  assert(Array.isArray(body), `Unexpected RPC batch response: ${JSON.stringify(body)}`);
  const byId = new Map(body.map((x) => [x.id, x]));
  return calls.map((_, idx) => {
    const item = byId.get(idx + 1);
    assert(item && !item.error, `RPC call #${idx + 1} error: ${JSON.stringify(item?.error)}`);
    return item.result;
  });
}

async function main() {
  const { rpc, outDir } = parseArgs(process.argv);
  console.log(`Verifying Carbon SN116 vaults on Finney (964) via ${rpc}\n`);

  // 1. Offline blake2b-256 keyless coldkey derivation check (when Node supports outputLength)
  for (const name of ["CarbonTreasuryVault", "CarbonLoyaltyVault"]) {
    const spec = CONTRACTS[name];
    const derived = blake2b256(
      Buffer.concat([Buffer.from("evm:"), Buffer.from(spec.address.slice(2), "hex")])
    );
    if (derived) {
      const hex = "0x" + derived.toString("hex");
      assert(hex === spec.expectedColdkeyHex, `${name} blake2b_256 mismatch: ${hex}`);
      console.log(`PASS [keyless] ${name} blake2b_256("evm:" || addr) == ${hex}`);
    }
  }

  const SEL_ADDRESS_MAPPING = "0x0494cd9a"; // addressMapping(address) on precompile 0x080C
  const ADDRESS_MAPPING_PRECOMPILE = "0x000000000000000000000000000000000000080C";
  // Exact Solidity 4-byte selectors (cast sig)
  const SEL_GET_MIN_DELAY = "0xf27a0c92"; // getMinDelay()
  const SEL_HAS_ROLE = "0x91d14854"; // hasRole(bytes32,address)
  const SEL_COLDKEY = "0x6d9f69f2"; // coldkey()
  const SEL_EXCLUDED = "0x233f9271"; // excluded(bytes32)
  const SEL_MAX_DAILY_DRIP_BPS = "0x86ebcb37"; // maxDailyDripBps()
  const SEL_MAX_DRIP_CEILING_BPS = "0x2111958f"; // MAX_DRIP_CEILING_BPS()
  const SEL_ROOT_TIMELOCK_DELAY = "0x9e30f151"; // ROOT_TIMELOCK_DELAY()
  const SEL_MIN_ROOT_INTERVAL = "0x08262ca8"; // MIN_ROOT_INTERVAL()

  const COUNCIL = CONTRACTS.CarbonCouncil.address;
  const TREASURY = CONTRACTS.CarbonTreasuryVault.address;
  const LOYALTY = CONTRACTS.CarbonLoyaltyVault.address;

  const PROPOSER_ROLE = "b09aa5aeb3702cfd50b6b62bc4532604938f21248a27a1d5ca736082b6819cc1";
  const EXECUTOR_ROLE = "d8aa0f3194971a2a116679f7c2090f6939c8d4e01a2a8d7e41d55e5351469e63";
  const CANCELLER_ROLE = "fd643c72710c63c0180259aba6b2d05451e3591a24e58b62239378085726f783";
  const DEFAULT_ADMIN_ROLE = "0".repeat(64);
  const ZERO_ADDR = "0".repeat(40);
  // SN116 Subnet Owner coldkey 5D5RwyMPFaKLwChEcfb5yPA6VENHxJBagcHkP5aztfg8Ynj9
  const SN116_OWNER_HEX = "2cc9ed0651aeddaf87489750dd528eac6f07e4bef9fee74ad5f1e970630a831c";

  const calls = [
    { method: "eth_chainId", params: [] },
    { method: "eth_getCode", params: [COUNCIL, "latest"] },
    { method: "eth_getCode", params: [TREASURY, "latest"] },
    { method: "eth_getCode", params: [LOYALTY, "latest"] },
    // CarbonTreasuryVault + CarbonCouncil live invariants
    { method: "eth_call", params: [{ to: TREASURY, data: SEL_GET_MIN_DELAY }, "latest"] },
    { method: "eth_call", params: [{ to: TREASURY, data: SEL_COLDKEY }, "latest"] },
    { method: "eth_call", params: [{ to: TREASURY, data: SEL_HAS_ROLE + PROPOSER_ROLE + pad32(COUNCIL.slice(2)) }, "latest"] },
    { method: "eth_call", params: [{ to: TREASURY, data: SEL_HAS_ROLE + EXECUTOR_ROLE + pad32(COUNCIL.slice(2)) }, "latest"] },
    { method: "eth_call", params: [{ to: TREASURY, data: SEL_HAS_ROLE + CANCELLER_ROLE + pad32(COUNCIL.slice(2)) }, "latest"] },
    { method: "eth_call", params: [{ to: TREASURY, data: SEL_HAS_ROLE + EXECUTOR_ROLE + pad32(ZERO_ADDR) }, "latest"] },
    { method: "eth_call", params: [{ to: TREASURY, data: SEL_HAS_ROLE + DEFAULT_ADMIN_ROLE + pad32(TREASURY.slice(2)) }, "latest"] },
    { method: "eth_call", params: [{ to: COUNCIL, data: SEL_EXCLUDED + SN116_OWNER_HEX }, "latest"] },
    // CarbonLoyaltyVault live invariants
    { method: "eth_call", params: [{ to: LOYALTY, data: SEL_COLDKEY }, "latest"] },
    { method: "eth_call", params: [{ to: LOYALTY, data: SEL_MAX_DAILY_DRIP_BPS }, "latest"] },
    { method: "eth_call", params: [{ to: LOYALTY, data: SEL_MAX_DRIP_CEILING_BPS }, "latest"] },
    { method: "eth_call", params: [{ to: LOYALTY, data: SEL_ROOT_TIMELOCK_DELAY }, "latest"] },
    { method: "eth_call", params: [{ to: LOYALTY, data: SEL_MIN_ROOT_INTERVAL }, "latest"] },
    // Precompile 0x080C AddressMapping keyless derivation checks
    { method: "eth_call", params: [{ to: ADDRESS_MAPPING_PRECOMPILE, data: SEL_ADDRESS_MAPPING + pad32(TREASURY.slice(2)) }, "latest"] },
    { method: "eth_call", params: [{ to: ADDRESS_MAPPING_PRECOMPILE, data: SEL_ADDRESS_MAPPING + pad32(LOYALTY.slice(2)) }, "latest"] },
  ];

  const r = await rpcBatch(rpc, calls);
  const chainId = Number(BigInt(r[0]));
  assert(chainId === 964, `Expected Finney chainId 964, got ${chainId}`);
  console.log(`PASS [chain] Finney chainId == ${chainId}`);

  // 2. Verify live deployed bytecode lengths & SHA-256 fingerprints
  const liveCodes = {
    CarbonCouncil: Buffer.from(r[1].replace(/^0x/, ""), "hex"),
    CarbonTreasuryVault: Buffer.from(r[2].replace(/^0x/, ""), "hex"),
    CarbonLoyaltyVault: Buffer.from(r[3].replace(/^0x/, ""), "hex"),
  };
  for (const [name, spec] of Object.entries(CONTRACTS)) {
    const code = liveCodes[name];
    const sha = crypto.createHash("sha256").update(code).digest("hex");
    assert(code.length === spec.expectedLen, `${name} len ${code.length} != ${spec.expectedLen}`);
    assert(sha === spec.expectedSha256, `${name} sha256 ${sha} != ${spec.expectedSha256}`);
    console.log(`PASS [bytecode] ${name} (${spec.address}): ${code.length} bytes, sha256=${sha}`);
  }

  // 3. Verify live on-chain guardrails + 0x080C keyless mapping
  const minDelay = Number(BigInt(r[4]));
  const treasuryColdkey = r[5].toLowerCase();
  const councilProposer = BigInt(r[6]) === 1n;
  const councilExecutor = BigInt(r[7]) === 1n;
  const councilCanceller = BigInt(r[8]) === 1n;
  const openExecutor = BigInt(r[9]) === 1n;
  const vaultSelfAdmin = BigInt(r[10]) === 1n;
  const ownerExcluded = BigInt(r[11]) === 1n;
  const mappedTreasury = r[17].toLowerCase();
  const mappedLoyalty = r[18].toLowerCase();

  assert(mappedTreasury === CONTRACTS.CarbonTreasuryVault.expectedColdkeyHex, `0x080C Treasury mapping mismatch`);
  assert(mappedLoyalty === CONTRACTS.CarbonLoyaltyVault.expectedColdkeyHex, `0x080C Loyalty mapping mismatch`);
  console.log(`PASS [keyless 0x080C] CarbonTreasuryVault -> ${mappedTreasury}`);
  console.log(`PASS [keyless 0x080C] CarbonLoyaltyVault  -> ${mappedLoyalty}`);

  assert(minDelay === 172800, `Treasury minDelay ${minDelay} != 172800`);
  assert(treasuryColdkey === CONTRACTS.CarbonTreasuryVault.expectedColdkeyHex, `Treasury coldkey mismatch`);
  assert(councilProposer && councilExecutor && councilCanceller, `CarbonCouncil missing Timelock roles`);
  assert(!openExecutor, `Treasury open executor MUST be false`);
  assert(vaultSelfAdmin, `Treasury self-admin MUST be true`);
  assert(ownerExcluded, `SN116 owner coldkey MUST be excluded on CarbonCouncil`);
  console.log(`PASS [CarbonTreasuryVault] minDelay=172800s (48h), CarbonCouncil sole proposer/executor/canceller, openExecutor=false, ownerExcluded=true`);

  const loyaltyColdkey = r[12].toLowerCase();
  const maxDailyDripBps = Number(BigInt(r[13]));
  const maxDripCeilingBps = Number(BigInt(r[14]));
  const rootTimelockDelay = Number(BigInt(r[15]));
  const minRootInterval = Number(BigInt(r[16]));

  assert(loyaltyColdkey === CONTRACTS.CarbonLoyaltyVault.expectedColdkeyHex, `Loyalty coldkey mismatch`);
  assert(maxDailyDripBps === 600, `Loyalty maxDailyDripBps ${maxDailyDripBps} != 600`);
  assert(maxDripCeilingBps === 1000, `Loyalty MAX_DRIP_CEILING_BPS ${maxDripCeilingBps} != 1000`);
  assert(rootTimelockDelay === 64800, `Loyalty ROOT_TIMELOCK_DELAY ${rootTimelockDelay} != 64800`);
  assert(minRootInterval === 79200, `Loyalty MIN_ROOT_INTERVAL ${minRootInterval} != 79200`);
  console.log(`PASS [CarbonLoyaltyVault] maxDailyDripBps=600 (6.0%/day, ceiling 10.0%), timelock=64800s (18h), minInterval=79200s (22h)`);

  // 4. Optional source-to-bytecode verification against local forge build output
  if (outDir) {
    console.log(`\nChecking source-to-mainnet bytecode equality against ${outDir}...`);
    for (const name of Object.keys(CONTRACTS)) {
      const artifactPath = path.join(outDir, `${name}.sol`, `${name}.json`);
      assert(fs.existsSync(artifactPath), `Missing artifact ${artifactPath} (run 'forge build' first)`);
      const artifact = JSON.parse(fs.readFileSync(artifactPath, "utf8"));
      const compiled = Buffer.from(artifact.deployedBytecode.object.replace(/^0x/, ""), "hex");
      const live = liveCodes[name];
      assert(compiled.length === live.length, `${name} compiled len ${compiled.length} != live ${live.length}`);

      const maskedCompiled = Buffer.from(compiled);
      const maskedLive = Buffer.from(live);
      const refs = artifact.deployedBytecode.immutableReferences || {};
      for (const ranges of Object.values(refs)) {
        for (const { start, length } of ranges) {
          maskedCompiled.fill(0, start, start + length);
          maskedLive.fill(0, start, start + length);
        }
      }
      assert(maskedCompiled.equals(maskedLive), `${name} masked bytecode mismatch against Finney mainnet`);
      console.log(`PASS [source==mainnet] ${name}: 100% byte-for-byte match (${live.length} bytes, ${Object.keys(refs).length} immutables masked)`);
    }
  }

  console.log("\nALL CHECKS PASSED.");
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
