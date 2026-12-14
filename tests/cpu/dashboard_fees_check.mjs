// Offline Node harness for carbon/dashboard/worker/fees.mjs and miner_bonus.mjs,
// driven by tests/cpu/test_dashboard_worker.py.
import fs from "node:fs";

const spec = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const fees = await import(new URL("../../carbon/dashboard/worker/fees.mjs", import.meta.url));
const minerBonus = await import(new URL("../../carbon/dashboard/worker/miner_bonus.mjs", import.meta.url));

// Disable real network WebSockets in offline CPU tests so chain fallback settles immediately on seed/DO state.
globalThis.WebSocket = undefined;

if (spec.mode === "ledger") {
  const store = new Map(Object.entries(spec.storage || {}));
  const keysRead = [];
  const keysWritten = [];
  const storage = {
    async get(k) { keysRead.push(k); return store.get(k); },
    async put(k, v) { keysWritten.push(k); store.set(k, v); },
    async setAlarm() {},
  };
  const ledger = new fees.Sn116BurnLedger({storage}, spec.env || {});
  const res = await ledger.fetch(new Request("https://burn-ledger.internal/state"));
  const state = await res.json();
  process.stdout.write(JSON.stringify({
    keysRead,
    keysWritten,
    storageAfter: Object.fromEntries(store),
    state,
  }));
} else if (spec.mode === "door_fallback") {
  const store = new Map();
  const burnLedger = spec.burnLedgerState ? {
    idFromName: name => ({name}),
    get: () => ({
      async fetch() {
        return new Response(JSON.stringify(spec.burnLedgerState), {
          status: 200,
          headers: {"Content-Type": "application/json"},
        });
      },
    }),
  } : undefined;
  const env = {...(spec.env || {})};
  if (burnLedger) env.BURN_LEDGER = burnLedger;
  const fetcher = async url => {
    if (spec.responses && url in spec.responses) {
      const r = spec.responses[url];
      if (r.throw) throw new Error("unreachable");
      return new Response(r.body ?? "", {status: r.status ?? 200});
    }
    return new Response("not found", {status: 404});
  };
  const results = {};
  for (const item of spec.items) {
    results[item.name] = await fees.doorFeesWithFallback(item.feedUrl, fetcher, {"User-Agent": "carbon-dashboard/test"}, 60, env);
  }
  process.stdout.write(JSON.stringify(results));
} else if (spec.mode === "live_fees") {
  const burnLedger = spec.burnLedgerState ? {
    idFromName: name => ({name}),
    get: () => ({
      async fetch() {
        return new Response(JSON.stringify(spec.burnLedgerState), {
          status: 200,
          headers: {"Content-Type": "application/json"},
        });
      },
    }),
  } : undefined;
  const env = {...(spec.env || {})};
  if (burnLedger) env.BURN_LEDGER = burnLedger;
  const site = {feeds: new Map(spec.feeds)};
  const fetcher = async url => {
    if (spec.responses && url in spec.responses) {
      const r = spec.responses[url];
      if (r.throw) throw new Error("unreachable");
      return new Response(r.body ?? "", {status: r.status ?? 200});
    }
    return new Response(JSON.stringify({refused: "not_found"}), {status: 404});
  };
  const payload = await fees.liveFees(site, fetcher, {"User-Agent": "carbon-dashboard/test"}, 60, env);
  process.stdout.write(JSON.stringify(payload));
} else if (spec.mode === "miner_bonus") {
  const fetcher = async (url, init) => {
    if (spec.rpcResponses && url in spec.rpcResponses) {
      const rpc = spec.rpcResponses[url];
      const body = init && init.body ? JSON.parse(init.body) : null;
      if (Array.isArray(body)) {
        return new Response(JSON.stringify(rpc.batch || []), {status: 200, headers: {"Content-Type": "application/json"}});
      }
      const method = body && Array.isArray(body.params) ? body.params[0] : "";
      if (method && method in rpc) {
        return new Response(JSON.stringify(rpc[method]), {status: 200, headers: {"Content-Type": "application/json"}});
      }
    }
    return new Response("down", {status: 502});
  };
  const payload = await minerBonus.buildLiveMinerBonusPayload(spec.env || {}, {
    keeperDoc: spec.keeperDoc || null,
    queryKey: spec.queryKey || "",
    fetcher,
    nowMs: spec.nowMs || 1_800_000_000_000,
  });
  process.stdout.write(JSON.stringify(payload));
} else if (spec.mode === "miner_bonus_phases") {
  const store = new Map(Object.entries(spec.storage || {}));
  const storage = {
    async get(k) { return store.get(k); },
    async put(k, v) { store.set(k, v); },
    async setAlarm() {},
  };
  const ledger = new fees.Sn116BurnLedger({storage}, {});
  const env = {
    ...(spec.env || {}),
    BURN_LEDGER: {
      idFromName: name => ({name}),
      get: () => ({ fetch: (reqOrUrl, init) => ledger.fetch(reqOrUrl instanceof Request ? reqOrUrl : new Request(reqOrUrl, init)) }),
    },
  };
  const results = [];
  for (const phase of spec.phases) {
    const fetcher = async (url, init) => {
      if (phase.rpcResponses && url in phase.rpcResponses) {
        const rpc = phase.rpcResponses[url];
        const body = init && init.body ? JSON.parse(init.body) : null;
        if (Array.isArray(body)) {
          return new Response(JSON.stringify(rpc.batch || []), {status: 200, headers: {"Content-Type": "application/json"}});
        }
        const method = body && Array.isArray(body.params) ? body.params[0] : "";
        if (method && method in rpc) {
          return new Response(JSON.stringify(rpc[method]), {status: 200, headers: {"Content-Type": "application/json"}});
        }
      }
      return new Response("down", {status: 502});
    };
    results.push(await minerBonus.buildLiveMinerBonusPayload(env, {
      keeperDoc: phase.keeperDoc ?? spec.keeperDoc ?? null,
      queryKey: phase.queryKey || "",
      challengeByHotkey: phase.challengeByHotkey || null,
      kingSinceEpochByHotkey: phase.kingSinceEpochByHotkey || null,
      fetcher,
      nowMs: phase.nowMs || 1_800_000_000_000,
    }));
  }
  process.stdout.write(JSON.stringify({results, storageAfter: Object.fromEntries(store)}));
} else if (spec.mode === "web_v3") {
  const {createRequire} = await import("node:module");
  const require = createRequire(import.meta.url);
  const D = require("../../carbon/dashboard/web/dashboard.js");
  D.setNames({names: spec.names});
  const now = spec.now || 1800000000;
  const home = D.homePage(spec.index, spec.boards, {now, net: "mainnet"});
  const homeActuator = D.homePage(spec.index, spec.boards, {now, net: "mainnet", sys: "actuator"});
  const mine = D.minePage();
  const netTabHrefs = [];
  const collectSysTabs = tree => {
    const out = [];
    D.walk(tree, n => {
      if (n.tag === "a" && /^#\/(cooling|actuator)$/.test(n.attrs.href || "") && String(n.attrs.class || "").includes("sys-tab")) {
        out.push([n.attrs.href, n.attrs["aria-current"] || null, D.textOf(n).trim()]);
      }
    });
    return out;
  };
  const collectCardTitles = tree => {
    const out = [];
    D.walk(tree, node => { if (node.tag === "h3") out.push(D.textOf(node).trim()); });
    return out;
  };
  D.walk(home, n => {
    if (n.tag === "a" && /^#\/(mainnet|testnet)$/.test(n.attrs.href || "")) netTabHrefs.push(n.attrs.href);
  });
  const sampleSlug = "cowos-pinfin-jet-coldplate-1.0--no-class";
  const sampleBoard = spec.boards[sampleSlug];
  const fullSample = sampleBoard ? Object.assign({eligible_leaderboard: {label: "Ladder", entries: []}}, sampleBoard) : null;
  const boardTree = fullSample ? D.boardPage(fullSample, {now, index: spec.index}) : null;
  const ctxHrefs = [];
  let crownSparkCount = 0;
  if (boardTree) {
    D.walk(boardTree, n => {
      if (n.tag === "a" && String(n.attrs.class || "").split(" ").includes("ctx-node")) ctxHrefs.push(n.attrs.href);
      if (n.tag === "svg" && String(n.attrs.class || "").split(" ").includes("crown-spark")) crownSparkCount += 1;
    });
  }
  const mbTree = D.minerBonusPage(spec.loyaltyDoc || null, {});
  const mbHrefs = [];
  D.walk(mbTree, n => { if (n.attrs && n.attrs.href) mbHrefs.push(n.attrs.href); });
  const burnTree = spec.feesDoc ? D.subnetBurnPanel(spec.index, spec.boards, spec.feesDoc, {now}) : null;
  process.stdout.write(JSON.stringify({
    homeText: D.textOf(home),
    homeActuatorText: D.textOf(homeActuator),
    mineText: D.textOf(mine),
    boardText: boardTree ? D.textOf(boardTree) : "",
    mbText: D.textOf(mbTree),
    mbHrefs,
    burnText: burnTree ? D.textOf(burnTree) : "",
    netTabHrefs,
    coolingTabs: collectSysTabs(home),
    actuatorTabs: collectSysTabs(homeActuator),
    coolingCardTitles: collectCardTitles(home),
    actuatorCardTitles: collectCardTitles(homeActuator),
    coolingSvgCount: (function () { let n = 0; D.walk(home, x => { if (x.tag === "svg" && String(x.attrs.class || "").split(" ").includes("sys-svg")) n += 1; }); return n; })(),
    actuatorSvgCount: (function () { let n = 0; D.walk(homeActuator, x => { if (x.tag === "svg" && String(x.attrs.class || "").split(" ").includes("sys-svg")) n += 1; }); return n; })(),
    crownSparkCount,
    ctxHrefs,
    routeMainnet: D.parseRoute("#/mainnet"),
    routeTestnet: D.parseRoute("#/testnet"),
    routeCooling: D.parseRoute("#/cooling"),
    routeActuator: D.parseRoute("#/actuator"),
    hasMinerBonusPage: typeof D.minerBonusPage === "function" || spec.jsText.includes("minerBonusPage"),
    hasSubmissionsTile: spec.jsText.includes("submissionsTile"),
    hasFeesTile: spec.jsText.includes("feesTile"),
  }));
} else {
  throw new Error("unknown mode: " + spec.mode);
}
