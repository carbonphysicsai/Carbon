// The Control Center's behaviour, driven through its own scripts without a
// browser (LP-PROD-F). Reads the fixture documents a Python test built from
// the real capability, setup and campaign-view code (argv[2]), runs each
// scenario against a scripted controller on a fake clock, and prints
// {"passed": [names]}. Used by tests/cpu/test_control_center_live_page.py
// when Node is installed.
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const {openPage, Storage} = require("./control_center_dom.cjs");

// The page under test; a third argument names another copy of it (to show a
// scenario fails on the page before a change, as a specimen).
const ROOT = process.argv[3] || path.join(__dirname, "../../scripts/dev/miner_launchpad");
const fx = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
// Only the scenarios whose names contain argv[4], when given.
const ONLY = process.argv[4] || "";
const copy = value => JSON.parse(JSON.stringify(value));
const REFRESH = 1500;

// ---- A scripted controller over the fixture documents. ----
function world(overrides = {}) {
  const state = {
    caps: copy(fx.caps), options: copy(fx.options), preflight: copy(fx.preflight),
    runs: [], view: null, setup: null, tools: {open: false, idle_close_seconds: 600, tools: []},
    // Answers a test sets for one request (or every one): {match, answer, keep}.
    script: [], posted: [],
    ...overrides,
  };
  state.server = async request => {
    const {method, path: url, body} = request;
    if (method === "POST") state.posted.push({path: url, body, key: request.headers["Idempotency-Key"]});
    const index = state.script.findIndex(entry => entry.match(request));
    if (index >= 0) {
      const entry = state.script[index];
      if (!entry.keep) state.script.splice(index, 1);
      return typeof entry.answer === "function" ? entry.answer(request) : entry.answer;
    }
    if (url === "/api/v1/control-center/capabilities") return {body: state.caps};
    if (url === "/api/v1/capabilities") return {body: fx.catalog};
    if (url === "/api/v1/exam-environment") return {body: fx.exam};
    if (url === "/api/v1/onboarding/requirements") return {body: fx.onboarding};
    if (url === "/api/v1/runs") return {body: {runs: []}};
    if (url === "/api/v1/development") return {body: {sources: []}};
    if (url === "/api/v1/research" && method === "GET") return {body: {preflight: state.preflight, runs: state.runs}};
    if (url === "/api/v1/operations/options") return {body: state.options};
    if (url === "/api/v1/operations" && method === "GET") return {body: {operations: state.operations || fx.operations}};
    if (url === "/api/v1/setup") return state.setup ? {body: state.setup} : {status: 409, body: {error: "setup_unavailable"}};
    if (url === "/api/v1/operations/campaign_view") return state.view ? {body: state.view} : {status: 409, body: {error: "campaign_view_unavailable"}};
    if (url === "/api/v1/guide/remote-setup") return {body: {available: false, source: "docs", blocks: []}};
    if (/^\/api\/v1\/tools\/[^/]+$/.test(url)) return {body: state.tools};
    if (/^\/api\/v1\/tools\/[^/]+\/close$/.test(url)) { state.tools = {...state.tools, open: false}; return {body: {closed: true}}; }
    if (/^\/api\/v1\/tools\/[^/]+\/open$/.test(url)) { state.tools = {...state.tools, open: true}; return {body: state.tools}; }
    if (/^\/api\/v1\/research\/[^/]+\/[a-z]+$/.test(url)) return {body: state.runs[0] || {}};
    if (/^\/api\/v1\/research\/[^/]+$/.test(url)) return {body: state.runs[0] || {}};
    return {status: 404, body: {error: "route_not_found"}};
  };
  return state;
}
async function open(state, storage = {}) {
  const page = await openPage(ROOT, state.server, storage);
  page.state = state;
  page.$("token").value = "fixture-token";
  await page.press(page.doc.querySelector("#connect-form button[type=submit]"));
  await page.advance(0);
  assert.equal(page.text("connection-state"), "Connected", "the page connects");
  return page;
}
const refresh = page => page.advance(REFRESH);
const one = (page, selector) => { const node = page.doc.querySelector(selector); assert.ok(node, "no " + selector); return node; };
const all = (page, selector) => page.doc.querySelectorAll(selector);
// A control by its current value (a property, as in a browser, not markup).
const byValue = (page, selector, value) => { const node = all(page, selector).find(item => item.value === value); assert.ok(node, "no " + selector + " valued " + value); return node; };
function clean(page) { assert.deepEqual(page.errors.map(String), [], "the page raised no error"); }
// The page's own plain-words pass over a controller's sentence (what the miner reads).
const plain = text => String(text).replace(/\bevaluation endpoints\b/g, "grading addresses").replace(/\bevaluation endpoint\b/g, "grading address").replace(/\bvalidator intakes\b/g, "grading addresses").replace(/\bvalidator intake\b/g, "grading address").replace(/\b[Cc]onstruction intake\b/g, "recipe receiver").replace(/\bconstruction receiver\b/g, "recipe receiver");
// The first selectable Challenge the page offers (what the Library defaults to): never an unoffered one such as Battery.
function selectable() { return listedChallenges(fx.caps).find(entry => entry.implemented && entry.selectable); }
// The first Challenge the wizard lists (its newest version) that can be launched and practised: a
// Challenge that cannot practise is Coming soon (Battery is out of launch), so no wizard scenario picks it.
function listedChallenges(capabilities = fx.caps) {
  const newer = (x, y) => { const a = String(x || "").split(".").map(Number), b = String(y || "").split(".").map(Number); for (let i = 0; i < Math.max(a.length, b.length); i++) if ((a[i] || 0) !== (b[i] || 0)) return (a[i] || 0) > (b[i] || 0); return false; };
  const open = capabilities.challenges.filter(entry => !["RESERVED", "RETIRED", "DEFERRED"].includes(entry.status) && entry.portfolio !== "historical_development" && entry.has_door !== false);
  return open.filter(entry => !open.some(other => other !== entry && other.challenge_id === entry.challenge_id && newer(other.version, entry.version)));
}
function listedChallenge(capabilities = fx.caps) {
  return listedChallenges(capabilities).find(entry => entry.selectable && entry.practise?.ready !== false);
}
// A launchable world: the Challenge, the agent and this machine are ready.
function launchable(state, agent = "manual") {
  state.caps.compute.choices[0] = {...state.caps.compute.choices[0], availability: "available"};
  for (const choice of state.caps.agents.choices) if (choice.id === agent || (agent === "manual" && choice.id === "external_mcp")) Object.assign(choice, {availability: "available"});
  state.options.agents = state.options.agents.map(entry => ({...entry, availability: "available", reason: undefined}));
  return state;
}
async function wizardTo(page, step, agent = "manual") {
  page.go("#launch");
  await page.advance(0);
  const challenge = listedChallenge();
  await page.press(byValue(page, "#wizard-challenges input", challenge.challenge_id + "@" + challenge.version));
  await page.press(page.$("wizard-next"));
  await page.press(byValue(page, "#research-selects input", agent));
  const order = ["agent", "model", "compute", "limits", "review", "launch"];
  for (const next of order.slice(0, order.indexOf(step))) {
    assert.equal(page.$("wizard-next").disabled, false, "Next can be taken from " + next + ": " + page.text("wizard-next-reason"));
    await page.press(page.$("wizard-next"));
  }
}
function lastPost(state, url) { return [...state.posted].reverse().find(entry => entry.path === url); }
// From the model step to Launch. Graphite needs both provider ceilings
// (U17: the page says so on the limits step and holds Next until both are
// set), so they are set there when the page asks for them.
async function throughLaunch(page) {
  for (const next of ["compute", "limits", "review", "launch"]) {
    if (next === "review" && /model-call ceiling/.test(page.text("wizard-next-reason"))) {
      await page.press(page.$("path-advanced"));
      await page.type(page.$("ceiling-provider_attempts"), "200");
      await page.type(page.$("ceiling-provider_nanodollars"), "5");
    }
    await page.press(page.$("wizard-next"));
  }
}

const scenarios = [];
const scenario = (name, run) => scenarios.push([name, run]);

function deferred() {
  let resolve;
  const promise = new Promise(done => { resolve = done; });
  return {promise, resolve};
}
function offeredChoices(page) {
  const expected = listedChallenges();
  const cards = all(page, "#challenge-catalog [data-challenge]").map(node => node.dataset.challenge).sort();
  assert.deepEqual(cards, expected.map(entry => entry.challenge_id).sort(),
    "all actual offered entries, including the neutral reference fixture, remain visible");
  // The fixture is a testnet profile: Motor has no testnet door (owner rule, 13 Nov), so it is not offered here.
  for (const id of ["chip-cold-plate", "f08-ribbed-bracket", "f02"]) assert.ok(cards.includes(id), id + " has a testnet door and is offered");
  assert.ok(!cards.includes("electric-motor-magnetics"), "Motor has no testnet door and is not offered");
  assert.ok(cards.includes("fixture-reference-burgers"), "the reference fixture is not a fifth production Challenge");
  assert.ok(!cards.some(id => id.includes("battery")), "historical Battery remains outside the launch portfolio");
  assert.deepEqual(all(page, "#wizard-challenges input").map(node => node.value).sort(),
    expected.map(entry => entry.challenge_id + "@" + entry.version).sort());
  assert.equal(JSON.stringify(page.window.CarbonControlCenter.state().caps), JSON.stringify(fx.caps),
    "connection preserves the actual capability and catalog-readiness document");
}

scenario("a delayed connection handshake cannot become Connected through periodic refresh or duplicate submit", async () => {
  const state = world();
  const pending = deferred();
  state.script.push({match: r => r.path === "/api/v1/control-center/capabilities", answer: () => pending.promise});
  const page = await openPage(ROOT, state.server);
  page.$("token").value = "fixture-token";
  const button = one(page, "#connect-form button[type=submit]");
  await page.press(button);
  await page.advance(3 * REFRESH);
  assert.notEqual(page.text("connection-state"), "Connected");
  assert.equal(page.window.CarbonControlCenter.state().connected, false);
  assert.equal(page.window.CarbonControlCenter.state().caps, null);
  assert.equal(all(page, "#challenge-catalog [data-challenge]").length, 0);
  assert.equal(page.requests.filter(r => r.path === "/api/v1/runs").length, 0,
    "ordinary polling cannot race the pending capability handshake");
  await page.press(button);
  assert.equal(page.requests.filter(r => r.path === "/api/v1/control-center/capabilities").length, 1,
    "a second normal submit does not start a competing handshake");
  pending.resolve({body: state.caps});
  await page.advance(0);
  assert.equal(page.text("connection-state"), "Connected");
  page.go("#challenges");
  await page.advance(0);
  const card = one(page, "#challenge-catalog [data-challenge]");
  await page.press(card.querySelector("button"));
  assert.equal(page.window.location.hash, "#launch", "the normal card action opens the real wizard");
  offeredChoices(page);
  clean(page);
});

scenario("a failed delayed connection handshake stays disconnected and a normal retry succeeds", async () => {
  const state = world();
  const pending = deferred();
  state.script.push({match: r => r.path === "/api/v1/control-center/capabilities", answer: () => pending.promise});
  const page = await openPage(ROOT, state.server);
  page.$("token").value = "fixture-token";
  const button = one(page, "#connect-form button[type=submit]");
  await page.press(button);
  await page.advance(3 * REFRESH);
  assert.notEqual(page.text("connection-state"), "Connected");
  pending.resolve({timeout: true});
  await page.advance(0);
  assert.equal(page.text("connection-state"), "Disconnected");
  assert.equal(page.window.CarbonControlCenter.state().caps, null);
  assert.match(page.text("message"), /Could not connect/);
  await page.advance(3 * REFRESH);
  assert.equal(page.requests.filter(r => r.path === "/api/v1/runs").length, 0);
  await page.press(button);
  assert.equal(page.text("connection-state"), "Connected");
  offeredChoices(page);
  clean(page);
});

scenario("a stale capability response cannot revive a refused session before a normal reconnect", async () => {
  const state = world();
  const page = await open(state);
  const pending = deferred();
  state.script.push({match: r => r.path === "/api/v1/control-center/capabilities", answer: () => pending.promise});
  await page.press(page.$("settings-recheck"));
  state.script.push({match: r => r.path === "/api/v1/runs", answer: {status: 401, body: {error: "unauthorized"}}});
  await refresh(page);
  assert.equal(page.text("connection-state"), "Disconnected");
  assert.equal(page.window.CarbonControlCenter.state().caps, null);
  pending.resolve({body: state.caps});
  await page.advance(0);
  assert.equal(page.window.CarbonControlCenter.state().caps, null,
    "the late response belongs to the refused session, not a new connection");
  assert.equal(page.window.CarbonControlCenter.state().connected, false);
  assert.match(page.text("message"), /Your session ended/);
  page.$("token").value = "replacement-fixture-token";
  await page.press(one(page, "#connect-form button[type=submit]"));
  assert.equal(page.text("connection-state"), "Connected");
  offeredChoices(page);
  clean(page);
});

scenario("an older remembered probe cannot replace a newer normal token connection when cookie remembering fails", async () => {
  const state = world();
  const remembered = deferred();
  const local = new Storage();
  local.setItem("carbon.launchpad.remembered.v1", JSON.stringify({remembered: true}));
  state.script.push({match: r => r.path === "/api/v1/capabilities" && !r.headers.Authorization,
    answer: () => remembered.promise});
  state.script.push({match: r => r.path === "/api/v1/session" && r.method === "POST",
    answer: {status: 401, body: {error: "cookie_unavailable"}}});
  const page = await openPage(ROOT, state.server, {localStorage: local});
  await page.advance(6000);
  page.$("token").value = "fixture-token";
  await page.press(one(page, "#connect-form button[type=submit]"));
  assert.equal(page.text("connection-state"), "Connected");
  const handshakes = page.requests.filter(r => r.path === "/api/v1/control-center/capabilities").length;
  remembered.resolve({body: fx.catalog});
  await page.advance(0);
  assert.equal(page.requests.filter(r => r.path === "/api/v1/control-center/capabilities").length, handshakes,
    "the old cookie probe cannot start a competing handshake after the user's valid token connection");
  const beforeRefresh = page.requests.length;
  await refresh(page);
  assert.ok(page.requests.slice(beforeRefresh).length > 0);
  assert.ok(page.requests.slice(beforeRefresh).every(r => r.headers.Authorization === "Bearer fixture-token"),
    "the current token is preserved even though remembering its cookie failed");
  assert.equal(page.text("connection-state"), "Connected");
  offeredChoices(page);
  clean(page);
});

scenario("normal challenge selection shows only its construction serving paths", async () => {
  const challenge = listedChallenge();
  const state = world();
  const document = state.options.construction_paths?.[challenge.challenge_id];
  assert.equal(state.options.schema, "carbon.launchpad.launch-options.v2");
  assert.equal(document?.challenge?.id, challenge.challenge_id,
    "the actual options response binds paths to this Challenge");
  assert.ok(document?.paths?.some(path => path.id === "official_submission"),
    "the actual options response names this Challenge's submission path");
  const page = await open(state);
  page.go("#launch");
  await page.advance(0);
  assert.equal(one(page, "#wizard-construction-options").hidden, true);
  await page.press(byValue(page, "#wizard-challenges input", challenge.challenge_id + "@" + challenge.version));
  assert.equal(one(page, "#wizard-construction-options").hidden, false);
  assert.match(page.text("wizard-construction-options"), /Construction serving paths/);
  assert.match(page.text("wizard-construction-options"), /Official submission · not served yet/);
  clean(page);

  const unknown = world();
  unknown.options.construction_paths = {"another-challenge": document};
  const second = await open(unknown);
  second.go("#launch");
  await second.advance(0);
  await second.press(byValue(second, "#wizard-challenges input", challenge.challenge_id + "@" + challenge.version));
  assert.equal(one(second, "#wizard-construction-options").hidden, false);
  assert.match(second.text("wizard-construction-options"), /Construction path status unavailable/);
  assert.doesNotMatch(second.text("wizard-construction-options"), /Official submission · not served yet/,
    "an unrelated response key must not supply construction paths for this Challenge");
  clean(second);
});

scenario("v2 construction paths render without family admission claims", async () => {
  const challenge = listedChallenge();
  const state = launchable(world());
  const pathDocument = {
    schema: "carbon.launchpad.construction-paths.v1",
    challenge: {id: challenge.challenge_id, version: challenge.version},
    construction_kit: null,
    paths: [
      {id: "public_reconstruction", availability: "available", reason: "isolated_public_worker_served_for_supported_recipe_operations"},
      {id: "official_submission", availability: "unserved", reason: "receiver_paired_direct_reconstruction_unserved"},
    ],
    qualification: false,
  };
  state.options = {
    ...state.options,
    schema: "carbon.launchpad.launch-options.v2",
    construction_paths: {[challenge.challenge_id]: pathDocument},
  };
  delete state.options.families;
  delete state.options.families_by_challenge;
  delete state.options.construction_options;
  const page = await open(state);
  await wizardTo(page, "review");
  const notice = page.text("wizard-construction-options");
  assert.match(notice, /Construction serving paths/);
  assert.match(notice, /Public reconstruction · available for a compatible bounded recipe/);
  assert.match(notice, /Official submission · not served yet/);
  assert.match(notice, /Scientific qualification: untested/);
  assert.doesNotMatch(notice, /Families you can freeze|What you can change/);
  const availability = page.text("launch-availability");
  assert.match(availability, /Official submission · not served yet/);
  assert.doesNotMatch(availability, /Model families/);
  clean(page);

  const registered = launchable(world());
  registered.options = {
    ...state.options,
    construction_paths: {
      [challenge.challenge_id]: {
        ...pathDocument,
        paths: [
          {id: "public_reconstruction", availability: "unserved",
            reason: "public_reconstruction_registered_host_readiness_unverified"},
          pathDocument.paths[1],
        ],
      },
    },
  };
  const pending = await open(registered);
  await wizardTo(pending, "review");
  assert.match(pending.text("wizard-construction-options"),
    /Public reconstruction · registered capability; host serving unverified/);
  assert.doesNotMatch(pending.text("wizard-construction-options"),
    /Public reconstruction · available/);
  clean(pending);

  const unrelated = launchable(world());
  unrelated.options = {...state.options, construction_paths: {other: pathDocument}};
  const second = await open(unrelated);
  second.go("#launch");
  await second.advance(0);
  await second.press(byValue(second, "#wizard-challenges input", challenge.challenge_id + "@" + challenge.version));
  assert.match(second.text("wizard-construction-options"), /Construction path status unavailable/);
  assert.doesNotMatch(second.text("wizard-construction-options"), /Public reconstruction · available/,
    "another Challenge's path document cannot be shown for this choice");
  clean(second);
});

scenario("acceptance labels name a revision and never follow availability", async () => {
  const state = launchable(world());
  const agent = state.caps.agents.choices.find(row => row.id === "manual");
  agent.acceptance = {status: "TESTED", result: "PASS", cell: "A3", revision: "a".repeat(40), scope: "NAMED_CELL_REVISION_ONLY", evidence: "fixture-only-no-real-acceptance"};
  const page = await open(state);
  await wizardTo(page, "agent");
  assert.ok(page.text("research-selects").includes("Tested at aaaaaaaaaaaa · A3 only"));
  assert.ok(page.text("launchpad-strip").includes("Tested at aaaaaaaaaaaa · A3 only"));
  assert.ok(!page.text("launchpad-strip").includes("Untested"), "Untested is Carbon's internal state and is not said (E6)");
  const offered = byValue(page, "#research-selects input", "manual");
  assert.equal(offered.disabled, false);
  agent.acceptance = {...agent.acceptance, result: "FAIL"};
  // Capability responses are snapshots, reread on connect or this action;
  // ordinary campaign polling does not fetch changed capability evidence.
  const reads = () => page.requests.filter(request => request.path === "/api/v1/control-center/capabilities").length;
  const before = reads();
  page.go("#settings");
  await page.advance(0);
  await page.press(page.$("settings-recheck"));
  assert.equal(reads(), before + 1, "the changed evidence reached the page");
  page.go("#launch");
  await page.advance(0);
  assert.ok(!page.text("research-selects").includes("Tested at"));
  assert.ok(!page.text("launchpad-strip").includes("Tested at"));
  assert.equal(byValue(page, "#research-selects input", "manual").disabled, false);
  clean(page);
});

scenario("a version with no door is not offered, and a newest one with no door does not hide an older one that has a door", async () => {
  // Owner rule, 13 Nov: the app offers only versions a door serves (testnet Motor has none; Cooling 1.8 has none
  // while Cooling 1.6 does). `has_door` is the controller's word; the page drops such a version BEFORE it keeps
  // the newest per Challenge, and a Challenge with no door at all is not offered.
  const state = world();
  const versions = {};
  for (const entry of state.caps.challenges.filter(item => item.implemented && item.portfolio !== "historical_development" && !["RESERVED", "RETIRED", "DEFERRED"].includes(item.status))) (versions[entry.challenge_id] ||= []).push(entry);
  const ids = Object.keys(versions).filter(id => versions[id].length >= 2);
  assert.ok(ids.length >= 2, "two Challenges with several versions in this scenario");
  const newer = (x, y) => { const a = String(x).split(".").map(Number), b = String(y).split(".").map(Number); for (let i = 0; i < Math.max(a.length, b.length); i++) if ((a[i] || 0) !== (b[i] || 0)) return (a[i] || 0) > (b[i] || 0); return false; };
  const sorted = list => [...list].sort((x, y) => (newer(x.version, y.version) ? -1 : 1));
  const [servedId, doorlessId] = ids;
  const [top, keep] = sorted(versions[servedId]);
  top.has_door = false;
  keep.has_door = true;
  for (const entry of versions[doorlessId]) entry.has_door = false;
  const listed = listedChallenges(state.caps).map(entry => entry.challenge_id + "@" + entry.version);
  assert.ok(!listed.includes(servedId + "@" + top.version), "the newest version with no door is not offered");
  assert.ok(listed.includes(servedId + "@" + keep.version), "the newest version that has a door is offered instead");
  assert.ok(!listed.some(value => value.startsWith(doorlessId + "@")), "a Challenge with no door at all is not offered");
  const page = await open(state);
  page.go("#launch");
  await page.advance(0);
  const values = all(page, "#wizard-challenges input").map(node => node.value);
  assert.ok(values.includes(servedId + "@" + keep.version), "the page offers " + servedId + "@" + keep.version + ": " + values.join(","));
  assert.ok(!values.includes(servedId + "@" + top.version), "the page does not offer the version with no door");
  assert.ok(!values.some(value => value.startsWith(doorlessId + "@")), "the page does not offer a Challenge with no door");
  clean(page);
});

scenario("a Challenge pending readiness reads planned for launch, never Launch", async () => {
  // Validator, 2026-10-21: launch_pending_readiness shows "Planned for
  // launch · readiness not yet confirmed" and never the bare word Launch.
  const state = world();
  const entry = listedChallenge(state.caps);
  assert.ok(entry, "an offered Challenge in this scenario");
  entry.portfolio = "launch_pending_readiness";
  const page = await open(state);
  page.go("#challenges");
  await refresh(page);
  const text = page.text("challenge-catalog");
  assert.ok(text.includes("Planned for launch · readiness not yet confirmed"), "the label is shown");
  assert.ok(!/launch pending readiness/i.test(text), "the raw value is never shown");
  assert.ok(!/Launch/.test(text.replace(/Launch Challenge|Launchpad|Launch a|Launch it|Launch again/g, "")), "never the bare word Launch");
  clean(page);
});

scenario("an exam Carbon has not set yet renders and the page stays connected", async () => {
  // A direct version (F08 1.4, F02 2.3) registers its exam components and
  // gates as HUMAN_INPUT until the owner sets them: the catalog says so, and
  // every refresh still connects (the 2026-10-21 M1 interruption).
  const state = world();
  const entry = listedChallenge(state.caps);
  assert.ok(entry, "an offered Challenge in this scenario");
  entry.description = {...(entry.description || {}), exam: {components: "HUMAN_INPUT", gates: "HUMAN_INPUT", rule: "HUMAN_INPUT", qualification: false}};
  const page = await open(state);
  for (const route of ["#challenges", "#setup", "#overview"]) {
    page.go(route);
    await refresh(page);
    assert.equal(page.text("connection-state"), "Connected", "connected on " + route);
  }
  assert.ok(page.text("challenge-catalog").includes("not yet set by Carbon"), "the catalog names the unset exam");
  clean(page);
});

scenario("acceptance defaults label offered Agents Compute and Connections catalogs", async () => {
  const state = launchable(world());
  for (const provider of state.caps.model.providers) provider.availability = "available";
  const page = await open(state);
  for (const [route, id] of [["agents", "agent-catalog"], ["compute", "compute-catalog"], ["connections", "connection-catalog"]]) {
    page.go("#" + route);
    await page.advance(0);
    assert.ok(!page.text(id).includes("Untested"), id + " does not say Untested: Carbon's internal state is not said (E6)");
    assert.ok(!page.text(id).includes("Tested at"), id + " does not infer a PASS");
  }
  clean(page);
});

// U45 / R8-4: the best tile follows the declared direction; with none declared there is no best at all.
async function runsScreen(direction) {
  const state = launchable(world());
  const run = manualRun();
  state.runs = [run];
  state.view = copy(fx.view);
  const rows = state.view.experiments.rows;
  assert.ok(rows.length >= 3, "the fixture has at least three runs");
  [3, 1, 2].forEach((score, i) => { rows[i].score = score; rows[i].eligible = true; });
  for (const row of rows.slice(3)) row.eligible = false;
  state.view.declaration = {...(state.view.declaration || {})};
  if (direction === undefined) delete state.view.declaration.direction; else state.view.declaration.direction = direction;
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/experiments");
  await page.advance(0);
  return {page, tiles: [...all(page, "#campaign-detail .run-tile")].map(node => node.textContent)};
}
async function practiceBackendScreen(backends, gpuLane) {
  const state = launchable(world());
  const run = manualRun();
  state.runs = [run];
  state.view = copy(fx.view);
  backends.forEach((backend, i) => { state.view.experiments.rows[i].backend = backend; });
  if (gpuLane) state.caps.compute.choices[0].lanes.gpu = {availability: gpuLane};
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/experiments");
  await page.advance(0);
  return {page, text: page.text("campaign-detail")};
}
const CPU_NOTE = "You practised on CPU. The official grade rebuilds your model on the validator's GPU, and close to a physics check the result can differ.";
scenario("a CPU practice says the official grade rebuilds on the validator's GPU; a GPU practice does not", async () => {
  const gpuOnly = await practiceBackendScreen(["ISOLATED_CARRIER_GPU", "C03_DOCKER_GPU", "REMOTE_GPU"], "available");
  assert.ok(!gpuOnly.text.includes("You practised on CPU"), "no note when every run was on a GPU");
  assert.equal(all(gpuOnly.page, "#campaign-detail .cpu-practice-note").length, 0);
  const cpu = await practiceBackendScreen(["C03_DOCKER", "ISOLATED_CARRIER_GPU"], undefined);
  assert.ok(cpu.text.includes(CPU_NOTE), "the CPU note appears");
  assert.ok(!cpu.text.includes("usable GPU"), "no GPU recommendation when this machine has no usable GPU");
  const old = await practiceBackendScreen(["ISOLATED_CARRIER"], "available");
  assert.ok(old.text.includes(CPU_NOTE) && old.text.includes("This machine has a usable GPU: practise on it to match how the official grade rebuilds."), "recommends GPU practice where one is usable");
  assert.equal(one(old.page, "#campaign-detail a[href='#setup/compute']").textContent, "Choose GPU practice in Compute setup");
  const unknown = await practiceBackendScreen([""], "available");
  assert.ok(!unknown.text.includes("You practised on CPU"), "a run with no recorded backend gets no guess");
  clean(cpu.page);
});
scenario("the runs screen's best tile is the lowest passing score when lower is better", async () => {
  const {page, tiles} = await runsScreen("lower_is_better");
  const best = tiles.find(text => text.startsWith("Best passing score (lower is better)"));
  assert.ok(best, "the lower-is-better best tile shows: " + JSON.stringify(tiles));
  assert.equal(parseFloat(best.slice("Best passing score (lower is better)".length)), 1);
  assert.equal(all(page, "#campaign-detail .best-card").length, 1);
  clean(page);
});
scenario("the runs screen's best tile is the highest passing score when higher is better", async () => {
  const {page, tiles} = await runsScreen("higher_is_better");
  const best = tiles.find(text => text.startsWith("Best passing score (higher is better)"));
  assert.ok(best, "the higher-is-better best tile shows: " + JSON.stringify(tiles));
  assert.equal(parseFloat(best.slice("Best passing score (higher is better)".length)), 3);
  assert.equal(all(page, "#campaign-detail .best-card").length, 1);
  clean(page);
});
scenario("the runs table's score header says which way is better only when a direction is declared (R8-4)", async () => {
  const headers = async direction => {
    const {page} = await runsScreen(direction);
    const text = [...all(page, "#campaign-detail th")].map(node => node.textContent).find(name => name.startsWith("Practice "));
    clean(page);
    return text;
  };
  assert.equal(await headers("lower_is_better"), "Practice error (lower is better)");
  assert.equal(await headers("higher_is_better"), "Practice score (higher is better)");
  assert.equal(await headers(undefined), "Practice value");
  assert.equal(await headers("sideways"), "Practice value");
});
scenario("the runs screen shows no best tile, best line or best card when no direction is declared", async () => {
  const {page, tiles} = await runsScreen(undefined);
  assert.ok(tiles.length >= 2, "the runs screen itself still shows");
  assert.ok(!tiles.some(text => /Best passing score/.test(text)), "no best tile");
  assert.equal(all(page, "#campaign-detail .best-card").length, 0, "no best card");
  assert.ok(!page.text("campaign-detail").includes("best passing score so far"), "no best line");
  clean(page);
});

scenario("practice picks a tested backbone from a list and two settings are form fields; the JSON sits under Advanced (E4)", async () => {
  const state = launchable(world());
  const run = manualRun();
  run.journey.frozen_awaiting_submission = false;
  state.runs = [run];
  state.view = copy(fx.view);
  const entry = state.caps.challenges.find(item => item.challenge_id === run.challenge.id && item.version === run.challenge.version);
  assert.ok(entry, "the campaign's Challenge is on the list");
  const recipeOf = id => ({schema: "carbon.construction-recipe.v1", source: {kind: "catalog", catalog_id: id}, procedure: {entrypoint: null, configuration: {}, train_use: {}, initial_state: null}});
  entry.catalog_recipes = [
    {catalog_id: "neuralop.FNO", backbone: "FNO", recipe: recipeOf("neuralop.FNO"), settings: {configuration: ["learning_rate"], train_use: ["steps"]}},
    {catalog_id: "neuralop.TFNO", backbone: "TFNO", recipe: recipeOf("neuralop.TFNO"), settings: {configuration: [], train_use: ["steps"]}},
  ];
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/experiments");
  await page.advance(0);
  const pick = one(page, "#journey-backbone-" + run.id);
  assert.deepEqual([...pick.options].map(option => option.value), ["neuralop.FNO", "neuralop.TFNO"]);
  assert.ok(one(page, "#journey-recipe-" + run.id).closest("details.advanced"), "the JSON is under Advanced");
  assert.equal(one(page, "#journey-steps-" + run.id).type, "number");
  assert.equal(one(page, "#journey-rate-" + run.id).hidden, false, "FNO takes a learning rate");
  await page.change(pick, "neuralop.TFNO");
  assert.equal(one(page, "#journey-rate-" + run.id).hidden, true, "TFNO's schema does not take a learning rate, so the field is not offered");
  assert.equal(one(page, "#journey-steps-" + run.id).hidden, false);
  await page.type(one(page, "#journey-steps-" + run.id), "40");
  await page.type(one(page, "#journey-hypothesis-" + run.id), "a different backbone");
  state.script.push({match: r => r.path === "/api/v1/operations/practice", answer: () => ({body: {...run, state: "PRACTICING"}})});
  await page.press(one(page, "#journey-practice-" + run.id));
  const sent = lastPost(state, "/api/v1/operations/practice").body.strategy;
  assert.equal(sent.source.catalog_id, "neuralop.TFNO");
  assert.equal(sent.procedure.train_use.steps, 40);
  assert.equal(sent.procedure.configuration.learning_rate, undefined, "no setting the entry does not take is sent");
  clean(page);
});

scenario("the backbone picker starts on the server's starting entry, not on the registered example (a CNO recipe) or the first listed entry", async () => {
  const state = launchable(world());
  const run = manualRun();
  run.journey.frozen_awaiting_submission = false;
  state.runs = [run];
  state.view = copy(fx.view);
  const entry = state.caps.challenges.find(item => item.challenge_id === run.challenge.id && item.version === run.challenge.version);
  assert.ok(entry, "the campaign's Challenge is on the list");
  const recipeOf = id => ({schema: "carbon.construction-recipe.v1", source: {kind: "catalog", catalog_id: id}, procedure: {entrypoint: null, configuration: {}, train_use: {}, initial_state: null}});
  const settings = {configuration: [], train_use: ["steps"]};
  // the registered ready example is the CNO recipe (smoke-only on GPU); the server recommends another entry
  entry.example_strategy = recipeOf("cno.CNO1d");
  entry.catalog_recipes = [
    {catalog_id: "cno.CNO1d", backbone: "CNO1d", recipe: recipeOf("cno.CNO1d"), settings, installed: true},
    {catalog_id: "neuralop.FNO", backbone: "FNO", recipe: recipeOf("neuralop.FNO"), settings, installed: true},
    {catalog_id: "v2.start.Entry", backbone: "Start", recipe: recipeOf("v2.start.Entry"), settings, installed: true, recommended: true},
  ];
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/experiments");
  await page.advance(0);
  const pick = one(page, "#journey-backbone-" + run.id);
  assert.equal(pick.value, "v2.start.Entry", "the untouched default (the example) gives way to the starting entry");
  assert.equal(JSON.parse(one(page, "#journey-recipe-" + run.id).value).source.catalog_id, "v2.start.Entry");
  await page.change(pick, "cno.CNO1d");
  assert.equal(JSON.parse(one(page, "#journey-recipe-" + run.id).value).source.catalog_id, "cno.CNO1d", "a person's own pick is still honoured");
  clean(page);
  // while the starting entry is still installing, the picker stays on it and says so; it never falls back to CNO
  const state2 = launchable(world());
  const run2 = manualRun();
  run2.journey.frozen_awaiting_submission = false;
  state2.runs = [run2];
  state2.view = copy(fx.view);
  const entry2 = state2.caps.challenges.find(item => item.challenge_id === run2.challenge.id && item.version === run2.challenge.version);
  entry2.example_strategy = recipeOf("cno.CNO1d");
  entry2.catalog_recipes = entry.catalog_recipes.map(item => ({...item, installed: item.catalog_id !== "v2.start.Entry"}));
  const page2 = await open(state2);
  page2.go("#campaigns/" + run2.id + "/experiments");
  await page2.advance(0);
  assert.equal(one(page2, "#journey-backbone-" + run2.id).value, "v2.start.Entry", "no silent fallback to an installed CNO entry");
  assert.equal(one(page2, "#journey-backbone-missing-" + run2.id).hidden, false, "it says the starting model is still installing");
  clean(page2);
});

scenario("a backbone with no official GPU build says it is not yet GPU-checked on the validator; practice stays open for all (OWNER-GPU-OPEN-WITH-READY-01)", async () => {
  const state = launchable(world());
  const run = manualRun();
  run.journey.frozen_awaiting_submission = false;
  state.runs = [run];
  state.view = copy(fx.view);
  const entry = state.caps.challenges.find(item => item.challenge_id === run.challenge.id && item.version === run.challenge.version);
  const recipeOf = id => ({schema: "carbon.construction-recipe.v1", source: {kind: "catalog", catalog_id: id}, procedure: {entrypoint: null, configuration: {}, train_use: {}, initial_state: null}});
  const settings = {configuration: ["learning_rate"], train_use: ["steps"]};
  entry.catalog_recipes = [
    {catalog_id: "a.Ready", backbone: "Ready", recipe: recipeOf("a.Ready"), settings, officially_gradable: true},
    {catalog_id: "b.Pending", backbone: "Pending", recipe: recipeOf("b.Pending"), settings, officially_gradable: false},
    {catalog_id: "c.Unread", backbone: "Unread", recipe: recipeOf("c.Unread"), settings, officially_gradable: null},
  ];
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/experiments");
  await page.advance(0);
  const pick = one(page, "#journey-backbone-" + run.id);
  const labels = [...pick.options].map(option => option.textContent);
  assert.deepEqual(labels, ["Ready", "Pending (not yet GPU-checked on the validator)", "Unread"], "only the entry known to lack an official GPU build is marked; nothing is hidden");
  const note = () => one(page, "#journey-backbone-gradable-" + run.id);
  assert.equal(note().hidden, true, "no note for a ready entry");
  await page.change(pick, "b.Pending");
  assert.equal(note().hidden, false);
  assert.match(page.text(note()), /not yet GPU-checked on the validator.*you can practise on it/);
  await page.change(pick, "c.Unread");
  assert.equal(note().hidden, true, "an entry whose readiness cannot be read gets no guess");
  await page.change(pick, "b.Pending");
  await page.type(one(page, "#journey-hypothesis-" + run.id), "practise the pending one");
  state.script.push({match: r => r.path === "/api/v1/operations/practice", answer: () => ({body: {...run, state: "PRACTICING"}})});
  await page.press(one(page, "#journey-practice-" + run.id));
  assert.equal(lastPost(state, "/api/v1/operations/practice").body.strategy.source.catalog_id, "b.Pending", "practice is open for it");
  clean(page);
});

scenario("the Overview launch card follows Setup's agent and does not mix in a stale wizard Graphite choice (R5-6)", async () => {
  const setup = copy(fx.setups.none);
  setup.steps.agent = {...(setup.steps.agent || {}), checked: true, choice: "hermes"};
  setup.choices = {...(setup.choices || {}), agent: [{id: "hermes", display_name: "Hermes Agent (Nous Research), on this machine"}, {id: "carbon-graphite", display_name: "Carbon's Graphite"}]};
  const state = launchable(world({setup}), "graphite");
  const graphite = state.caps.agents.choices.find(choice => choice.launch_agent === "graphite");
  assert.ok(graphite, "a Graphite agent is offered");
  const page = await open(state);
  await wizardTo(page, "agent", graphite.id);
  page.go("#overview");
  await page.advance(0);
  const card = id => one(page, "#launchpad-strip [data-card=" + id + "]").textContent;
  assert.match(card("agent"), /Hermes Agent/);
  assert.doesNotMatch(card("agent"), /Graphite/, "no stale Graphite sub-line under Setup's agent");
  assert.match(card("agent"), /Your own agent, with its own model/);
  assert.equal(all(page, "#launchpad-strip [data-card=inference]").length, 0, "an own agent skips the model step");
  clean(page);
});

scenario("Review shows a recipe receiver the miner set as the grader for the Challenge it serves, not None yet (R12-2)", async () => {
  const setup = copy(fx.setups.none);
  const item = setup.steps.evaluation.challenges.find(entry => !/battery/.test(entry.id));
  delete item.note;
  item.direct_intake = {intake_url: "http://127.0.0.1:8771", receiver_hotkey: "5" + "F".repeat(47), serves: {id: item.id, version: item.version}};
  const state = launchable(world({setup}));
  const page = await open(state);
  page.go("#setup/review");
  await page.advance(0);
  const row = [...all(page, "#setup-evaluation .evaluation-row")].find(node => node.dataset.challenge === item.id);
  assert.ok(row, "a row for " + item.id);
  assert.match(row.textContent, /Your recipe receiver/);
  assert.doesNotMatch(row.textContent, /None yet/);
  assert.ok(row.textContent.includes("http://127.0.0.1:8771"));
  clean(page);
});

// The Fund-your-wallet step: the money-key address with copy and a local QR, a balance check, how to buy, Ready to join.
const MONEY_KEY = "5GrwvaEF5zXb26Fz9rcQpDWS57CtERHpNehXCPcNoHGKutQY";
async function fundingPage(answer, network) {
  const state = launchable(world({setup: {...copy(fx.setups.none), registered_hotkey: null}}));
  state.script.push({match: r => r.path === "/api/v1/onboarding/funding", answer});
  // A real-money network, for the wording that differs from the test network's (the default).
  if (network) state.script.push({keep: true, match: r => r.path === "/api/v1/onboarding/requirements", answer: {body: {...fx.onboarding, network, netuid: 1}}});
  const page = await open(state);
  page.go("#setup/register");
  await page.advance(0);
  return {state, page};
}
scenario("the funding step rejects a non-address, then shows the address with copy and a local QR (no key is asked for)", async () => {
  const {page} = await fundingPage({body: {}});
  const input = one(page, "#setup-fund-address");
  await page.type(input, "not an address");
  assert.match(page.text("setup-fund-shown"), /does not look like a wallet address/);
  assert.equal(one(page, "#setup-fund-check").disabled, true);
  await page.type(input, MONEY_KEY);
  assert.ok(page.text("setup-fund-shown").includes(MONEY_KEY), "the address is shown to copy");
  assert.ok(one(page, "#setup-fund-copy"), "a copy button");
  const svg = one(page, "#setup-fund-qr svg");
  assert.ok(svg.querySelector("path").getAttribute("d").length > 100, "a drawn QR");
  assert.equal(svg.getAttribute("role"), "img");
  assert.equal(one(page, "#setup-fund-check").disabled, false);
  clean(page);
});
const FUNDING_NOTE = "Read at block 123. Your wallet shows the cost again when you sign; that figure is the one that counts.";
const funded = extra => ({schema: "carbon.onboarding.funding.v1", network: "testnet", test_network: true, netuid: 567, address: MONEY_KEY, balance_rao: 1500000000, balance_tao: "1.500000000", joining_cost_rao: 500000, joining_cost_tao: "0.000500000", enough: true, label: "current estimate; your wallet confirms the exact amount when you sign", usd: null, enough_words: "Enough to join, at block 123, before transaction fees.", read_at_block: 123, note: FUNDING_NOTE, ...extra});
scenario("the balance check says Ready to join before transaction fees, shows the block and the note word for word, and never puts the address in a URL", async () => {
  const enough = await fundingPage({body: funded({})});
  await enough.page.type(one(enough.page, "#setup-fund-address"), MONEY_KEY);
  await enough.page.press(one(enough.page, "#setup-fund-check"));
  const post = lastPost(enough.state, "/api/v1/onboarding/funding");
  assert.deepEqual(post.body, {address: MONEY_KEY});
  assert.ok(!post.path.includes(MONEY_KEY) && !String(enough.page.window.location.href).includes(MONEY_KEY), "the address is in the POST body only");
  const text = enough.page.text("setup-fund-result");
  assert.match(text, /holds 1\.5 test TAO\. Joining costs 0\.0005 test TAO\./);
  assert.ok(text.includes("Current estimate; your wallet confirms the exact amount when you sign."));
  assert.ok(text.includes("Enough to join, at block 123, before transaction fees."));
  assert.ok(text.includes(FUNDING_NOTE), "the note, word for word");
  assert.ok(one(enough.page, "#setup-fund-ready").textContent.includes("Ready to join"));
  assert.doesNotMatch(text, /\$|fee of|fee estimate/, "no dollar figure when the controller sent none, and no fee estimate");
  clean(enough.page);
  const short = await fundingPage({body: funded({balance_rao: 200000, balance_tao: "0.000200000", enough: false, enough_words: "Not enough to join, at block 123, before transaction fees."})});
  await short.page.type(one(short.page, "#setup-fund-address"), MONEY_KEY);
  await short.page.press(one(short.page, "#setup-fund-check"));
  assert.equal(all(short.page, "#setup-fund-ready").length, 0);
  assert.match(short.page.text("setup-fund-result"), /Not enough to join, at block 123, before transaction fees\. You need about 0\.0003 more test TAO/);
  clean(short.page);
});
scenario("on the test network the funding step speaks of free test TAO and shows no dollar figure even if a price is sent", async () => {
  const {page} = await fundingPage({body: funded({usd: {balance: "about $450.00", joining_cost: "about $0.15", usd_per_tao: "300", fetched_at: "2026-10-23T18:00:00Z", source: "CoinGecko", label: "approximate"}})});
  const lede = page.text("setup-fund");
  assert.match(lede, /Get some test TAO/);
  assert.match(lede, /free, it has no money value and it is not bought: it comes from the test network's faucet or from the Carbon team/);
  assert.match(lede, /How do I get test TAO\?/);
  assert.doesNotMatch(lede, /How do I buy TAO|exchange|Coinbase|Kraken/);
  assert.equal(all(page, "#setup-fund .fund-links a").length, 0, "no exchange links on the test network");
  await page.type(one(page, "#setup-fund-address"), MONEY_KEY);
  await page.press(one(page, "#setup-fund-check"));
  const text = page.text("setup-fund-result");
  assert.match(text, /holds 1\.5 test TAO\. Joining costs 0\.0005 test TAO\./);
  assert.doesNotMatch(text, /\$|Dollar amounts/, "no price for test TAO");
  clean(page);
});
scenario("on a real-money network the funding check shows the controller's dollar strings only when it sends a price, labelled approximate with source and time", async () => {
  const priced = await fundingPage({body: funded({network: "mainnet", test_network: false, usd: {balance: "about $450.00", joining_cost: "about $0.15", usd_per_tao: "300", fetched_at: "2026-10-23T18:00:00Z", source: "CoinGecko", label: "approximate"}})}, "mainnet");
  await priced.page.type(one(priced.page, "#setup-fund-address"), MONEY_KEY);
  await priced.page.press(one(priced.page, "#setup-fund-check"));
  const text = priced.page.text("setup-fund-result");
  assert.match(text, /holds 1\.5 TAO \(about \$450\.00\)\. Joining costs 0\.0005 TAO \(about \$0\.15\)\./);
  assert.match(text, /Dollar amounts are approximate, from CoinGecko at /);
  clean(priced.page);
});
scenario("a failed balance read says why and what to do, and offers the read again", async () => {
  const down = await fundingPage({status: 503, body: {error: "chain_read_failed_infra", next_step: "The chain couldn't be read just now; try again shortly."}});
  await down.page.type(one(down.page, "#setup-fund-address"), MONEY_KEY);
  await down.page.press(one(down.page, "#setup-fund-check"));
  assert.match(down.page.text("setup-fund-result"), /Could not read your balance.*try again shortly/);
  assert.equal(one(down.page, "#setup-fund-check").disabled, false, "the read can be made again");
  clean(down.page);
});
scenario("on a real-money network the how-to-buy guide names two exchanges as plain links with no affiliate or tracking", async () => {
  const {page} = await fundingPage({body: {}}, "mainnet");
  const links = [...all(page, "#setup-fund .fund-links a")];
  assert.deepEqual(links.map(a => a.href), ["https://www.coinbase.com/", "https://www.kraken.com/"]);
  for (const a of links) assert.match(a.rel, /noopener/);
  assert.match(page.text("setup-fund"), /Carbon has no link or share in any exchange/);
  clean(page);
});
scenario("Test my GPU shows each command first, runs only after the miner agrees, and says works or does not work in plain words", async () => {
  const setup = copy(fx.setups.none);
  const consent = {test: {where: "this machine", workers: [{backend: "pytorch", image: "sha256:" + "a".repeat(64), command: "docker run --gpus all worker-image python -c 'import torch'"}]}};
  setup.status = {...(setup.status || {}), test_gpu: {call: {}, consent, last: null}};
  const state = launchable(world({setup}));
  state.script.push({match: r => r.path === "/api/v1/setup/test_gpu", answer: () => ({body: {gpu_test: {verdicts: [{backend: "pytorch", image: "x", verdict: "does_not_work", seconds: 61.2, driver_cuda: "12.2", code: "gpu_driver_too_old", next_step: "Update the NVIDIA driver, then test again."}]}}})});
  const page = await open(state);
  page.go("#setup/compute");
  await page.advance(0);
  assert.ok(page.text("setup-gpu-test").includes("docker run --gpus all worker-image"), "the command is shown first");
  assert.match(page.text("setup-gpu-test"), /about a minute per framework/);
  assert.equal(one(page, "#setup-gpu-test-run").disabled, true, "nothing runs before the miner agrees");
  assert.equal(lastPost(state, "/api/v1/setup/test_gpu"), undefined);
  await page.press(one(page, "#setup-gpu-test-agree"));
  assert.equal(one(page, "#setup-gpu-test-run").disabled, false);
  await page.press(one(page, "#setup-gpu-test-run"));
  assert.deepEqual(lastPost(state, "/api/v1/setup/test_gpu").body, {consent});
  assert.match(page.text("setup-gpu-test-result"), /Does not work.*pytorch.*Update the NVIDIA driver, then test again\./);
  clean(page);
});

// Practise without registering (Validator-receipted core): a practice identity on this machine, no keys or signer.
function practisingSetup() {
  const setup = copy(fx.setups.none);
  setup.registered_hotkey = null;
  setup.practice_only = true;
  setup.status = {...(setup.status || {}), practice_only: true, steps: (setup.status?.steps || []).map(row => row.id === "signer" || row.id === "register" ? {...row, state: "skipped", later: true} : row)};
  return setup;
}
scenario("Setup offers Practise without registering and takes it with one confirmed call (practice-only)", async () => {
  const state = launchable(world({setup: {...copy(fx.setups.none), registered_hotkey: null}}));
  const page = await open(state);
  page.go("#setup/register");
  await page.advance(0);
  const button = one(page, "#setup-practice-only");
  assert.match(page.text("setup-body"), /practice identity/);
  state.script.push({match: r => r.path === "/api/v1/setup/practice", answer: () => { state.setup = practisingSetup(); return {body: copy(state.setup)}; }});
  await page.press(button);
  assert.deepEqual(lastPost(state, "/api/v1/setup/practice").body, {confirm: true});
  assert.equal(page.window.location.hash, "#setup/agent");
  clean(page);
});
scenario("practising without registering: the registration steps read Later and the steps after them are open", async () => {
  const state = launchable(world({setup: practisingSetup()}));
  const page = await open(state);
  page.go("#setup/register");
  await page.advance(0);
  assert.match(page.text("setup-body"), /Practising without registering/);
  assert.equal(all(page, "#setup-practice-only").length, 0, "the choice is made, so it is not offered again");
  page.go("#setup/agent");
  await page.advance(0);
  assert.equal(page.window.location.hash, "#setup/agent", "the agent step is reachable without a registration");
  clean(page);
});
scenario("a practice-only campaign says so and Freeze and Submit wait for a registration", async () => {
  const state = launchable(world());
  const run = manualRun();
  run.admission = "PRACTICE_ONLY";
  state.runs = [run];
  state.view = copy(fx.view);
  state.view.campaign = {...state.view.campaign, admission: "PRACTICE_ONLY"};
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/submission");
  await page.advance(0);
  assert.equal(one(page, "#journey-freeze-" + run.id).disabled, true);
  assert.equal(one(page, "#journey-submit-" + run.id).disabled, true);
  assert.match(page.text("campaign-detail"), /Freezing and submitting need a registration/);
  clean(page);
});

scenario("a GPU host that ran the CPU build says so on the run row and the best-run card (R9-3)", async () => {
  const words = "Ran on CPU: this catalog entry has no GPU build yet. The score is the CPU build's.";
  const state = launchable(world());
  const run = manualRun();
  state.runs = [run];
  state.view = copy(fx.view);
  const rows = state.view.experiments.rows;
  for (const row of rows) row.fallback = null;
  // The best card follows a declared direction (R8-4), so name one and make the first run the best.
  state.view.declaration = {...(state.view.declaration || {}), direction: "lower_is_better"};
  rows.forEach((row, i) => { row.score = 1 + i; row.eligible = true; });
  const best = rows[0];
  best.fallback = words;
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/experiments");
  await page.advance(0);
  const lines = [...all(page, "#campaign-detail .run-fallback")];
  assert.equal(lines.length, 2, "once on the run row and once on the best card");
  assert.ok(lines.every(node => node.textContent === words), "in the controller's words");
  assert.ok([...all(page, "#campaign-detail .best-card .run-fallback")].length === 1, "on the best-run card");
  assert.ok([...all(page, "#campaign-detail tr")].some(row => row.textContent.includes(words)), "on the run row");
  clean(page);
});

scenario("toolbox visibly stays untested without a PASS cell", async () => {
  const state = launchable(world());
  const run = manualRun();
  state.runs = [run];
  state.view = copy(fx.view);
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/tools");
  await page.advance(0);
  const label = () => one(page, "#campaign-detail .rs-toolbox-acceptance").textContent;
  assert.equal(label(), "", "an untested toolbox says nothing (E6), and never claims a PASS");
  state.view.toolbox.acceptance = {
    status: "UNTESTED", result: "BLOCKED", cell: null, revision: null,
    scope: "NAMED_CELL_REVISION_ONLY", evidence: null,
  };
  await refresh(page);
  assert.equal(label(), "", "an untested toolbox says nothing (E6), and never claims a PASS");
  clean(page);
});

// ---- 1. Redraw only on change; never under a hand. ----
scenario("a refresh with nothing new replaces no element of the launch wizard", async () => {
  const state = launchable(world());
  const page = await open(state);
  await wizardTo(page, "review");
  const watched = [
    ...all(page, "#wizard-steps button"), ...all(page, "#wizard-challenges input"), ...all(page, "#research-selects input"),
    ...all(page, "#wizard-model *"), ...all(page, "#wizard-compute *"), ...all(page, "#wizard-review dd"), ...all(page, "#wizard-missing li"),
    ...all(page, "#research-review *"), ...all(page, "#overview-active *"), ...all(page, "#launchpad-strip button"),
  ];
  assert.ok(watched.length > 30, "the wizard is drawn");
  const before = page.doc.mutations;
  page.doc.trace = [];
  for (let i = 0; i < 6; i++) await refresh(page);
  for (const node of watched) assert.ok(node.isConnected, "kept: " + node.tagName + " " + node.textContent.slice(0, 40));
  // Six refreshes of identical data change nothing at all on the page.
  assert.equal(page.doc.mutations, before, "no DOM change from refreshes that brought nothing new: " + [...new Set(page.doc.trace)].join(" | "));
  clean(page);
});

scenario("a click pressed while a refresh redraws its list still lands", async () => {
  const state = launchable(world());
  const run = copy(fx.run);
  state.runs = [run];
  state.view = copy(fx.view);
  const page = await open(state);
  page.go("#campaigns");
  await page.advance(0);
  const card = one(page, "#research-runs a.campaign-card");
  // The campaign moves while the person presses its card: the press holds it.
  run.attempted_experiments = (run.attempted_experiments || 0) + 1;
  const landed = await page.press(card, REFRESH);
  assert.ok(landed, "the pressed card was not replaced under the press");
  assert.equal(page.window.location.hash, "#campaigns/" + encodeURIComponent(run.id) + "/live");
  // Back on the list, it is redrawn with the new count once nothing holds it.
  page.go("#campaigns");
  await refresh(page);
  assert.match(page.text("research-runs"), new RegExp("Attempts: " + run.attempted_experiments));
  clean(page);
});

scenario("a hovered control waits; it is redrawn once the pointer leaves", async () => {
  const state = launchable(world());
  const run = copy(fx.run);
  state.runs = [run];
  state.view = copy(fx.view);
  const page = await open(state);
  page.go("#campaigns");
  await page.advance(0);
  const card = one(page, "#research-runs a.campaign-card");
  page.hover(card);
  run.attempted_experiments = (run.attempted_experiments || 0) + 5;
  await refresh(page);
  assert.ok(card.isConnected, "hovered: not redrawn");
  page.unhover();
  await refresh(page);
  assert.ok(!card.isConnected, "left: redrawn with the new data");
  assert.match(page.text("research-runs"), new RegExp("Attempts: " + run.attempted_experiments));
  clean(page);
});

scenario("a resting pointer holds a redraw back only briefly", async () => {
  const state = launchable(world());
  const run = copy(fx.run);
  state.runs = [run];
  state.view = copy(fx.view);
  const page = await open(state);
  page.go("#campaigns");
  await page.advance(0);
  // An agent's pointer, left on the card it last clicked: `:hover` holds the
  // whole card, and with it the list.
  const card = one(page, "#research-runs a.campaign-card");
  page.hover(card.querySelector("h3"));
  run.state = "PAUSED";
  await refresh(page);
  assert.ok(card.isConnected, "held while the pointer rests on it");
  for (let i = 0; i < 3; i++) await refresh(page);
  assert.match(page.text("research-runs"), /PAUSED/, "shown within the hold's bound, the pointer still resting");
  // The same for the campaign's header, under a pointer resting on Export.
  page.go("#campaigns/" + run.id + "/live");
  await page.advance(0);
  page.hover([...all(page, "#campaign-detail .rs-head button")].find(b => b.textContent === "Export"));
  state.view.campaign.state = "PAUSED";
  for (let i = 0; i < 6; i++) await refresh(page);
  assert.match(page.text(one(page, "#campaign-detail .rs-meta")), /PAUSED/);
  page.unhover();
  clean(page);
});

scenario("a message being written survives new events and replies", async () => {
  const state = launchable(world());
  state.runs = [copy(fx.run)];
  state.view = copy(fx.view);
  const page = await open(state);
  page.go("#campaigns/" + fx.run.id + "/live");
  await page.advance(0);
  const box = one(page, "#campaign-detail [data-part=compose] textarea");
  await page.type(box, "Try the wider network next");
  box.blur();
  const events = one(page, "#campaign-detail [data-part=recent] ol");
  // New operations and a reply arrive.
  state.view.events.operations.push({id: "op-new", phase: "practice", state: "RESERVED"});
  state.view.events.total += 1;
  const thread = state.view.conversation.thread;
  thread[thread.length - 1].replies.push({by: "your_agent", sequence: 999, text: "On it."});
  await page.advance(3100);
  await refresh(page);
  assert.ok(box.isConnected && box.value === "Try the wider network next", "the draft is untouched");
  assert.ok(!events.isConnected, "recent events were redrawn");
  assert.match(page.text(one(page, "#campaign-detail [data-part=talk]")), /On it\./);
  clean(page);
});

// ---- 2. The Model step passes with setup's model. ----
// Carbon's agent: Graphite where the controller offers it (it replaced the
// autonomous agent for new launches), the autonomous agent before.
const carbonAgent = caps => caps.agents.choices.some(choice => choice.launch_agent === "graphite") ? "graphite" : "autonomous";
scenario("a provider listing no models offers and preselects setup's model", async () => {
  const agent = carbonAgent(fx.caps_setup_model);
  const state = launchable(world({caps: copy(fx.caps_setup_model), options: copy(fx.options_setup_model)}), agent);
  const page = await open(state);
  await wizardTo(page, "model", agent);
  const choice = fx.caps_setup_model.model.setup_choice;
  const radio = byValue(page, "#wizard-model input", choice.provider_id + "/" + choice.model_id);
  assert.ok(radio.checked, "setup's model is preselected");
  assert.match(radio.parentNode.textContent, /your setup choice/);
  assert.equal(page.$("wizard-next").disabled, false, page.text("wizard-next-reason"));
  await throughLaunch(page);
  state.script.push({match: r => r.path === "/api/v1/research" && r.method === "POST", answer: {body: {id: "c".repeat(32)}}});
  await page.press(page.$("research-launch"));
  const sent = lastPost(state, "/api/v1/research").body;
  assert.equal(sent.model_provider, choice.provider_id);
  assert.equal(sent.model, choice.model_id);
  clean(page);
});

// LAUNCHPAD-PAGE-USABILITY-01 (C3): the Model step offers the optional
// output cap, shows the chosen model's default, mirrors the runner's bounds,
// and sends model_settings.max_output_tokens only when one is set.
scenario("the model step offers an output cap with the model's default and sends it", async () => {
  const agent = carbonAgent(fx.caps_setup_model);
  const state = launchable(world({caps: copy(fx.caps_setup_model), options: copy(fx.options_setup_model)}), agent);
  const page = await open(state);
  await wizardTo(page, "model", agent);
  const choice = fx.caps_setup_model.model.setup_choice;
  const cap = fx.caps_setup_model.model.output_cap;
  const fallback = cap.defaults[choice.provider_id][choice.model_id].max_output_tokens;
  assert.equal(page.$("wizard-output").hidden, false, "the cap is offered with a model chosen");
  const input = page.$("wizard-max-output");
  assert.equal(input.placeholder, "Default: " + fallback);
  assert.equal(input.min, String(cap.bounds[0]));
  assert.equal(input.max, String(cap.bounds[1]));
  assert.match(page.text("wizard-output-note"), new RegExp("Default for " + choice.model_id.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&") + ": " + fallback.toLocaleString("en-US") + " tokens"));
  // Outside the runner's bounds: the step does not pass, and says why.
  for (const bad of [String(cap.bounds[0] - 1), String(cap.bounds[1] + 1), "1.5"]) {
    await page.type(input, bad);
    assert.equal(page.$("wizard-next").disabled, true, bad);
    assert.match(page.text("wizard-next-reason"), /Fix the output cap: max output tokens must be a whole number from 256 up/);
  }
  await page.type(input, "4096");
  assert.equal(page.$("wizard-next").disabled, false, page.text("wizard-next-reason"));
  await throughLaunch(page);
  assert.match(page.text("wizard-review"), /Max output4,096 tokens per reply, your cap/);
  state.script.push({match: r => r.path === "/api/v1/research" && r.method === "POST", answer: {body: {id: "d".repeat(32)}}});
  await page.press(page.$("research-launch"));
  const sent = lastPost(state, "/api/v1/research").body;
  assert.equal(sent.model_provider, choice.provider_id);
  assert.equal(sent.model, choice.model_id);
  assert.deepEqual(sent.model_settings, {max_output_tokens: 4096});
  // Blank is the model's default: no model_settings is sent.
  await wizardTo(page, "model", agent);
  await page.type(page.$("wizard-max-output"), "");
  await throughLaunch(page);
  state.script.push({match: r => r.path === "/api/v1/research" && r.method === "POST", answer: {body: {id: "e".repeat(32)}}});
  await page.press(page.$("research-launch"));
  assert.equal("model_settings" in lastPost(state, "/api/v1/research").body, false);
  clean(page);
});

// Owner direction 2026-10-21 ("just enable them"): a model whose provider's
// public list publishes its maximum output defaults to that figure, and the
// page names the list and when setup read it; a model with no published
// maximum says so and asks the miner to set it.
scenario("the model step names a provider-published default, or asks for one", async () => {
  const caps = fx.caps_published_limits;
  const agent = carbonAgent(caps);
  const choice = caps.model.setup_choice;
  const shown = caps.model.output_cap.defaults[choice.provider_id][choice.model_id];
  assert.equal(shown.basis, "provider_published_live");
  assert.equal(shown.max_output_tokens, 65535);
  const state = launchable(world({caps: copy(caps), options: copy(fx.options_setup_model)}), agent);
  const page = await open(state);
  await wizardTo(page, "model", agent);
  assert.equal(page.$("wizard-max-output").placeholder, "Default: 65535");
  const note = page.text("wizard-output-note");
  assert.match(note, /65,535 tokens \(this model's maximum as its provider's model list published it, https:\/\/llm\.chutes\.ai\/v1\/models, read 2026-10-21T09:30:00Z\)/);
  assert.doesNotMatch(note, /no published maximum/);
  clean(page);
  // Setup's model with nothing published: the conservative cap, said plainly.
  const other = carbonAgent(fx.caps_setup_model);
  const plain = await open(launchable(world({caps: copy(fx.caps_setup_model), options: copy(fx.options_setup_model)}), other));
  await wizardTo(plain, "model", other);
  assert.match(plain.text("wizard-output-note"), /2,048 tokens \(Carbon has no published maximum for this model, so the conservative cap\)/);
  assert.match(plain.text("wizard-output-note"), /Carbon has no published maximum for this model: set the model's own maximum here if you know it\./);
  clean(plain);
});

// M1 rehearsal 2026-10-21: the Model step offers the optional provider call
// timeout beside the output cap, with the controller's bounds and default
// (model_provider's TIMEOUT_DEFAULT_V2, 600 s), and sends
// model_settings.timeout_seconds only when the miner typed one.
scenario("the model step offers a provider call timeout with its default and sends it", async () => {
  const agent = carbonAgent(fx.caps_setup_model);
  const state = launchable(world({caps: copy(fx.caps_setup_model), options: copy(fx.options_setup_model)}), agent);
  const page = await open(state);
  await wizardTo(page, "model", agent);
  const choice = fx.caps_setup_model.model.setup_choice;
  const timeout = fx.caps_setup_model.model.call_timeout;
  // No Carbon maximum for a miner's timeout (limits row #8).
  assert.deepEqual(timeout.bounds, [10, 2 ** 31 - 1]);
  assert.equal(timeout.default, 600);
  assert.equal(page.$("wizard-timeout").hidden, false, "the timeout is offered with a model chosen");
  assert.match(page.text("wizard-timeout"), /Provider call timeout \(seconds\)/);
  const input = page.$("wizard-timeout-seconds");
  assert.equal(input.placeholder, "Default: 600");
  assert.equal(input.min, String(timeout.bounds[0]));
  assert.equal(input.max, String(timeout.bounds[1]));
  assert.match(page.text("wizard-timeout-note"), /^Default: 600 seconds, or half your elapsed limit where that is shorter\./);
  assert.match(page.text("wizard-timeout-note"), /New calls stop when less than the timeout remains of your elapsed limit/);
  // Outside the runner's bounds: the step does not pass, and says why.
  for (const bad of [String(timeout.bounds[0] - 1), String(timeout.bounds[1] + 1), "1.5"]) {
    await page.type(input, bad);
    assert.equal(page.$("wizard-next").disabled, true, bad);
    assert.match(page.text("wizard-next-reason"), /Fix the provider call timeout: the provider call timeout must be a whole number of seconds from 10 up, or leave it blank for the default\./);
    assert.match(page.text("wizard-timeout-note"), /^Not valid: /);
  }
  await page.type(input, "300");
  assert.equal(page.$("wizard-next").disabled, false, page.text("wizard-next-reason"));
  await throughLaunch(page);
  assert.match(page.text("wizard-review"), /Call timeout300 seconds per provider call, your timeout/);
  state.script.push({match: r => r.path === "/api/v1/research" && r.method === "POST", answer: {body: {id: "f".repeat(32)}}});
  await page.press(page.$("research-launch"));
  const sent = lastPost(state, "/api/v1/research").body;
  assert.equal(sent.model_provider, choice.provider_id);
  assert.deepEqual(sent.model_settings, {timeout_seconds: 300});
  // Blank is the default: the review says so and nothing is sent.
  await wizardTo(page, "model", agent);
  await page.type(page.$("wizard-timeout-seconds"), "");
  await throughLaunch(page);
  assert.match(page.text("wizard-review"), /Call timeoutNot set: 600 seconds per provider call, the default\. New calls stop when less than the timeout remains of your elapsed limit/);
  state.script.push({match: r => r.path === "/api/v1/research" && r.method === "POST", answer: {body: {id: "0".repeat(32)}}});
  await page.press(page.$("research-launch"));
  assert.equal("model_settings" in lastPost(state, "/api/v1/research").body, false);
  // An elapsed limit shorter than the default bounds it, as the runner does.
  page.window.CarbonControlCenter.goWizard("limits");
  await page.advance(0);
  await page.press(page.$("path-advanced"));
  await page.type(page.$("budget-elapsed"), "300");
  page.window.CarbonControlCenter.goWizard("review");
  await page.advance(0);
  assert.match(page.text("wizard-review"), /Call timeoutNot set: 150 seconds per provider call, the default \(half your elapsed limit\)\. New calls stop/);
  clean(page);
});

// ---- 3. A pending launch: kept only while its outcome is unknown. ----
scenario("a definite refusal clears the pending launch; a lost answer keeps it", async () => {
  const state = launchable(world());
  const page = await open(state);
  await wizardTo(page, "launch");
  const storage = page.window.sessionStorage;
  state.script.push({match: r => r.path === "/api/v1/research" && r.method === "POST", answer: {status: 409, body: {error: "challenge_retired"}}});
  await page.press(page.$("research-launch"));
  assert.equal(storage.getItem("carbon.launchpad.pending-research.v1"), null, "a refusal holds nothing");
  assert.match(page.text("message"), /Research launch refused: challenge retired/);
  assert.ok(page.$("research-discard").hidden && page.$("research-pending").hidden);
  // A lost answer: kept, with Retry and Discard.
  state.script.push({match: r => r.path === "/api/v1/research" && r.method === "POST", answer: {network: true}});
  await page.press(page.$("research-launch"));
  const held = JSON.parse(storage.getItem("carbon.launchpad.pending-research.v1"));
  assert.ok(held && held.key && held.unknown === true);
  assert.match(page.text("message"), /Research launch not confirmed/);
  assert.ok(!page.$("research-discard").hidden && !page.$("research-pending").hidden);
  assert.equal(page.text("research-launch"), "Retry the launch with these choices");
  // A refusal now (the review moved on) keeps the key: the first may have
  // been recorded. The retry after it carries the current review.
  state.script.push({match: r => r.path === "/api/v1/research" && r.method === "POST", answer: {status: 409, body: {error: "research_review_changed"}}});
  await page.press(page.$("research-launch"));
  assert.equal(JSON.parse(storage.getItem("carbon.launchpad.pending-research.v1")).key, held.key, "the key is kept after an unknown outcome");
  assert.match(page.text("message"), /may still have been recorded/);
  state.preflight.review_digest = "review-now";
  await refresh(page);
  state.script.push({match: r => r.path === "/api/v1/research" && r.method === "POST", answer: {body: {id: "d".repeat(32)}}});
  await page.press(page.$("research-launch"));
  const sent = lastPost(state, "/api/v1/research");
  assert.equal(sent.key, held.key, "the retry is the same request key");
  assert.equal(sent.body.review_digest, "review-now", "the retry carries the current review, not the stale body");
  assert.equal(storage.getItem("carbon.launchpad.pending-research.v1"), null);
  assert.equal(page.window.location.hash, "#campaigns/" + "d".repeat(32) + "/live");
  clean(page);
});

scenario("a retry sends the current choices; Discard lets the launch go", async () => {
  const state = launchable(world());
  const page = await open(state);
  await wizardTo(page, "limits");
  state.script.push({match: r => r.path === "/api/v1/research" && r.method === "POST", answer: {timeout: true}});
  await page.press(page.$("wizard-next"));
  await page.press(page.$("wizard-next"));
  await page.press(page.$("research-launch"));
  const first = lastPost(state, "/api/v1/research");
  assert.equal(first.body.budget, undefined);
  // Change the limits, then retry: the body is today's, the key the same.
  page.window.CarbonControlCenter.goWizard("limits");
  await page.advance(0);
  await page.press(page.$("path-advanced"));
  await page.type(page.$("budget-elapsed"), "600");
  page.window.CarbonControlCenter.goWizard("launch");
  await page.advance(0);
  state.script.push({match: r => r.path === "/api/v1/research" && r.method === "POST", answer: {status: 503, body: {error: "registration_unreadable"}}});
  await page.press(page.$("research-launch"));
  const second = lastPost(state, "/api/v1/research");
  assert.equal(second.key, first.key);
  assert.deepEqual(second.body.budget, {elapsed_seconds: 600});
  // Discard: gone, and the next launch has a new key.
  await page.press(page.$("research-discard"));
  assert.equal(page.window.sessionStorage.getItem("carbon.launchpad.pending-research.v1"), null);
  assert.ok(page.$("research-discard").hidden);
  state.script.push({match: r => r.path === "/api/v1/research" && r.method === "POST", answer: {status: 409, body: {error: "research_launch_replay_conflict"}}});
  await page.press(page.$("research-launch"));
  assert.notEqual(lastPost(state, "/api/v1/research").key, first.key);
  clean(page);
});

scenario("a launch answered as a replay conflict is spent and points to the campaign", async () => {
  const state = launchable(world());
  const storage = new Storage();
  storage.setItem("carbon.launchpad.pending-research.v1", JSON.stringify({key: "k".repeat(36), body: {agent: "none"}}));
  const page = await open(state, {sessionStorage: storage});
  await wizardTo(page, "launch");
  assert.ok(!page.$("research-discard").hidden, "a launch held from before this page loaded is unconfirmed");
  state.script.push({match: r => r.path === "/api/v1/research" && r.method === "POST", answer: {status: 409, body: {error: "research_launch_replay_conflict"}}});
  await page.press(page.$("research-launch"));
  assert.equal(lastPost(state, "/api/v1/research").key, "k".repeat(36));
  assert.equal(storage.getItem("carbon.launchpad.pending-research.v1"), null);
  assert.match(page.text("message"), /earlier launch was recorded/);
  clean(page);
});

// ---- 4. A refusal is shown; a submit is "submitted" only once admitted. ----
function manualRun() {
  const run = copy(fx.run);
  Object.assign(run, {selects: "miner", state: "READY", journey: {submitted_epochs: [], final_exams_remaining: 2, frozen_awaiting_submission: true}});
  return run;
}
scenario("a submit says started, then refused with what to do", async () => {
  const state = launchable(world());
  const run = manualRun();
  state.runs = [run];
  state.view = copy(fx.view);
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/submission");
  await page.advance(0);
  state.script.push({match: r => r.path === "/api/v1/operations/submit", answer: () => ({body: {...run, state: "SUBMITTING"}})});
  run.state = "SUBMITTING";
  await page.press(one(page, "#journey-submit-" + run.id));
  assert.doesNotMatch(page.text("message"), /Submitted for the DEVELOPMENT comparison/);
  assert.match(page.text("message"), /Submit started/);
  assert.match(page.text(one(page, "#campaign-detail [data-operation]")), /Submitting your frozen candidate/);
  // The controller records a refusal: shown with its next action.
  Object.assign(run, {state: "READY", last_refusal: {code: "registration_required", next_action: "Register your hotkey, then submit again.", at: 1800000100}});
  await refresh(page);
  await refresh(page);
  assert.match(page.text("message"), /Not done: registration required\. Register your hotkey/);
  const banner = one(page, "#campaign-detail [data-part=attention] .refusal-note");
  assert.match(banner.textContent, /Refused: registration required/);
  assert.match(banner.textContent, /What to do: Register your hotkey/);
  assert.equal(one(page, "#campaign-detail [data-part=attention] a.button").getAttribute("href"), "#setup/register");
  assert.doesNotMatch(page.text("campaign-detail"), /Submitted for the DEVELOPMENT comparison/);
  clean(page);
});

// Owner, 6 Nov: a submit the validator QUEUED was accepted and waits for a
// verdict. The page never calls that "Refused" or "Not done", and its note
// is not drawn as an error.
scenario("a queued submit says submitted and waiting, never refused", async () => {
  const state = launchable(world());
  const run = manualRun();
  state.runs = [run];
  state.view = copy(fx.view);
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/submission");
  await page.advance(0);
  state.script.push({match: r => r.path === "/api/v1/operations/submit", answer: () => ({body: {...run, state: "SUBMITTING"}})});
  run.state = "SUBMITTING";
  await page.press(one(page, "#journey-submit-" + run.id));
  await page.advance(0);
  Object.assign(run, {state: "READY", last_refusal: {code: "evaluation_queued", operation: "submit", intake_outcome: "QUEUED", next_action: "The validator queued your submission and has no verdict yet.", at: 1800000100}});
  await refresh(page);
  await refresh(page);
  assert.match(page.text("message"), /Submitted, waiting for the validator's verdict/);
  assert.doesNotMatch(page.text("message"), /Refused|Not done/);
  const note = one(page, "#campaign-detail [data-part=attention] .refusal-note");
  assert.match(note.textContent, /Submitted, waiting for the validator's verdict \(submit\)/);
  assert.doesNotMatch(note.textContent, /Refused/);
  assert.match(note.getAttribute("class"), /queued-note/);
  clean(page);
});

// LAUNCHPAD-PAGE-USABILITY-01 (C10): with no validator intake for the
// campaign's Challenge, the Submission form says so before a submit, with what
// still works and the next step; a refused submit shows the controller's next
// step, not only its code.
scenario("with no evaluation endpoint the submission says what works and what to do", async () => {
  const state = launchable(world());
  const run = manualRun();
  state.runs = [run];
  state.view = copy(fx.view);
  // The real prelaunch review: Carbon publishes no endpoint for the run's
  // Challenge, and this profile names none.
  state.preflight.review = copy(fx.review);
  const item = state.preflight.review.evaluation_endpoints.challenges.find(entry => entry.challenge_id === run.challenge.id);
  assert.ok(item, "the review lists the run's Challenge");
  assert.equal(item.status, "NONE_PUBLISHED");
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/submission");
  await page.advance(0);
  const note = one(page, "#campaign-detail .evaluation-unavailable");
  assert.equal(note.dataset.evaluation, "NONE_PUBLISHED");
  assert.match(note.textContent, /Evaluation is unavailable for this Challenge today: no grading address is saved in your settings, and none is published for it yet\./);
  assert.match(note.textContent, /What you can do now: practise, observe, freeze a candidate, and stop or pause this campaign\./);
  assert.match(note.textContent, /Next: Carbon has not published an evaluation endpoint for .* yet, so there is nothing for you to fix/);
  assert.equal(note.querySelector("a").getAttribute("href"), "#setup/review");
  // The submit is still sent: the controller decides, and its next step shows.
  state.script.push({match: r => r.path === "/api/v1/operations/submit", answer: {status: 409, body: {error: "evaluation_unavailable", next_step: "Your frozen candidate is kept, but it cannot be evaluated yet."}}});
  await page.press(one(page, "#journey-submit-" + run.id));
  assert.match(page.text("message"), /Refused: evaluation unavailable\. Next: Your frozen candidate is kept, but it cannot be evaluated yet\./);
  // A configured intake: no such note.
  Object.assign(item, {status: "INTAKE_CONFIGURED", source: "YOURS", next_step: undefined});
  await refresh(page);
  await refresh(page);
  assert.equal(all(page, "#campaign-detail .evaluation-unavailable").length, 0);
  clean(page);
});

scenario("a submit says submitted only when the record shows it admitted", async () => {
  const state = launchable(world());
  const run = manualRun();
  state.runs = [run];
  state.view = copy(fx.view);
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/submission");
  await page.advance(0);
  state.script.push({match: r => r.path === "/api/v1/operations/submit", answer: () => ({body: {...run, state: "SUBMITTING"}})});
  run.state = "SUBMITTING";
  await page.press(one(page, "#journey-submit-" + run.id));
  await refresh(page);
  assert.doesNotMatch(page.text("campaign-detail"), /Submitted for the DEVELOPMENT comparison/);
  Object.assign(run, {state: "READY", journey: {submitted_epochs: [1], final_exams_remaining: 1, frozen_awaiting_submission: false}});
  await refresh(page);
  await refresh(page);
  assert.match(page.text("message"), /Submitted for the DEVELOPMENT comparison/);
  assert.match(page.text(one(page, "#campaign-detail [data-operation]")), /Submitted for the DEVELOPMENT comparison/);
  clean(page);
});

scenario("a lost submit that ran lets its key go: the next epoch's submit is a new request", async () => {
  const state = launchable(world());
  const run = manualRun();
  state.runs = [run];
  state.view = copy(fx.view);
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/submission");
  await page.advance(0);
  state.script.push({match: r => r.path === "/api/v1/operations/submit", answer: {timeout: true}});
  await page.press(one(page, "#journey-submit-" + run.id));
  const first = lastPost(state, "/api/v1/operations/submit").body.idempotency_key;
  assert.match(page.text("message"), /Not confirmed: .*same key/);
  assert.ok(one(page, "#journey-discard-submit-" + run.id), "a held submit can be let go");
  // The controller ran it: epoch 1 is submitted, and its key is spent.
  Object.assign(run, {journey: {submitted_epochs: [1], final_exams_remaining: 1, frozen_awaiting_submission: false}});
  await refresh(page);
  assert.equal(all(page, "#journey-discard-submit-" + run.id).length, 0, "the record shows how it ended");
  assert.equal(page.window.sessionStorage.getItem("carbon.launchpad.pending-operation.v1"), "{}");
  // The next candidate is frozen, then submitted: a new request, dispatched.
  state.script.push({match: r => r.path === "/api/v1/operations/freeze_candidate", answer: () => ({body: {...run, state: "FREEZING"}})});
  await page.press(one(page, "#journey-freeze-" + run.id));
  run.journey = {submitted_epochs: [1], final_exams_remaining: 1, frozen_awaiting_submission: true};
  await refresh(page);
  state.script.push({match: r => r.path === "/api/v1/operations/submit", answer: () => ({body: {...run, state: "SUBMITTING"}})});
  await page.press(one(page, "#journey-submit-" + run.id));
  assert.notEqual(lastPost(state, "/api/v1/operations/submit").body.idempotency_key, first, "never epoch 1's key");
  clean(page);
});

scenario("a retried submit answered after its work finished reads as submitted", async () => {
  const state = launchable(world());
  const run = manualRun();
  state.runs = [run];
  state.view = copy(fx.view);
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/submission");
  await page.advance(0);
  state.script.push({match: r => r.path === "/api/v1/operations/submit", answer: {timeout: true}});
  await page.press(one(page, "#journey-submit-" + run.id));
  const first = lastPost(state, "/api/v1/operations/submit").body.idempotency_key;
  // The retry's answer is slow; meanwhile the record shows the epoch
  // submitted. The answer is a replay of that finished work.
  let release;
  state.script.push({match: r => r.path === "/api/v1/operations/submit", answer: () => new Promise(resolve => { release = resolve; })});
  await page.press(one(page, "#journey-submit-" + run.id));
  assert.equal(lastPost(state, "/api/v1/operations/submit").body.idempotency_key, first, "the same request, under its key");
  Object.assign(run, {journey: {submitted_epochs: [1], final_exams_remaining: 1, frozen_awaiting_submission: false}});
  await refresh(page);
  release({body: copy(run)});
  await page.advance(0);
  await refresh(page);
  assert.match(page.text("message"), /Submitted for the DEVELOPMENT comparison/);
  assert.doesNotMatch(page.text("campaign-detail"), /without the change it was for/);
  clean(page);
});

scenario("an edited retry is a new request under a new key, said so; Discard lets one go", async () => {
  const state = launchable(world());
  const run = manualRun();
  run.journey.frozen_awaiting_submission = false;
  state.runs = [run];
  state.view = copy(fx.view);
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/experiments");
  await page.advance(0);
  const practice = () => one(page, "#journey-practice-" + run.id);
  const key = () => lastPost(state, "/api/v1/operations/practice").body.idempotency_key;
  await page.type(one(page, "#journey-hypothesis-" + run.id), "a wider network");
  state.script.push({match: r => r.path === "/api/v1/operations/practice", answer: {network: true}});
  await page.press(practice());
  const first = key();
  // The same values again: the same key.
  state.script.push({match: r => r.path === "/api/v1/operations/practice", answer: {status: 503, body: {error: "registration_unreadable"}}});
  await page.press(practice());
  assert.equal(key(), first);
  // Edited: a new request, under a new key, and the page says so.
  await page.type(one(page, "#journey-hypothesis-" + run.id), "a deeper network");
  state.script.push({match: r => r.path === "/api/v1/operations/practice", answer: () => ({body: {...run, state: "PRACTICING"}})});
  await page.press(practice());
  const second = key();
  assert.notEqual(second, first);
  assert.match(page.text("message"), /went as a new request under a new key/);
  // Another lost practice, let go by Discard: the next one is new.
  await refresh(page);
  state.script.push({match: r => r.path === "/api/v1/operations/practice", answer: {timeout: true}});
  await page.press(practice());
  const third = key();
  assert.notEqual(third, second);
  await page.press(one(page, "#journey-discard-practice-" + run.id));
  assert.equal(all(page, "#journey-discard-practice-" + run.id).length, 0);
  assert.match(page.text("message"), /Discarded/);
  state.script.push({match: r => r.path === "/api/v1/operations/practice", answer: () => ({body: {...run, state: "PRACTICING"}})});
  await page.press(practice());
  assert.notEqual(key(), third);
  clean(page);
});

scenario("a campaign without last_refusal shows no refusal", async () => {
  const state = launchable(world());
  state.runs = [copy(fx.run)];
  state.view = copy(fx.view);
  const page = await open(state);
  page.go("#campaigns/" + fx.run.id + "/live");
  await page.advance(0);
  assert.equal(all(page, "#campaign-detail .refusal-note").length, 0);
  clean(page);
});

// ---- 5. Reconcile in reach whenever the state needs it. ----
// The page offers what the controller publishes (slice C's `recovery`), and
// each state's documents are the controller's own for that state
// (fx.recovering: the observe row with `supervisor.recovery_actions`, and the
// campaign view built for that state by the real campaign-view code), so a
// state is never paired with another state's recovery. The controller offers
// Reconcile for each of these states (the lead's W3 contract; review repair).
const LABELS = {reconcile: "Reconcile", resume: "Resume", stop: "Stop"};
for (const stateName of ["RECONCILIATION_REQUIRED", "INTERRUPTED", "PAUSE_REQUESTED"]) {
  scenario("the control bar offers what " + stateName + " needs, with why", async () => {
    const real = fx.recovering[stateName];
    const offered = real.view.recovery.map(item => item.action);
    assert.ok(offered.includes("reconcile"), "the controller offers Reconcile for " + stateName + ": " + offered);
    assert.deepEqual(real.run.recovery, real.view.recovery, "the list row and the view agree");
    const state = launchable(world());
    const run = copy(real.run);
    state.runs = [run];
    state.view = copy(real.view);
    const page = await open(state);
    page.go("#campaigns/" + run.id + "/live");
    await page.advance(0);
    // The one control bar is the campaign header's: the page's controls are
    // drawn there once, and the Live tab's Now card draws none.
    const bar = "#campaign-detail [data-part=head]";
    assert.equal(all(page, "#campaign-detail [data-part=now] [data-action]").length, 0, "no second set of controls");
    // Each action the controller offers is in the bar, ready, and the first
    // way forward is the one primary button.
    for (const action of offered) {
      const button = one(page, bar + " [data-action=" + action + "]");
      assert.equal(button.disabled, false, action);
      assert.equal(button.classList.contains("primary"), action === offered[0] && action !== "stop", action);
    }
    assert.equal(all(page, bar + " .primary").length, 1, "one primary button");
    // Reconcile is there, once, ready.
    assert.equal(all(page, bar + " [data-action=reconcile]").length, 1);
    const button = one(page, bar + " [data-action=reconcile]");
    assert.equal(button.disabled, false);
    // Why, naming the way forward and Reconcile.
    const attention = page.text(one(page, "#campaign-detail [data-part=attention]"));
    assert.match(attention, /Needs attention/);
    assert.ok(attention.includes(LABELS[offered[0]]), "why names the way forward: " + attention);
    if (offered[0] === "reconcile") assert.match(attention, /Reconcile/, "why says what Reconcile is for: " + attention);
    if (stateName === "INTERRUPTED") {
      assert.match(attention, /stopped mid-step/, "says only that it stopped: " + attention);
      assert.doesNotMatch(attention, /Nothing is lost|restarted|slept/, "no guessed cause and no promise: " + attention);
    }
    await page.press(button);
    assert.ok(state.posted.some(entry => entry.path === "/api/v1/research/" + run.id + "/reconcile"));
    clean(page);
  });
}
scenario("a controller that publishes no recovery list gets Reconcile from the state, with why", async () => {
  // A controller before slice C: the page reads the state itself.
  for (const name of Object.keys(fx.recovering)) {
    const state = launchable(world());
    const run = copy(fx.recovering[name].run);
    delete run.recovery;
    state.runs = [run];
    state.view = copy(fx.recovering[name].view);
    delete state.view.recovery;
    const page = await open(state);
    page.go("#campaigns/" + run.id + "/live");
    await page.advance(0);
    const button = one(page, "#campaign-detail [data-part=head] [data-action=reconcile]");
    assert.equal(button.disabled, false, name);
    assert.match(page.text(one(page, "#campaign-detail [data-part=attention]")), /Needs attention/, name);
    await page.press(button);
    assert.ok(state.posted.some(entry => entry.path === "/api/v1/research/" + run.id + "/reconcile"), name);
    clean(page);
  }
});
scenario("a healthy campaign's control bar keeps Export under More and draws no control that cannot apply", async () => {
  const state = launchable(world());
  state.runs = [copy(fx.run)];
  state.view = copy(fx.view);
  const page = await open(state);
  page.go("#campaigns/" + fx.run.id + "/live");
  await page.advance(0);
  assert.equal(all(page, "#campaign-detail [data-part=now] [data-action]").length, 0);
  assert.equal(all(page, "#campaign-detail .rs-head [data-action=reconcile]").length, 0, "Reconcile is not drawn when the controller says it cannot apply");
  assert.equal(all(page, "#campaign-detail .rs-more [data-action=export]").length, 1);
  assert.equal(all(page, "#campaign-detail .rs-head .primary").length, 0, "a healthy campaign has no primary button");
  assert.equal(page.text(one(page, "#campaign-detail [data-part=attention]")), "");
  // No model call's outcome is unknown: nothing to settle is shown.
  assert.equal(one(page, "#campaign-detail [data-part=settlement]").hidden, true);
  clean(page);
});
scenario("a finished campaign with no practice result says so, never a bare Completed (Dana #9)", async () => {
  const state = launchable(world());
  state.runs = [{...copy(fx.run), state: "COMPLETED"}];
  state.view = copy(fx.view);
  state.view.campaign.state = "COMPLETED";
  state.view.graphite = null;
  state.view.tiles.practice_runs = {completed: 0, attempted: 1};
  const page = await open(state);
  page.go("#campaigns/" + fx.run.id + "/live");
  await page.advance(0);
  const banner = one(page, "#campaign-detail .rs-endstate");
  assert.match(page.text(banner), /Finished without a result/);
  assert.equal(all(page, "#campaign-detail .rs-endstate a").length, 1, "one fix button");
  assert.doesNotMatch(page.text(one(page, "#campaign-detail .rs-meta")), /Completed/i);
  clean(page);
});
scenario("a queued campaign with no frozen record can be reconciled without its view", async () => {
  const state = launchable(world());
  const run = {id: "e".repeat(32), state: "QUEUED", experiments: [], refusals: []};
  state.runs = [run];
  state.view = null;
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/live");
  await page.advance(0);
  // A fresh launch is QUEUED until its run thread creates its ledger: no
  // alarm at first, only once it has stayed so.
  assert.doesNotMatch(page.text("campaign-detail"), /never started here|Needs attention/);
  for (let i = 0; i < 21; i++) await refresh(page);
  assert.match(page.text("campaign-detail"), /never started here/);
  const button = one(page, "#campaign-detail [data-part=attention] [data-action=reconcile]");
  await page.press(button);
  assert.ok(state.posted.some(entry => entry.path === "/api/v1/research/" + run.id + "/reconcile"));
  // The Overview's card offers it too.
  page.go("#overview");
  await page.advance(0);
  assert.ok(one(page, "#active-campaign [data-action=reconcile]"));
  clean(page);
});
scenario("the controller's own recovery actions are offered when its record carries them", async () => {
  const state = launchable(world());
  // Slice C's record: admitted, nothing carrying it out, and what moves it.
  const run = {id: "e".repeat(32), state: "QUEUED", experiments: [], refusals: [], in_flight: null, recovery: [{action: "resume", operation: "resume"}, {action: "stop", operation: "halt"}]};
  state.runs = [run];
  state.view = null;
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/live");
  await page.advance(0);
  const attention = () => one(page, "#campaign-detail [data-part=attention]");
  assert.match(page.text(attention()), /nothing is carrying it out\. Resume dispatches it again/);
  assert.equal(all(page, "#campaign-detail [data-part=attention] [data-action=reconcile]").length, 0, "the controller did not ask for Reconcile");
  const resume = one(page, "#campaign-detail [data-part=attention] [data-action=resume]");
  assert.ok(resume.classList.contains("primary"));
  await page.press(resume);
  assert.ok(state.posted.some(entry => entry.path === "/api/v1/research/" + run.id + "/resume"));
  // Carried out again: nothing is needed, and nothing is said.
  Object.assign(run, {in_flight: {operation: "run", state: "RUNNING", since: 1800000000, supervisor_running: true}, recovery: []});
  await refresh(page);
  assert.equal(page.text(attention()), "");
  clean(page);
});
// What Reconcile settles (LP-PROD-W2), over a real campaign's documents
// (fx.reconciled: a model call answered by another model, so its outcome is
// unknown, published awaiting Reconcile and again once it settled it).
scenario("the campaign page says what Reconcile books before the press, and what it booked after", async () => {
  const {awaiting, settled} = fx.reconciled;
  const state = launchable(world());
  const run = copy(awaiting.run);
  state.runs = [run];
  state.view = copy(awaiting.view);
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/live");
  await page.advance(0);
  const panel = () => one(page, "#campaign-detail [data-part=settlement]");
  // Before: the call, what Reconcile books for it and that nothing is resent,
  // beside the Reconcile control; the line above says the same.
  const pending = awaiting.view.reconciliation.awaiting_settlement[0];
  assert.equal(panel().hidden, false);
  let text = page.text(panel());
  assert.ok(text.includes(pending.identity + " · Reconcile books $"), text);
  assert.match(text, /at its full reservation/);
  assert.match(text, /It resends nothing/);
  assert.ok(text.includes(awaiting.view.reconciliation.accounting), "the accounting rule is shown");
  assert.match(page.text(one(page, "#campaign-detail [data-part=attention]")), /books each model call whose outcome is unknown at its full reservation; it resends nothing/);
  // A press refused with the settlement's own step: the page says that step.
  const step = "a model call of this campaign is still being admitted or in flight; settle once it has ended";
  state.script.push({match: r => r.path === "/api/v1/research/" + run.id + "/reconcile", answer: {status: 409, body: {error: "call_in_flight", next_step: step}}});
  await page.press(one(page, "#campaign-detail [data-part=head] [data-action=reconcile]"));
  assert.match(page.text("message"), /call_in_flight/);
  assert.ok(page.text("message").includes("Next: " + step + "."), page.text("message"));
  // The press, answered as the controller answers it: the settled campaign.
  state.script.push({match: r => r.path === "/api/v1/research/" + run.id + "/reconcile", answer: () => {
    state.runs = [copy(settled.run)];
    state.view = copy(settled.view);
    return {body: settled.run};
  }});
  await page.press(one(page, "#campaign-detail [data-part=head] [data-action=reconcile]"));
  assert.ok(state.posted.some(entry => entry.path === "/api/v1/research/" + run.id + "/reconcile"));
  for (let i = 0; i < 3; i++) await refresh(page);
  // After: what it booked, why the outcome was unknown, and the caveat that
  // the booking is not a proven bound for a call another model answered.
  const done = settled.view.reconciliation.settled[0];
  assert.equal(panel().hidden, false);
  text = page.text(panel());
  assert.match(text, /Settled by Reconcile · booked \$/);
  assert.ok(text.includes(done.identity + " · " + done.reason.replaceAll("_", " ") + " · booked $"), text);
  assert.ok(done.caveat && text.includes(done.caveat), "the model caveat is shown: " + text);
  assert.ok(text.includes(settled.view.reconciliation.accounting));
  assert.doesNotMatch(text, /Reconcile books/, "nothing awaits settlement now");
  clean(page);
});

// ---- 6. The Tools tab: one key until answered, progress, readable text. ----
scenario("Tools: a submit retried after a timeout reuses its key and follows the record", async () => {
  const state = launchable(world());
  const run = manualRun();
  state.runs = [run];
  state.view = copy(fx.view);
  state.tools = {open: true, idle_close_seconds: 600, holds: "", tools: [], tasks: []};
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/tools");
  await page.advance(0);
  const submit = [...all(page, "#campaign-detail button")].find(b => b.textContent === "Close the tools and submit the candidate");
  assert.ok(submit, "the submit button is drawn");
  state.script.push({match: r => r.path === "/api/v1/operations/submit", answer: {timeout: true}});
  await page.press(submit);
  const first = lastPost(state, "/api/v1/operations/submit").body.idempotency_key;
  const line = one(page, "#campaign-detail .rs-workbench > p[role=status]");
  assert.match(line.textContent, /Not confirmed: .*same key/);
  // Reopen, retry: the same key, and progress from the record.
  await page.press([...all(page, "#campaign-detail button")].find(b => b.textContent === "Open the tools"));
  run.state = "SUBMITTING";
  state.script.push({match: r => r.path === "/api/v1/operations/submit", answer: () => ({body: {...run}})});
  await page.press([...all(page, "#campaign-detail button")].find(b => b.textContent === "Close the tools and submit the candidate"));
  assert.equal(lastPost(state, "/api/v1/operations/submit").body.idempotency_key, first, "one key until answered");
  await refresh(page);
  assert.match(line.textContent, /Submitting your frozen candidate/);
  assert.doesNotMatch(line.textContent, /\{|\}/, "readable text, not JSON");
  Object.assign(run, {state: "READY", journey: {submitted_epochs: [1], final_exams_remaining: 1, frozen_awaiting_submission: false}});
  await refresh(page);
  assert.match(line.textContent, /Submitted for the DEVELOPMENT comparison/);
  clean(page);
});

// ---- S22: a catalog version's Recipe box starts from its example and picks a backbone. ----
scenario("Tools: a catalog version's recipe box is prefilled and its backbone picker fills a recipe", async () => {
  const state = launchable(world());
  const run = manualRun();
  state.runs = [run];
  state.view = copy(fx.view);
  const catalog = fx.catalog_toolbox;
  state.view.toolbox = {...state.view.toolbox, examples: copy(catalog.examples), catalog: copy(catalog.catalog)};
  state.tools = {open: true, idle_close_seconds: 600, holds: "", tasks: [], tools: []};
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/tools");
  await page.advance(0);
  const box = [...all(page, "#campaign-detail textarea")].find(node => node.getAttribute("aria-label") === "Recipe JSON");
  assert.ok(box, "the recipe box is drawn");
  const example = catalog.examples[0];
  assert.equal(example.schema, "carbon.construction-recipe.v1");
  assert.deepEqual(JSON.parse(box.value), example, "prefilled with the version's registered example");
  const panel = box.closest("details");
  assert.match(page.text(panel), /Prefilled with the Challenge's registered example/);
  assert.doesNotMatch(page.text(panel), /registers no example recipe/);
  const picker = one(page, "#campaign-detail select[data-picker=backbone]");
  assert.equal(picker.options.length, catalog.catalog.length, "one choice per catalog entry");
  assert.ok(catalog.catalog.length > 1, "the version offers several backbones");
  assert.equal(picker.value, example.source.catalog_id, "the picker starts on the example's entry");
  const other = catalog.catalog.find(item => item.catalog_id !== example.source.catalog_id);
  await page.change(picker, other.catalog_id);
  assert.deepEqual(JSON.parse(box.value), other.recipe, "picking a backbone fills its catalog recipe");
  assert.equal(JSON.parse(box.value).source.catalog_id, other.catalog_id);
  // A practice refused before it started says its correction, not only the
  // generic reason every such refusal carries.
  const payload = {status: "REJECTED_BEFORE_DISPATCH", reason: "contract_incompatibility", detail: "Request does not satisfy the disclosed argument/recipe contract.",
    correction_code: "backend_not_served", field: "strategy", correction: "This host's practice serves only the backends listed below. Allowed here: neuralop.TFNO."};
  state.script.push({match: r => /^\/api\/v1\/tools\/[^/]+\/start$/.test(r.path), answer: {body: {ok: true, task: null, result: {content: [{type: "text", text: JSON.stringify({payload})}]}}}});
  await page.press([...all(page, "#campaign-detail button")].find(b => b.textContent === "Practice this recipe"));
  const sent = lastPost(state, "/api/v1/tools/" + encodeURIComponent(run.id) + "/start");
  assert.deepEqual(sent.body.arguments.strategy, other.recipe, "the picked recipe is what practice sends");
  const said = [...all(page, "#campaign-detail p.reason")].map(node => node.textContent).join("\n");
  assert.match(said, /Refused before it started: backend not served \(strategy\): This host's practice serves only/);
  assert.match(said, /Allowed here: neuralop\.TFNO\./);
  clean(page);
});

scenario("Tools: a result reads as lines of text", async () => {
  const state = launchable(world());
  state.runs = [copy(fx.run)];
  state.view = copy(fx.view);
  const page = await open(state);
  const readable = page.window.CarbonTools.readable;
  const text = readable({verdict: "submittable", findings: [{field: "width", ok: true}], cost: {trials: 1}, note: null, list: []});
  assert.equal(text, ["verdict: submittable", "findings:", "  -", "    field: width", "    ok: yes", "cost:", "  trials: 1", "note: none", "list: (none)"].join("\n"));
  clean(page);
});

scenario("Construction: a fresh Launchpad uses its offered direct session and pinned receiver actions", async () => {
  const session = "direct-development-1.3";
  const base = "/api/v1/tools/" + session;
  // The exact registered 1.3 kit and recipe shape. The fake stage/submit replies
  // below exercise browser forwarding only: no graph bytes or receiver run here.
  const interfaceDigest = "sha256:7413bab4aa4c549c416a687b380dc9ef0731f6471030e451fe9242539a45d504";
  const recipe = {
    schema: "carbon.construction-recipe.v1",
    challenge: {id: "synthetic-linear-field-2d", version: "1.3",
      train_digest: "sha256:95aec24fe064b05bbb8750820c2c95bfac7117ba56496a58bdcc570b8438b867",
      interface_digest: interfaceDigest,
      construction_limits_digest: "sha256:e4486fb177124c6e3db12096855db5601791264df8123a74f26a0747b0f7a158"},
    source: {kind: "graph", submission_digest: "sha256:" + "a".repeat(64)},
    procedure: {entrypoint: null, configuration: {}, train_use: {cases: "all"}, initial_state: null},
    output: {format: "carbon.numeric-graph.v1", interface_digest: interfaceDigest},
  };
  const state = world();
  state.runs = [];
  state.script.push(
    {match: r => r.method === "GET" && r.path === base, keep: true, answer: {body: {campaign: session, open: false, idle_close_seconds: 600}}},
    {match: r => r.method === "POST" && r.path === base + "/open", answer: {body: {campaign: session, open: true, development_only: true,
      challenge: {id: "synthetic-linear-field-2d", version: "1.3"}, construction_intake_configured: true, tools: [], tasks: []}}},
    {match: r => r.path === base + "/stage_construction_graph", answer: {body: {ok: true, result: {status: "STAGED", source_digest: "sha256:abc"}}}},
    {match: r => r.path === base + "/submit_construction", answer: {body: {ok: true, result: {state: "ADMITTED", task_id: "task-1"}, score_status: "SCORE_UNAVAILABLE", official_eligible: false}}},
    {match: r => r.path === base + "/submit_construction", answer: {body: {ok: true, result: {state: "RECONSTRUCTED", task_id: "task-1", state_digest: "sha256:" + "e".repeat(64), predictions_digest: "sha256:" + "f".repeat(64)}, score_status: "SCORE_UNAVAILABLE", official_eligible: false}}},
  );
  const page = await open(state);
  page.go("#campaigns");
  await page.advance(0);
  const entry = one(page, "#direct-construction-entry");
  assert.match(page.text(entry), /Direct construction · DEVELOPMENT/);
  assert.equal(state.runs.length, 0, "a product campaign is not needed");
  await page.press([...all(page, "#direct-construction-entry button")].find(b => b.textContent === "Open the tools"));
  assert.match(page.text(entry), /Evaluation and scoring are separate and currently unavailable/);
  assert.match(page.text(entry), /rebuild result is not a score, verdict, qualification or reward/);
  const textarea = [...all(page, "#direct-construction-entry textarea")].find(n => n.getAttribute("aria-label") === "Construction recipe JSON");
  textarea.value = JSON.stringify(recipe);
  const digest = [...all(page, "#direct-construction-entry input")].find(n => n.getAttribute("aria-label") === "Expected graph manifest digest");
  digest.value = "sha256:" + "a".repeat(64);
  await page.press([...all(page, "#direct-construction-entry button")].find(b => b.textContent === "Stage graph source"));
  assert.deepEqual(lastPost(state, base + "/stage_construction_graph").body, {recipe, expected_manifest_digest: digest.value});
  await page.press([...all(page, "#direct-construction-entry button")].find(b => b.textContent === "Submit for clean rebuild"));
  assert.deepEqual(lastPost(state, base + "/submit_construction").body, {recipe});
  assert.match(page.text(entry), /ADMITTED/);
  assert.equal(textarea.readOnly, true);
  textarea.value = "{}"; // the status control keeps the admitted recipe, not the edited field
  await page.press([...all(page, "#direct-construction-entry button")].find(b => b.textContent === "Check rebuild status"));
  assert.deepEqual(lastPost(state, base + "/submit_construction").body, {recipe});
  assert.deepEqual(JSON.parse(textarea.value), recipe);
  assert.match(page.text(entry), /RECONSTRUCTED/);
  assert.ok([...all(page, "#direct-construction-entry button")].some(b => b.textContent === "Rebuild complete" && b.disabled));
  assert.match(page.text(entry), /SCORE_UNAVAILABLE|SCORE UNAVAILABLE|score status: SCORE_UNAVAILABLE/i);
  assert.equal(state.posted.some(post => post.path === "/api/v1/operations/submit"), false, "no Battery campaign submission");
  clean(page);

  const unavailable = world();
  unavailable.script.push(
    {match: r => r.method === "GET" && r.path === base, keep: true, answer: {body: {campaign: session, open: false}}},
    {match: r => r.path === base + "/open", answer: {body: {campaign: session, open: true, development_only: true,
      challenge: {id: "synthetic-linear-field-2d", version: "1.3"}, construction_intake_configured: false, tools: [], tasks: []}}},
  );
  const second = await open(unavailable);
  second.go("#campaigns"); await second.advance(0);
  await second.press([...all(second, "#direct-construction-entry button")].find(b => b.textContent === "Open the tools"));
  assert.match(second.text("direct-construction-entry"), /No direct construction receiver is pinned/);
  assert.equal([...all(second, "#direct-construction-entry button")].some(b => b.textContent === "Submit for clean rebuild"), false);
  clean(second);
});

// ---- 7. Budgets in human units; links; the MCP command. ----
scenario("limits are typed in dollars and minutes and sent in the ledger's units", async () => {
  const state = launchable(world());
  const page = await open(state);
  await wizardTo(page, "limits");
  await page.press(page.$("path-advanced"));
  assert.equal(page.text(one(page, "label[for=ceiling-provider_nanodollars]")), "model spend · USD");
  assert.equal(page.text(one(page, "label[for=ceiling-numerical_milliseconds]")), "worker time · minutes");
  await page.type(page.$("ceiling-provider_nanodollars"), "5");
  await page.type(page.$("ceiling-numerical_milliseconds"), "30");
  await page.type(page.$("ceiling-research_trials"), "12");
  const summary = page.text("composition-summary");
  assert.match(summary, /model spend ≤ \$5\.00/);
  assert.match(summary, /worker time ≤ 30 min/);
  assert.match(summary, /research trials ≤ 12/);
  await page.type(page.$("ceiling-provider_nanodollars"), "0.0000000001");
  assert.match(page.text("composition-summary"), /model spend ≤ \$0\.00/);
  await page.type(page.$("ceiling-provider_nanodollars"), "2.5");
  await page.press(page.$("wizard-next"));
  await page.press(page.$("wizard-next"));
  state.script.push({match: r => r.path === "/api/v1/research" && r.method === "POST", answer: {body: {id: "f".repeat(32)}}});
  await page.press(page.$("research-launch"));
  assert.deepEqual(lastPost(state, "/api/v1/research").body.budget, {ceilings: {provider_nanodollars: 2500000000, numerical_milliseconds: 1800000, research_trials: 12}});
  clean(page);
});

scenario("a cap keeps its exact ledger value when another limit is edited, and is never rounded up", async () => {
  const state = launchable(world());
  // Saved by the page before human units: caps finer than the editor shows
  // at a glance (a nanodollar, a millisecond).
  const local = new Storage();
  local.setItem("carbon.control-center.wizard.v1", JSON.stringify({launchPath: "advanced", budget: {ceilings: {provider_nanodollars: 1234567891, numerical_milliseconds: 1000, retained_bytes: 1}}}));
  const page = await open(state, {localStorage: local});
  await wizardTo(page, "limits");
  const field = name => page.$("ceiling-" + name);
  // Read across the page's realm as plain data.
  const caps = () => copy(page.window.CarbonControlCenter.state().composition.budget.ceilings);
  // Shown exactly (minutes rounded up in the last place, so they read back the same).
  assert.equal(field("provider_nanodollars").value, "1.234567891");
  assert.equal(field("numerical_milliseconds").value, "0.01667");
  assert.equal(field("retained_bytes").value, "0.000001");
  assert.match(page.text("composition-summary"), /model spend ≤ \$1\.234567891/);
  assert.match(page.text("composition-summary"), /worker time ≤ 1 s/);
  // Editing another limit leaves them exactly as they were.
  await page.type(page.$("budget-elapsed"), "600");
  assert.deepEqual(caps(), {provider_nanodollars: 1234567891, numerical_milliseconds: 1000, retained_bytes: 1});
  // Typed: read exactly and rounded down, never up.
  await page.type(field("provider_nanodollars"), "0.0015");
  assert.equal(caps().provider_nanodollars, 1500000);
  await page.type(field("provider_nanodollars"), "0.29");
  assert.equal(caps().provider_nanodollars, 290000000);
  await page.type(field("provider_nanodollars"), "0.0000000019");
  assert.equal(caps().provider_nanodollars, 1, "1.9 nanodollars is a cap of 1, never 2");
  await page.type(field("numerical_milliseconds"), "0.5");
  assert.equal(caps().numerical_milliseconds, 30000);
  // Typed as shown before (with a trailing 0, so it is read, not kept).
  await page.type(field("numerical_milliseconds"), "0.016670");
  assert.equal(caps().numerical_milliseconds, 1000, "the shown minutes read back as the same milliseconds");
  // The reviewer's round trip: typed, Quick, reopened, another field edited.
  await page.type(field("provider_nanodollars"), "0.0015");
  await page.press(page.$("path-quick"));
  await page.press(page.$("path-advanced"));
  assert.equal(field("provider_nanodollars").value, "0.0015");
  await page.type(page.$("budget-elapsed"), "900");
  assert.equal(caps().provider_nanodollars, 1500000, "not raised to $0.002");
  assert.match(page.text("composition-summary"), /model spend ≤ \$0\.0015/);
  await page.press(page.$("wizard-next"));
  await page.press(page.$("wizard-next"));
  state.script.push({match: r => r.path === "/api/v1/research" && r.method === "POST", answer: {body: {id: "f".repeat(32)}}});
  await page.press(page.$("research-launch"));
  assert.deepEqual(lastPost(state, "/api/v1/research").body.budget, {elapsed_seconds: 900, ceilings: {provider_nanodollars: 1500000, numerical_milliseconds: 1000, retained_bytes: 1}});
  clean(page);
});

scenario("the usage table reads in the units its limits are set in", async () => {
  const state = launchable(world());
  const run = copy(fx.run);
  state.runs = [run];
  state.view = copy(fx.view);
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/logs");
  await page.advance(0);
  const cells = label => {
    const row = [...all(page, "#campaign-detail [data-part=logs] tr")].find(tr => tr.querySelector("td")?.textContent === label);
    assert.ok(row, "a row for " + label);
    return [...row.querySelectorAll("td")].map(td => td.textContent);
  };
  // usage: budget $0.05 and 16 trials; reported $0.00421, 812 s of worker
  // time and 8 trials; reserved $0.00012 and 1 trial.
  assert.deepEqual(cells("model spend · USD"), ["model spend · USD", "$0.05", "$0.00421", "$0.00012", "–"]);
  assert.deepEqual(cells("worker time · minutes"), ["worker time · minutes", "No limit", "13 min 32 s", "–", "–"]);
  assert.deepEqual(cells("research trials"), ["research trials", "16", "8", "1", "–"]);
  assert.doesNotMatch(page.text(one(page, "#campaign-detail [data-part=logs]")), /4210000|812000/);
  clean(page);
});

scenario("old campaign links open the tab they meant, under its own name", async () => {
  const state = launchable(world());
  state.runs = [copy(fx.run)];
  state.view = copy(fx.view);
  const page = await open(state);
  for (const [written, shown] of [["overview", "live"], ["metrics", "experiments"], ["journal", "reasoning"], ["", "live"], ["tools", "tools"]]) {
    page.go("#campaigns/" + fx.run.id + (written ? "/" + written : ""));
    await page.advance(0);
    assert.equal(one(page, "#campaign-detail .rs-tab").dataset.tab, shown, written);
    assert.equal(page.window.location.hash, "#campaigns/" + fx.run.id + "/" + shown);
    assert.equal(one(page, "#campaign-detail nav.tabs [aria-current=page]").getAttribute("href"), "#campaigns/" + fx.run.id + "/" + shown);
  }
  page.go("#overview");
  await page.advance(0);
  for (const link of all(page, "a.campaign-card")) assert.match(link.getAttribute("href"), /\/live$/);
  clean(page);
});

scenario("Connections shows the real MCP command and the profile it names", async () => {
  const state = launchable(world());
  const mcp = state.caps.agents.choices.find(choice => choice.id === "external_mcp");
  Object.assign(mcp, {command: "/venv/bin/carbon-mcp --configuration /srv/miner/profile.json", profile_path: "/srv/miner/profile.json"});
  const page = await open(state);
  page.go("#connections");
  await page.advance(0);
  assert.match(page.text("connection-catalog"), /\/venv\/bin\/carbon-mcp --configuration \/srv\/miner\/profile\.json/);
  assert.match(page.text("connection-catalog"), /Your settings file: \/srv\/miner\/profile\.json/);
  assert.doesNotMatch(page.text("connection-catalog"), /<your runner profile>/);
  clean(page);
});

// ---- 8. Sending the worker shows its progress. ----
scenario("sending the worker shows how long it has been going until it answers", async () => {
  const state = launchable(world({setup: copy(fx.setup_send)}));
  let release;
  state.script.push({match: r => r.path === "/api/v1/setup/send_worker", answer: () => new Promise(resolve => { release = resolve; })});
  const page = await open(state);
  page.go("#setup/compute");
  await page.advance(0);
  await page.press(page.$("setup-send-worker-consent"));
  const send = [...all(page, "#setup-body form[data-step=send_worker] button")][0];
  await page.press(send);
  assert.equal(lastPost(state, "/api/v1/setup/send_worker").body.consent.send.destination, fx.setup_send.steps.compute.remote_machine.destination);
  await page.advance(65000);
  assert.match(page.text("setup-send-progress"), /1m 05s so far/);
  assert.ok(one(page, "#setup-result progress"));
  release({body: copy(fx.setup_send)});
  await page.advance(0);
  assert.equal(page.text("setup-result"), "Checked: send_worker.");
  clean(page);
});

scenario("a send that does not go through leaves its button ready again", async () => {
  const state = launchable(world({setup: copy(fx.setup_send)}));
  state.script.push({match: r => r.path === "/api/v1/setup/send_worker", answer: {status: 409, body: {error: "remote_unreachable", next_step: "Check that ssh me@box works."}}});
  const page = await open(state);
  page.go("#setup/compute");
  await page.advance(0);
  await page.press(page.$("setup-send-worker-consent"));
  const send = [...all(page, "#setup-body form[data-step=send_worker] button")][0];
  await page.press(send);
  assert.match(page.text("setup-result"), /remote unreachable/);
  assert.ok(send.isConnected, "the form is still drawn");
  assert.equal(send.textContent, "Send my worker");
  assert.equal(send.disabled, false);
  clean(page);
});

// ---- 8b. A GPU route with no GPU worker offers the build (S15a). ----
scenario("a GPU route with no GPU worker offers Build the GPU worker, on consent to its command, and follows it", async () => {
  const docs = fx.setup_build;
  const command = docs.offered.gpu_build.command;
  const state = launchable(world({setup: copy(docs.offered)}));
  state.script.push({match: r => r.path === "/api/v1/page/gpu_worker_build", answer: () => { state.setup = copy(docs.running); return {body: copy(docs.started)}; }});
  const page = await open(state);
  page.go("#setup/compute");
  await page.advance(0);
  await page.press(page.$("setup-where-own-server"));
  // The button, where the build command to copy was; text only.
  const box = one(page, "#setup-gpu-build");
  assert.match(box.textContent, /Build the GPU worker/);
  assert.ok(box.textContent.includes("Run " + command + " on this machine."));
  assert.ok(![...all(page, "form[data-step=compute] code")].some(code => code.textContent.includes("accelerator_worker_image.sh")), "no command to copy");
  const button = page.$("setup-gpu-build-submit");
  assert.equal(button.textContent, "Build the GPU worker");
  assert.equal(button.disabled, true, "nothing runs before consent");
  await page.press(page.$("setup-gpu-build-consent"));
  assert.equal(button.disabled, false);
  await page.press(button);
  const posted = lastPost(state, "/api/v1/page/gpu_worker_build");
  assert.deepEqual(posted.body, {route: "remote-machine", consent: {build: {command}}});
  assert.equal(page.text("setup-result"), "Building the GPU worker on this machine. This page follows it.");
  // Re-read: running, with how long and Docker's step, and no button.
  assert.match(page.text("setup-gpu-build-progress"), /^Building the GPU worker on this machine: \d+s so far, Docker step 4\/12\./);
  assert.ok(one(page, "#setup-gpu-build progress"));
  assert.equal(page.$("setup-gpu-build-submit"), null);
  clean(page);
});

scenario("a refused GPU worker build says what failed and leaves its button ready", async () => {
  const docs = fx.setup_build;
  const state = launchable(world({setup: copy(docs.offered)}));
  state.script.push({match: r => r.path === "/api/v1/page/gpu_worker_build", answer: {status: 409, body: {error: "nvidia_driver_not_found", field: "gpu", next_step: "install the NVIDIA driver so nvidia-smi is found on this machine"}}});
  const page = await open(state);
  page.go("#setup/compute");
  await page.advance(0);
  await page.press(page.$("setup-where-this-machine-gpu"));
  await page.press(page.$("setup-gpu-build-consent"));
  await page.press(page.$("setup-gpu-build-submit"));
  assert.equal(lastPost(state, "/api/v1/page/gpu_worker_build").body.route, "this-machine-gpu");
  assert.match(page.text("setup-result"), /^gpu: nvidia driver not found\. Next: install the NVIDIA driver/);
  assert.equal(page.$("setup-gpu-build-submit").textContent, "Build the GPU worker");
  assert.equal(page.$("setup-gpu-build-submit").disabled, false);
  clean(page);
});

// ---- 9. The Tools tab reads a file under either research tools rule. ----
scenario("Tools: a read answered as text (v2 rule) or as base64 (historical) shows the same file", async () => {
  const state = launchable(world());
  const run = copy(fx.run);
  state.runs = [run];
  state.view = copy(fx.view);
  const text = "loss = 0.25\nstep = 42 · é\n";
  const bytes = Buffer.from(text, "utf8");
  const file = {name: "notes.txt", bytes: bytes.length, digest: "sha256:" + "0".repeat(64)};
  let rule = "v2";
  state.tools = {open: true, idle_close_seconds: 600, holds: "", tasks: [], tools: [{name: "carbon_research_v2__start_research_task", operation: "start_research_task", description: "One task.", input_schema: {type: "object", properties: {}, required: []}}]};
  const reply = result => ({body: {ok: true, result: {payload: {status: "OK", public_result: {result}}}}});
  state.script.push({keep: true, match: r => /^\/api\/v1\/tools\/[^/]+\/call$/.test(r.path), answer: r => {
    const args = r.body.arguments;
    if (args.action === "inventory") return reply({files: [file]});
    if (args.action !== "read_file") return reply({});
    const {offset, count} = args.arguments;
    const chunk = bytes.subarray(offset, offset + count);
    // The v2 rule returns the bytes once, as text; the historical rule, base64 alone.
    const content = rule === "v2" ? {content_utf8: chunk.toString("utf8"), content_base64: null} : {content_base64: chunk.toString("base64")};
    return reply({name: file.name, digest: file.digest, bytes: file.bytes, offset, ...content});
  }});
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/tools");
  await page.advance(0);
  for (rule of ["v2", "historical"]) {
    await page.press([...all(page, "#campaign-detail .rs-files button")].find(b => b.textContent === "View"));
    assert.equal(one(page, "#campaign-detail .rs-viewer pre").textContent, text, rule);
  }
  const {readBytes} = page.window.CarbonTools;
  assert.deepEqual([...readBytes({content_utf8: "é", content_base64: null})], [0xc3, 0xa9]);
  assert.deepEqual([...readBytes({content_base64: "w6k="})], [0xc3, 0xa9]);
  assert.throws(() => readBytes({content_utf8: null, content_base64: null}), /read_file_result_unreadable/);
  clean(page);
});

// ---- 10. The session link (LP-PROD-C D14): read once from the address; the tab keeps the token (owner,
// 2026-10-21: a reload must not drop the session) in its own sessionStorage and nowhere else. ----
const kept = storage => [...storage.map.values()].join("\n");
scenario("a session link connects once; this tab keeps the token and nothing else does", async () => {
  const LINK = "link_" + "A1b2-C3d4_".repeat(4);
  const state = launchable(world());
  const session = new Storage(), local = new Storage();
  const page = await openPage(ROOT, state.server, {sessionStorage: session, localStorage: local, hash: "#token=" + LINK});
  page.state = state;
  await page.advance(0);
  assert.equal(page.text("connection-state"), "Connected", "connected by the link alone");
  assert.equal(page.window.location.hash, "", "the fragment is gone from the address");
  assert.deepEqual(page.replaced, ["http://127.0.0.1:8788/"], "this history entry replaced, no other");
  assert.ok(page.requests.length > 3 && page.requests.every(r => r.headers.Authorization === "Bearer " + LINK));
  assert.equal(page.$("token").value, "");
  // Browsing on saves routes, never the token; the tab's own session holds it.
  page.go("#campaigns");
  await page.advance(0);
  assert.match(kept(local), /#campaigns/);
  assert.ok(!kept(local).includes(LINK), "never in localStorage");
  assert.ok(kept(session).includes(LINK), "kept in this tab's sessionStorage");
  // A link opened later in this same tab (the Control Center restarted with
  // a new token) is taken the same way, before the route is read.
  const OTHER = "other_" + "Z9y8-X7w6_".repeat(4);
  const before = page.requests.length;
  page.go("#token=" + OTHER);
  await page.advance(0);
  assert.equal(page.window.location.hash, "");
  assert.equal(page.text("connection-state"), "Connected");
  const after = page.requests.slice(before);
  assert.ok(after.length && after.every(r => r.headers.Authorization === "Bearer " + OTHER));
  assert.ok(!kept(local).includes(OTHER), "never in localStorage");
  assert.ok(kept(session).includes(OTHER) && !kept(session).includes(LINK), "the newer token replaces the older one");
  assert.ok(page.replaced.every(address => !address.includes(LINK) && !address.includes(OTHER)));
  clean(page);
});
scenario("an unreadable session link is removed, kept nowhere, and said", async () => {
  const state = launchable(world());
  const local = new Storage();
  const page = await openPage(ROOT, state.server, {localStorage: local, hash: "#token=has%20a%20space"});
  await page.advance(0);
  assert.equal(page.window.location.hash, "");
  assert.notEqual(page.text("connection-state"), "Connected");
  assert.match(page.text("message"), /session link this page cannot read/);
  assert.equal(page.requests.length, 0, "nothing sent with it");
  assert.ok(!kept(local).includes("space"));
  clean(page);
});

// A reload, and the way back in after the controller restarts (owner, 2026-10-21).
scenario("a reload keeps the session: the tab's token connects again with no link and no paste", async () => {
  const LINK = "link_" + "A1b2-C3d4_".repeat(4);
  const state = launchable(world());
  const session = new Storage(), local = new Storage();
  const first = await openPage(ROOT, state.server, {sessionStorage: session, localStorage: local, hash: "#token=" + LINK});
  first.state = state;
  await first.advance(0);
  assert.equal(first.text("connection-state"), "Connected");
  // The same tab, reloaded: a new page over the same sessionStorage, no fragment.
  const second = await openPage(ROOT, state.server, {sessionStorage: session, localStorage: local});
  second.state = state;
  await second.advance(0);
  assert.equal(second.text("connection-state"), "Connected", "connected by the tab's kept session alone");
  assert.equal(second.$("connect-panel").hidden, true);
  assert.ok(second.requests.length > 3 && second.requests.every(r => r.headers.Authorization === "Bearer " + LINK));
  assert.ok(!kept(local).includes(LINK), "never in localStorage");
  assert.ok(second.replaced.every(address => !address.includes(LINK)));
  clean(first); clean(second);
});
scenario("a session the controller refuses is forgotten, and the page says it ended", async () => {
  const OLD = "old_" + "Q1w2-E3r4_".repeat(4);
  const state = launchable(world());
  state.script.push({match: r => r.path === "/api/v1/control-center/capabilities", answer: {status: 401, body: {error: "unauthorized"}}, keep: true});
  const session = new Storage();
  session.setItem("carbon.launchpad.session.v1", OLD);
  const page = await openPage(ROOT, state.server, {sessionStorage: session});
  page.state = state;
  await page.advance(0);
  assert.notEqual(page.text("connection-state"), "Connected");
  assert.match(page.text("message"), /Your session ended: the Control Center was restarted and printed a new link/);
  assert.ok(!kept(session).includes(OLD), "a refused token is forgotten");
  assert.equal(page.$("connect-panel").hidden, false);
  assert.equal(page.$("reconnect").hidden, true, "nothing to reconnect with");
  clean(page);
});
scenario("a controller that does not answer keeps the session, and Reconnect is one click", async () => {
  const KEPT = "kept_" + "Z9y8-X7w6_".repeat(4);
  const state = launchable(world());
  state.script.push({match: r => r.path === "/api/v1/control-center/capabilities", answer: {network: true}, keep: true});
  const session = new Storage();
  session.setItem("carbon.launchpad.session.v1", KEPT);
  const page = await openPage(ROOT, state.server, {sessionStorage: session});
  page.state = state;
  await page.advance(0);
  assert.notEqual(page.text("connection-state"), "Connected");
  assert.match(page.text("message"), /did not answer\. Start it, then press Reconnect/);
  assert.ok(kept(session).includes(KEPT), "an unanswered controller does not lose the session");
  assert.equal(page.$("reconnect").hidden, false);
  state.script.length = 0;  // the controller is back
  await page.press(page.$("reconnect"));
  await page.advance(0);
  assert.equal(page.text("connection-state"), "Connected");
  assert.equal(page.$("reconnect").hidden, true);
  assert.ok(page.requests.slice(-3).every(r => r.headers.Authorization === "Bearer " + KEPT));
  clean(page);
});

// One cause, one banner (owner smoke sweep S6/S11, 2026-10-21).
scenario("one banner says the cause holding the page up, with its one fix, on every page", async () => {
  const state = world();
  // A real blocker: with no agent available at all (Manual and your own agent included) the missing model key is a fix.
  state.caps.agents.choices.forEach(choice => { choice.availability = "unavailable"; });
  const page = await open(state);
  const banner = page.$("setup-banner");
  assert.equal(banner.hidden, false, "something blocks a launch in this world");
  const text = page.text("setup-banner");
  assert.match(text, /Setup needs (one fix:|\d+ fixes\. First:)/);
  assert.equal(all(page, "#setup-banner a, #setup-banner button").length, 1, "one fix button");
  // The raw code is never in the banner's sentence.
  assert.doesNotMatch(text, /[a-z]+_[a-z]+_[a-z]+/);
  // It follows the miner to another page, and steps aside on Setup itself.
  page.go("#challenges");
  await page.advance(0);
  assert.equal(page.$("setup-banner").hidden, false);
  page.go("#setup");
  await page.advance(0);
  assert.equal(page.$("setup-banner").hidden, true);
  // Overview never says "You are set up" while a launch is blocked.
  page.go("#overview");
  await page.advance(0);
  assert.doesNotMatch(page.text("overview-lede"), /^You are set up/);
  clean(page);
});

// A slow model must not look stuck (owner smoke sweep): the running step says how long it has been going.
scenario("the running step says how long it has been working, and that a slow model is not stuck", async () => {
  const state = launchable(world());
  state.runs = [copy(fx.run)];
  state.view = copy(fx.view);
  assert.ok(state.view.current_operation, "the fixture campaign has a running step");
  const page = await open(state);
  page.go("#campaigns/" + fx.run.id + "/live");
  await page.advance(0);
  const node = () => one(page, "#campaign-detail .working-for");
  assert.equal(page.text(node()), "", "nothing to say in the first seconds");
  for (let i = 0; i < 70; i++) await refresh(page);
  assert.match(page.text(node()), /working on this step for \d+m/);
  assert.match(page.text(node()), /not stuck/);
  assert.match(page.text(one(page, "#campaign-detail [data-part=now]")), /step \d+ of this campaign/);
  clean(page);
});

// The wiring guide is long: its sections are folds, and a link to one opens it (owner smoke sweep S10).
scenario("the wiring guide's sections fold, and a link to a section opens it", async () => {
  const state = launchable(world());
  const blocks = [
    {type: "paragraph", text: [{text: "Three steps to a working miner."}]},
    {type: "heading", level: 2, anchor: "step-one", text: [{text: "Step one"}]},
    {type: "paragraph", text: [{text: "Do the first thing."}]},
    {type: "heading", level: 2, anchor: "step-two", text: [{text: "Step two"}]},
    {type: "paragraph", text: [{text: "Do the second thing."}]},
  ];
  state.script.push({match: r => r.path === "/api/v1/guide/remote-setup", answer: {body: {schema: "carbon.control-center.guide.v1", available: true, source: "docs", title: "Wiring guide", blocks}}, keep: true});
  const page = await open(state);
  page.go("#guide/step-two");
  await page.advance(0);
  await refresh(page);
  const sections = all(page, "#guide-body details.guide-section");
  assert.equal(sections.length, 2, "each main section is a fold");
  assert.ok(page.text("guide-body").includes("Three steps to a working miner."), "the introduction reads straight through");
  assert.ok(!sections[0].open, "the other section stays folded");
  assert.ok(sections[1].open, "the linked section is open");
  assert.ok(page.text(sections[1]).includes("Do the second thing."));
  clean(page);
});

// ---- 11. Setup says what an install changed (LP-PROD-E). ----
scenario("setup shows a stale compute check, why, and the installer's update that clears it", async () => {
  const doc = fx.setups.stale;
  const compute = doc.steps.compute;
  const state = launchable(world({setup: copy(doc)}));
  const page = await open(state);
  page.go("#setup/compute");
  await page.advance(0);
  const box = one(page, "#setup-compute-stale");
  assert.match(box.textContent, /no longer matches this install/);
  for (const reason of compute.stale) assert.ok(box.textContent.includes(reason), reason);
  assert.ok(box.textContent.includes("Next: " + compute.next_step + "."));
  // The installer's update is a command the miner runs: ready to copy.
  assert.equal(one(page, "#setup-compute-stale code").textContent, compute.next_step.replace(/^run /, ""));
  // Overview's path says so too.
  page.go("#overview");
  await page.advance(0);
  assert.ok(page.text("getting-started-steps").includes("Next: " + compute.next_step + "."));
  // And the banner, on any page: after an update, check the computer again.
  assert.equal(page.$("setup-banner").hidden, false);
  assert.match(page.text("setup-banner"), /no longer matches this install/);
  assert.match(page.text("setup-banner"), /Re-check your computer/);
  clean(page);
});

scenario("Review shows each Challenge's evaluation and names a set-aside intake again", async () => {
  const doc = fx.setups.set_aside;
  const item = doc.steps.evaluation.challenges.find(entry => entry.set_aside_intake);
  assert.ok(item.set_aside_intake && item.note, "an intake the update set aside");
  const state = launchable(world({setup: copy(doc)}));
  const page = await open(state);
  page.go("#setup/compute");
  await page.advance(0);
  assert.match(one(page, "#setup-compute-stale").textContent, /An update set your compute check aside/);
  page.go("#setup/review");
  await page.advance(0);
  const row = [...all(page, "#setup-evaluation .evaluation-row")].find(node => node.dataset.challenge === item.id);
  assert.ok(row, "a row for " + item.id);
  assert.ok(row.textContent.includes(plain(item.note)));
  assert.ok(row.textContent.includes("set aside by the update: " + item.set_aside_intake));
  await page.press([...row.querySelectorAll("button")].find(b => b.textContent === "Name it again"));
  assert.equal(page.$("setup-review-intake_challenge").value, item.id + "@" + item.version);
  assert.equal(page.$("setup-review-intake_url").value, item.set_aside_intake);
  // With the receiver its Review pinned (LAUNCHPAD-ACCEPT-03).
  assert.ok(item.set_aside_receiver, "the set-aside intake's pinned receiver");
  assert.equal(page.$("setup-review-receiver_hotkey").value, item.set_aside_receiver);
  clean(page);
});

scenario("Review's answer names what it could not do; Carbon's endpoint shows its binding receiver", async () => {
  const state = launchable(world({setup: copy(fx.setups.none)}));
  const page = await open(state);
  page.go("#setup/review");
  await page.advance(0);
  const none = fx.setups.none.steps.evaluation.challenges[0];
  assert.match(page.text("setup-evaluation"), /None yet/);
  assert.ok(page.text("setup-evaluation").includes(plain(none.note)));
  const answer = fx.setups.review_answer;
  assert.ok(answer.warnings.length, "the real review warned");
  state.script.push({match: r => r.path === "/api/v1/setup/review", answer: () => { state.setup = copy(fx.setups.none_reviewed); return {body: copy(answer)}; }});
  await page.press([...all(page, "#setup-body form[data-step=review] button")].find(b => /Save my settings/.test(b.textContent)));
  assert.deepEqual(lastPost(state, "/api/v1/setup/review").body, {confirm: true});
  // Challenges with no Carbon receiver are one calm line (U8); any other warning is shown whole.
  for (const warning of answer.warnings) {
    if (/has not published an evaluation endpoint/.test(warning.message)) assert.match(page.text("setup-result"), /no Carbon receiver yet\. Practice and freezing work without one/, warning.code);
    else assert.ok(page.text("setup-result").includes(plain(warning.message)), warning.code);
  }
  // Carbon's published endpoint: whose it is, and its receiver, now binding
  // (LAUNCHPAD-ACCEPT-03).
  const published = fx.setups.published.steps.evaluation.challenges.find(item => item.source === "published");
  assert.equal(published.source, "published");
  const second = launchable(world({setup: copy(fx.setups.published)}));
  const other = await open(second);
  other.go("#setup/review");
  await other.advance(0);
  const text = other.text("setup-evaluation");
  assert.match(text, /Carbon's endpoint/);
  assert.ok(text.includes(published.intake) && text.includes("Grader's mining key address: " + published.receiver_hotkey));
  assert.ok(text.includes("Binding" + published.receiver_hotkey_note.slice("binding".length).replace(/hotkeys/g, "mining keys").replace(/hotkey/g, "mining key").replace(/subnet/g, "Carbon network").replace(/ss58/g, "wallet")));
  // The receiver picker (U9): Carbon's published receiver is a choice, and choosing it fills the fields the
  // Advanced fold holds, so writing the profile is unchanged.
  const pick = other.$("setup-review-receiver-pick");
  assert.ok(pick, "the receiver picker is drawn");
  assert.ok([...pick.options].some(option => option.textContent.includes("Carbon's receiver")), "the published receiver is offered");
  await other.change(pick, "0");
  assert.equal(other.$("setup-review-intake_url").value, published.intake);
  assert.equal(other.$("setup-review-receiver_hotkey").value, published.receiver_hotkey);
  assert.equal(other.$("setup-review-intake_challenge").value, published.id + "@" + published.version);
  assert.match(other.text("setup-review-receiver-said"), /Chosen\. Write your profile to keep it/);
  // The id and the version picked are sent together: by id alone the server would check the address against the
  // Challenge id's default version.
  second.script.push({match: r => r.path === "/api/v1/setup/review", answer: () => ({body: copy(answer)})});
  await other.press([...all(other, "#setup-body form[data-step=review] button")].find(b => /Save my settings/.test(b.textContent)));
  const sent = lastPost(second, "/api/v1/setup/review").body;
  assert.deepEqual(sent.intakes, {[published.id]: published.intake});
  assert.deepEqual(sent.intake_versions, {[published.id]: published.version});
  assert.equal(sent.receiver_hotkey, published.receiver_hotkey);
  // Two or three exam doors (N-exam launch, case-procs): Review writes only the intakes it is sent, so the page
  // sends the miner's other saved own address, with its pinned receiver, beside the edited one, and pins each
  // receiver by Challenge (one receiver_hotkey names one intake only).
  const doors = copy(fx.setups.published);
  const mine = {...copy(published), id: "zz-own-door", version: "1.0", source: "yours", intake: "http://127.0.0.1:9081", receiver_hotkey: "5" + "B".repeat(47)};
  doors.steps.evaluation.challenges.push(mine);
  const third = launchable(world({setup: doors}));
  const both = await open(third);
  both.go("#setup/review");
  await both.advance(0);
  await both.change(both.$("setup-review-receiver-pick"), "0");
  third.script.push({match: r => r.path === "/api/v1/setup/review", answer: () => ({body: copy(answer)})});
  await both.press([...all(both, "#setup-body form[data-step=review] button")].find(b => /Save my settings/.test(b.textContent)));
  const kept = lastPost(third, "/api/v1/setup/review").body;
  assert.deepEqual(kept.intakes, {[mine.id]: mine.intake, [published.id]: published.intake});
  assert.deepEqual(kept.receivers, {[mine.id]: mine.receiver_hotkey, [published.id]: published.receiver_hotkey});
  assert.deepEqual(kept.intake_versions, {[published.id]: published.version});
  assert.equal(kept.receiver_hotkey, undefined);
  // A saved own address can be removed (review-c 14366): Review is sent the others only, and with several saved,
  // "remove all" sends none. Carbon's published endpoint is never the miner's to remove.
  const two = copy(doors);
  const mineToo = {...copy(mine), id: "zz-own-door-two", intake: "http://127.0.0.1:9083", receiver_hotkey: "5" + "C".repeat(47)};
  two.steps.evaluation.challenges.push(mineToo);
  const fourth = launchable(world({setup: two}));
  const removing = await open(fourth);
  removing.go("#setup/review");
  await removing.advance(0);
  assert.deepEqual([...all(removing, "button[data-remove-door]")].map(b => b.dataset.removeDoor), [mine.id, mineToo.id]);
  fourth.script.push({match: r => r.path === "/api/v1/setup/review", answer: () => ({body: copy(answer)})});
  await removing.press([...all(removing, "button[data-remove-door]")].find(b => b.dataset.removeDoor === mine.id));
  assert.deepEqual(lastPost(fourth, "/api/v1/setup/review").body, {confirm: true, intakes: {[mineToo.id]: mineToo.intake}, receivers: {[mineToo.id]: mineToo.receiver_hotkey}});
  fourth.script.push({match: r => r.path === "/api/v1/setup/review", answer: () => ({body: copy(answer)})});
  await removing.press(removing.$("setup-remove-all-doors"));
  assert.deepEqual(lastPost(fourth, "/api/v1/setup/review").body, {confirm: true});
  clean(page);
  clean(other);
  clean(both);
  clean(removing);
});

// ---- 12. Graphite and its Library (GRAPHITE-MINER-S5). ----
// The documents are slice S4's: its own where its code is present, else
// built in its shape, field for field (control_center_graphite_fixture.py).
// The Library answers from a scripted store as S4's operations answer: the
// operation listing's closed fields, S4's answer shapes, and S3's plan rule
// (plan.check_shape and validate_plan) for an edited plan. Bans are never
// served; a refused write frees its key; a write's key replays its answer.
const G = () => fx.graphite;
// Every plan document the scripted controller was sent, printed with the
// results, so the Python side checks each against S3's own rule as well.
const PLANS_SENT = [];
const sha256 = text => "sha256:" + crypto.createHash("sha256").update(text).digest("hex");
const NOTICE = {check_status: "UNCHECKED", untrusted: true, rights: "arXiv titles and abstracts are CC0 descriptive metadata; the other fields are Carbon's extraction, not a claim Carbon makes", shown_as: "untrusted text"};
const CARD_FIELDS = ["card_id", "title", "abstract", "technique", "claimed_effect", "data_regime", "cost", "code_available", "applicability", "provenance"];
const PLAN_RULE = {
  fields: "challenge,created_by,hypotheses,parent,pins_considered,schema",
  hypothesis: ["cites", "expected_effect", "hypothesis", "rank", "stopping_rule"],
  origins: ["shared", "miner_hunt", "miner_import"],
  digest: /^sha256:[0-9a-f]{64}$/,
  cardId: /^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$/,
};
// S3's plan rule: the closed code that refuses `plan`, or null.
function planRule(plan, lib) {
  const object = value => Boolean(value) && typeof value === "object" && !Array.isArray(value);
  const keys = value => Object.keys(value).sort().join(",");
  const textOk = value => typeof value === "string" && value.trim().length >= 1 && value.length <= 2000;
  if (!object(plan) || keys(plan) !== PLAN_RULE.fields || plan.schema !== "carbon.graphite.miner-plan.v1") return "plan_invalid";
  const c = plan.challenge;
  if (!object(c) || keys(c) !== "id,version" || typeof c.id !== "string" || !c.id) return "plan_invalid";
  if (!["planner", "miner"].includes(plan.created_by)) return "plan_invalid";
  if (plan.parent !== null && !(typeof plan.parent === "string" && PLAN_RULE.digest.test(plan.parent))) return "plan_invalid";
  const hypotheses = plan.hypotheses;
  if (!Array.isArray(hypotheses) || hypotheses.length < 1 || hypotheses.length > 8) return "plan_invalid";
  for (const [index, h] of hypotheses.entries()) {
    if (!object(h)) return "plan_invalid";
    const own = Object.keys(h);
    if (!PLAN_RULE.hypothesis.every(name => own.includes(name)) || own.some(name => !PLAN_RULE.hypothesis.includes(name) && name !== "recipe") || h.rank !== index + 1) return "plan_invalid";
    if (![h.hypothesis, h.expected_effect, h.stopping_rule].every(textOk)) return "plan_invalid";
    if (!Array.isArray(h.cites) || h.cites.length > 12) return "plan_invalid";
    for (const cite of h.cites) if (!object(cite) || keys(cite) !== "card_id,origin" || typeof cite.card_id !== "string" || !PLAN_RULE.cardId.test(cite.card_id) || !PLAN_RULE.origins.includes(cite.origin)) return "plan_invalid";
    if ("recipe" in h && (!object(h.recipe) || JSON.stringify(h.recipe).length > 16384)) return "plan_invalid";
  }
  const pins = plan.pins_considered;
  if (!Array.isArray(pins) || pins.length > 64) return "plan_invalid";
  for (const pin of pins) if (!object(pin) || keys(pin) !== "card_id,consideration" || typeof pin.card_id !== "string" || !PLAN_RULE.cardId.test(pin.card_id) || !textOk(pin.consideration)) return "plan_invalid";
  if (new Set(pins.map(pin => pin.card_id)).size !== pins.length) return "plan_invalid";
  for (const h of hypotheses) for (const cite of h.cites) {
    if (lib.bans.includes(cite.card_id)) return "card_banned";
    const card = lib.cards.find(item => item.card_id === cite.card_id);
    if (!card) return "card_not_found";
    if (card.origin !== cite.origin) return "plan_invalid";
  }
  if (lib.pins.some(id => !pins.some(pin => pin.card_id === id))) return "plan_invalid";
  return null;
}
function libraryServer(state) {
  const lib = copy(G().library);
  Object.assign(lib, {imports: [], keys: new Map(), next: 1, leakBans: false});
  state.library = lib;
  const ok = body => ({body});
  const refuse = (status, error, next_step) => ({status, body: next_step ? {error, next_step} : {error}});
  const card = id => lib.cards.find(item => item.card_id === id);
  const curation = () => ({pins: [...lib.pins], bans: [...lib.bans], digest: sha256(JSON.stringify([lib.pins, lib.bans]))});
  const served = (item, ranked = false) => ({
    ...Object.fromEntries(CARD_FIELDS.filter(name => name in item).map(name => [name, item[name]])),
    origin: item.origin, check_status: "UNCHECKED", pinned: lib.pins.includes(item.card_id),
    ...(ranked ? {score: item.score ?? null, reasons: item.reasons || [], plan_input: typeof item.plan_input === "boolean" ? item.plan_input : null, capability_request_candidate: typeof item.capability_request_candidate === "boolean" ? item.capability_request_candidate : null} : {}),
  });
  const entries = () => lib.plans.map(({plan, ...entry}) => entry);
  const curate = operation => body => {
    const id = body.card_id;
    if (operation === "library_pin" && lib.bans.includes(id)) return refuse(409, "card_banned", "You banned this card, so it is not served or pinned. Lift the ban first.");
    if (!card(id) && !lib.bans.includes(id)) return refuse(404, "card_not_found", "Search for it and send an id it returns.");
    const [list, add] = {library_pin: ["pins", true], library_unpin: ["pins", false], library_ban: ["bans", true], library_unban: ["bans", false]}[operation];
    if (add && !lib[list].includes(id)) lib[list].push(id);
    if (!add) lib[list] = lib[list].filter(item => item !== id);
    const after = curation();
    return ok({schema: "carbon.launchpad.library-curation.v1", operation, card_id: id, curation_digest: after.digest, curation: after, applies_to: "Graphite launches from now on; a campaign keeps the curation frozen at its launch"});
  };
  const routes = {
    "library/search": body => {
      const query = typeof body.query === "string" ? body.query.trim() : "";
      if (!query || query.length > 200) return refuse(400, "library_query_invalid");
      const limit = body.card_limit ?? 10;
      if (!Number.isInteger(limit) || limit < 1 || limit > 50) return refuse(400, "card_limit_out_of_bounds");
      const found = lib.cards.filter(item => lib.leakBans || !lib.bans.includes(item.card_id)).filter(item => JSON.stringify([item.title, item.technique]).toLowerCase().includes(query.toLowerCase())).sort((a, b) => b.score - a.score).slice(0, limit);
      return ok({schema: "carbon.launchpad.library-search.v1", query, challenge: {id: body.challenge, version: body.challenge_version}, cards: found.map(item => served(item, true)), curation_digest: curation().digest, ...NOTICE});
    },
    "library/card": body => {
      if (lib.bans.includes(body.card_id)) return refuse(409, "card_banned", "Lift the ban first.");
      const found = card(body.card_id);
      return found ? ok({schema: "carbon.launchpad.library-card.v1", card: served(found), ...NOTICE}) : refuse(404, "card_not_found", "Search for it and send an id it returns.");
    },
    "library/list": () => ok({schema: "carbon.launchpad.library.v1", shared_pack: lib.shared_pack, private_snapshot: lib.private_snapshot, curation: curation(), pending_imports: lib.imports, plans: entries(), where: "your own machine, owner-only; nothing is uploaded", ...NOTICE}),
    "library/pin": curate("library_pin"),
    "library/unpin": curate("library_unpin"),
    "library/ban": curate("library_ban"),
    "library/unban": curate("library_unban"),
    "library/import": body => {
      if (typeof body.title !== "string" || !body.title.trim() || body.title.length > 300 || typeof body.text !== "string" || !body.text.trim() || body.text.length > 20000) return refuse(400, "import_invalid");
      const import_id = "fixture-import-" + lib.next++;
      lib.imports.push({import_id, title: body.title, characters: body.text.length, origin: "miner_import"});
      return ok({schema: "carbon.launchpad.library-import.v1", import_id, queued: true, origin: "miner_import", check_status: "UNCHECKED", read_at: "the next Graphite launch that hunts (RESEARCH or FULL with hunt set)"});
    },
    "plans/list": () => ok({schema: "carbon.launchpad.plans.v1", plans: entries()}),
    "plans/get": body => {
      const found = lib.plans.find(item => item.digest === body.plan);
      return found ? ok({schema: "carbon.launchpad.plan.v1", digest: found.digest, plan: copy(found.plan), untrusted: true, shown_as: "untrusted text"}) : refuse(404, "plan_not_found", "List your plans and send one of their digests.");
    },
    "plans/edit": body => {
      let document = body.plan_document;
      if (typeof document === "string") { try { document = JSON.parse(document); } catch (_) { document = null; } }
      if (!document || typeof document !== "object" || Array.isArray(document)) return refuse(400, "plan_document_required");
      PLANS_SENT.push(copy(document));
      if (document.schema !== "carbon.graphite.miner-plan.v1") return refuse(409, "plan_invalid");
      if (document.parent !== undefined && document.parent !== null && !lib.plans.some(item => item.digest === document.parent)) return refuse(404, "plan_not_found", "List your plans and send one of their digests.");
      const plan = {...document, created_by: "miner"};
      const reason = planRule(plan, lib);
      if (reason) return refuse(409, "plan_invalid", "The plan cites a card that is unknown or banned, or leaves out a pinned card. Correct it and save it. Reason: " + reason + ".");
      const digest = sha256(JSON.stringify(plan) + lib.next++);
      lib.plans.push({digest, created_by: "miner", parent: plan.parent, created_at: 1800000000 + lib.next, plan});
      return ok({schema: "carbon.launchpad.plan-edit.v1", digest, parent: plan.parent, created_by: "miner", launch_with: {agent: "graphite", graphite_mode: "BUILD", plan: digest}});
    },
  };
  // One request, through S4's gates: the closed request (exactly the fields
  // the listing declares), then the replay gate for a keyed write.
  state.libraryAnswer = request => {
    const name = request.path.slice("/api/v1/".length);
    if (!routes[name]) return {status: 404, body: {error: "route_not_found"}};
    const operation = name.startsWith("plans/") ? "plan_" + name.slice("plans/".length) : "library_" + name.slice("library/".length);
    const op = (state.operations || G().operations).find(item => item.operation === operation);
    const body = request.body || {};
    const fields = new Set([...(op?.required || []), ...(op?.optional || [])]);
    if (!op || Object.keys(body).some(key => !fields.has(key)) || op.required.some(key => !(key in body))) return refuse(400, "closed_request_required");
    const {idempotency_key: key, ...rest} = body;
    if (key === undefined) return routes[name](rest);
    const recorded = JSON.stringify([operation, rest]);
    const kept = lib.keys.get(key);
    if (kept) return kept.request === recorded ? kept.answer : refuse(409, "operation_replay_conflict");
    const answer = routes[name](rest);
    // A refused write frees its key; an answer is kept with it.
    if (!(answer.status >= 400)) lib.keys.set(key, {request: recorded, answer});
    return answer;
  };
  state.script.push({keep: true, match: request => /^\/api\/v1\/(library|plans)\//.test(request.path), answer: state.libraryAnswer});
  return lib;
}
// A launchable world whose controller offers Graphite and the Library.
function graphiteWorld(overrides = {}) {
  const state = world({caps: copy(G().caps), options: copy(G().options), operations: copy(G().operations), ...overrides});
  libraryServer(state);
  return launchable(state, "graphite");
}
function graphiteRun(extra = {}) {
  return {...copy(G().run), ...extra};
}
const posts = (state, url) => state.posted.filter(entry => entry.path === url);
async function launchNow(page, state, id = "g".repeat(32)) {
  // U17: a Graphite launch needs both provider ceilings; set them where the
  // page asks, unless the scenario already did.
  page.window.CarbonControlCenter.goWizard("limits");
  await page.advance(0);
  if (/model-call ceiling/.test(page.text("wizard-next-reason"))) {
    await page.press(page.$("path-advanced"));
    await page.type(page.$("ceiling-provider_attempts"), "200");
    await page.type(page.$("ceiling-provider_nanodollars"), "5");
  }
  page.window.CarbonControlCenter.goWizard("launch");
  await page.advance(0);
  assert.equal(page.$("research-launch").disabled, false, "launch is ready: " + page.text("wizard-launch-reason"));
  state.script.push({match: r => r.path === "/api/v1/research" && r.method === "POST", answer: {body: {id}}});
  await page.press(page.$("research-launch"));
  return lastPost(state, "/api/v1/research").body;
}
async function toAgentStep(page) {
  page.window.CarbonControlCenter.goWizard("agent");
  await page.advance(0);
}
const GRAPHITE_KEYS = ["graphite_mode", "graphite_edition", "research_share", "plan", "hunt", "limits", "submission_policy"];
const planHref = digest => "#library/plans/" + encodeURIComponent(digest);
const usd = nano => "$" + String(Number((nano / 1e9).toPrecision(2)));

scenario("Graphite: offered in place of the autonomous agent, which is said to be replaced", async () => {
  const state = graphiteWorld();
  assert.ok(!state.caps.agents.choices.some(choice => choice.launch_agent === "autonomous"), "the controller no longer lists the autonomous agent");
  const page = await open(state);
  await wizardTo(page, "agent", "graphite");
  const offered = [...all(page, "#research-selects input")].map(input => input.value);
  assert.ok(offered.includes("graphite") && !offered.includes("autonomous"), String(offered));
  assert.equal(one(page, "#wizard-graphite").hidden, false, "Graphite's choices show once it is chosen");
  page.go("#agents");
  await page.advance(0);
  assert.match(page.text(one(page, "#agent-catalog [data-agent=replaced]")), /Replaced by Graphite for new campaigns/);
  assert.match(page.text(one(page, "#agent-catalog [data-agent=graphite]")), /Open the Library/);
  // A template saved with the autonomous agent is refused with the reason,
  // though the controller no longer lists that agent at all.
  const local = new Storage();
  local.setItem("carbon.launchpad.launch-templates.v1", JSON.stringify({old: {agent: "autonomous"}}));
  const second = await open(graphiteWorld(), {localStorage: local});
  await wizardTo(second, "limits", "graphite");
  await second.press(second.$("template-load"));
  assert.match(second.text("message"), /not loaded: Carbon's autonomous agent was replaced by Graphite/);
  // A controller between versions that lists both: the autonomous agent is
  // not offered for a new launch.
  const both = graphiteWorld();
  both.caps.agents.choices.push({...copy(both.caps.agents.choices.find(choice => choice.id === "graphite")), id: "autonomous", launch_agent: "autonomous", label: "Carbon's autonomous research agent"});
  const third = await open(both);
  await wizardTo(third, "agent", "graphite");
  assert.ok(![...all(third, "#research-selects input")].some(input => input.value === "autonomous"), "never offered for a new launch");
  // Choosing Manual hides Graphite's choices; a manual launch carries none.
  await toAgentStep(page);
  await page.press(byValue(page, "#research-selects input", "manual"));
  assert.equal(one(page, "#wizard-graphite").hidden, true);
  const body = await launchNow(page, state);
  assert.equal(body.agent, "none");
  for (const key of GRAPHITE_KEYS) assert.ok(!(key in body), "a manual launch carries no " + key);
  // Where Graphite does not run, as each Challenge's setup_offers says: not
  // offered there, before any launch is tried.
  const nowhere = graphiteWorld();
  for (const entry of nowhere.caps.challenges) if (entry.setup_offers) entry.setup_offers.graphite = false;
  const fourth = await open(nowhere);
  fourth.go("#launch");
  await fourth.advance(0);
  await fourth.press(byValue(fourth, "#wizard-challenges input", listedChallenge().challenge_id + "@" + listedChallenge().version));
  await fourth.press(fourth.$("wizard-next"));
  assert.equal(byValue(fourth, "#research-selects input", "graphite").disabled, true);
  assert.match(fourth.text("research-selects"), /Not offered for .*graphite not offered for challenge/);
  clean(page); clean(second); clean(third); clean(fourth);
});

scenario("Graphite: each mode launches with exactly its own fields; the hunt is off until asked", async () => {
  const state = graphiteWorld();
  const offer = state.options.graphite;
  assert.ok(offer.hunt.max_records > offer.hunt.default_records, "the controller's bound is not its default");
  const page = await open(state);
  await wizardTo(page, "agent", "graphite");
  // Full is the default, with a 10% research share and no hunt.
  assert.ok(one(page, "#wizard-graphite-mode-full").checked);
  assert.equal(page.$("wizard-research-share").value, "10");
  assert.equal(page.$("wizard-research-share").step, "0.01");
  assert.equal(page.$("wizard-hunt").checked, false, "the hunt is off until the miner turns it on");
  assert.equal(one(page, "#wizard-graphite-plan-box").hidden, true);
  // With no model ceiling, the share limits nothing yet, and says so.
  assert.match(page.text("wizard-research-share-note"), /set no model-spend or model-call ceiling, so this share does not limit research yet/);
  let body = await launchNow(page, state);
  assert.equal(body.agent, "graphite");
  assert.equal(body.graphite_mode, "FULL");
  assert.equal(body.research_share, 0.1);
  for (const key of ["hunt", "plan", "limits"]) assert.ok(!(key in body), "a default launch carries no " + key);
  assert.equal(body.model, G().caps.model.setup_choice.model_id, "Graphite runs on the miner's chosen model");
  // Turned on, the hunt reads the controller's default number of papers.
  await toAgentStep(page);
  await page.press(page.$("wizard-hunt"));
  assert.equal(page.$("wizard-hunt-records").value, String(offer.hunt.default_records));
  body = await launchNow(page, state);
  assert.deepEqual(body.hunt, {max_records: offer.hunt.default_records});
  // A typed share is sent exactly as the fraction it names.
  await toAgentStep(page);
  await page.type(page.$("wizard-research-share"), "12.5");
  page.$("wizard-research-share").blur();
  body = await launchNow(page, state);
  assert.equal(body.research_share, 0.125);
  // Research: the hunt as chosen, no share, no plan.
  await toAgentStep(page);
  await page.press(one(page, "#wizard-graphite-mode-research"));
  assert.equal(one(page, "#wizard-graphite-share").hidden, true);
  body = await launchNow(page, state);
  assert.equal(body.graphite_mode, "RESEARCH");
  assert.deepEqual(body.hunt, {max_records: offer.hunt.default_records});
  assert.ok(!("research_share" in body) && !("plan" in body));
  await toAgentStep(page);
  await page.press(page.$("wizard-hunt"));
  body = await launchNow(page, state);
  assert.ok(!("hunt" in body), "turned off: no hunt");
  // Build: the controller runs no hunt in Build (its options say where a
  // hunt runs), so none is offered or sent, though one was on for Research.
  assert.deepEqual(offer.hunt.modes, ["RESEARCH", "FULL"]);
  await toAgentStep(page);
  await page.press(page.$("wizard-hunt"));
  await page.press(one(page, "#wizard-graphite-mode-build"));
  assert.equal(one(page, "#wizard-graphite-hunt").hidden, true, "Build runs no hunt");
  body = await launchNow(page, state);
  assert.equal(body.graphite_mode, "BUILD");
  for (const key of ["plan", "hunt", "research_share", "limits"]) assert.ok(!(key in body), key);
  // Build from the Library's plan.
  await toAgentStep(page);
  const picker = page.$("wizard-graphite-plan");
  const digest = G().library.plans[0].digest;
  assert.ok([...picker.options].some(option => option.value === digest), "the Library's plan is offered");
  assert.match(page.text("wizard-graphite-plan-note"), /1 plan in your Library/);
  await page.change(picker, digest);
  assert.equal(one(page, "#wizard-graphite-hunt").hidden, true);
  body = await launchNow(page, state);
  assert.equal(body.plan, digest);
  assert.ok(!("hunt" in body), "a Build from a plan never hunts");
  page.window.CarbonControlCenter.goWizard("review");
  await page.advance(0);
  assert.match(page.text("wizard-review"), /Build mode · normal submission behavior · plan /);
  // Back to Full: the plan chosen for Build stays with Build.
  await toAgentStep(page);
  await page.press(one(page, "#wizard-graphite-mode-full"));
  body = await launchNow(page, state);
  assert.equal(body.graphite_mode, "FULL");
  assert.ok(!("plan" in body), "a Full launch carries no plan: its research writes one");
  // With a model-spend ceiling, the share is said in dollars.
  page.window.CarbonControlCenter.goWizard("limits");
  await page.advance(0);
  await page.press(page.$("path-advanced"));
  const ceiling = page.$("ceiling-provider_nanodollars");
  assert.ok(ceiling, "the model-spend ceiling is offered");
  // Only the spend ceiling, so the note names the share in dollars alone
  // (launchNow set both for the launches above, U17).
  await page.type(page.$("ceiling-provider_attempts"), "");
  await page.type(ceiling, "2");
  ceiling.blur();
  await toAgentStep(page);
  assert.match(page.text("wizard-research-share-note"), /% of your model budget: \$[0-9.]+ of your .* model spend\. When that is used, research stops \(research share reached\)/);
  clean(page);
});

scenario("Graphite: the edition is chosen from the controller's list, v1 by default, and sent as graphite_edition", async () => {
  const V1 = "carbon.graphite.miner-edition.v1";
  const V2 = "carbon.graphite.miner-edition.v2";
  const state = graphiteWorld();
  const listed = state.options.graphite.editions;
  assert.deepEqual(listed.map(item => [item.id, item.default]), [[V1, true], [V2, false]], "the options list both editions, v1 the default");
  const page = await open(state);
  await wizardTo(page, "agent", "graphite");
  const box = one(page, "#wizard-graphite-editions");
  assert.equal(box.hidden, false, "the edition choice shows once Graphite is chosen");
  const inputs = [...all(page, "input[name=wizard-graphite-edition]")];
  assert.deepEqual(inputs.map(input => input.value), [V1, V2], "one choice per listed edition, in the controller's order");
  assert.deepEqual(inputs.map(input => input.checked), [true, false], "v1 is chosen by default");
  assert.match(page.text(box), /carbon\.graphite\.miner-edition\.v1 · the default/);
  assert.match(page.text(box), /The depth edition/);
  let body = await launchNow(page, state);
  assert.equal(body.graphite_edition, V1, "the default is sent as chosen");
  await toAgentStep(page);
  await page.press(byValue(page, "input[name=wizard-graphite-edition]", V2));
  assert.equal(byValue(page, "input[name=wizard-graphite-edition]", V2).checked, true);
  page.window.CarbonControlCenter.goWizard("review");
  await page.advance(0);
  assert.match(page.text("wizard-review"), /Graphite edition.*carbon\.graphite\.miner-edition\.v2 · The depth edition/s);
  body = await launchNow(page, state);
  assert.equal(body.graphite_edition, V2, "a v2 pick is posted as graphite_edition");
  assert.equal(body.graphite_mode, "FULL", "the mode is unchanged by the edition");
  clean(page);
  // A controller that lists no editions: none is offered or sent, and its
  // own default runs.
  const older = graphiteWorld();
  delete older.options.graphite.editions;
  delete older.caps.graphite.editions;
  const olderPage = await open(older);
  await wizardTo(olderPage, "agent", "graphite");
  assert.equal(one(olderPage, "#wizard-graphite-editions").hidden, true);
  body = await launchNow(olderPage, older);
  assert.ok(!("graphite_edition" in body), "no edition is sent where none is listed");
  clean(olderPage);
});

scenario("Graphite: a first launch works by default (practice-only retains; the share fits one call at the ceiling)", async () => {
  // Test Runner's filming run: without 'retain before submit' a practice-only Graphite launch
  // was refused 'registration required', and 10% of a 1.5 USD ceiling cannot pay one reserved call.
  const state = graphiteWorld({setup: practisingSetup()});
  state.operations = state.operations.map(op => op.operation === "launch" ? {...op, optional: [...op.optional, "submission_policy"]} : op);
  // The miner's chosen model is a priced one: each call holds spend (an unpriced model holds none).
  const chosen = state.caps.model.setup_choice;
  const defaults = (state.caps.model.input_window.graphite_defaults ||= {});
  (defaults[chosen.provider_id] ||= {})[chosen.model_id] = copy(state.options.graphite.input_window.launch_default);
  const page = await open(state);
  await wizardTo(page, "agent", "graphite");
  assert.equal(page.$("wizard-retain-before-submit").checked, true, "a miner practising without registering retains by default");
  assert.equal(page.$("wizard-research-share").value, "10", "with no model-spend ceiling set the share is the controller's default");
  page.window.CarbonControlCenter.goWizard("limits");
  await page.advance(0);
  await page.press(page.$("path-advanced"));
  await page.type(page.$("ceiling-provider_attempts"), "200");
  await page.type(page.$("ceiling-provider_nanodollars"), "1.5");
  page.$("ceiling-provider_nanodollars").blur();
  await toAgentStep(page);
  const perCall = state.options.graphite.input_window.launch_default.per_call_reservation_nanodollars;
  const shown = Number(page.$("wizard-research-share").value);
  assert.ok(shown > 10, "the default share is raised above 10% so one call fits a 1.5 USD ceiling: " + shown);
  assert.ok(perCall <= 1.5e9 * shown / 100, "one reserved call fits the share of the ceiling");
  const body = await launchNow(page, state);
  assert.equal(body.submission_policy, "retain_only_v1");
  assert.ok(body.research_share * 1.5e9 >= perCall, "the launch's share pays one call");
  // A share the miner types is never overridden.
  await toAgentStep(page);
  await page.type(page.$("wizard-research-share"), "10");
  page.$("wizard-research-share").blur();
  const typed = await launchNow(page, state, "h".repeat(32));
  assert.equal(typed.research_share, 0.1);
  clean(page);
});
scenario("Graphite: retain before submit is visible, opt-in, and sent only when declared", async () => {
  const state = graphiteWorld();
  state.operations = state.operations.map(op => op.operation === "launch" ? {...op, optional: [...op.optional, "submission_policy"]} : op);
  const page = await open(state);
  await wizardTo(page, "agent", "graphite");
  const retain = page.$("wizard-retain-before-submit");
  assert.equal(retain.checked, false);
  assert.match(page.text("wizard-graphite-retain"), /no commitment or validator submission; off by default/);
  let body = await launchNow(page, state);
  assert.ok(!("submission_policy" in body), "the historical default omits the field");
  await toAgentStep(page);
  await page.press(retain);
  page.window.CarbonControlCenter.goWizard("review");
  await page.advance(0);
  assert.match(page.text("wizard-review"), /retain selected candidate for review; no commit or validator submission/);
  body = await launchNow(page, state);
  assert.equal(body.submission_policy, "retain_only_v1");
  await toAgentStep(page);
  await page.press(one(page, "#wizard-graphite-mode-research"));
  assert.equal(page.$("wizard-graphite-retain").hidden, true);
  page.window.CarbonControlCenter.goWizard("review");
  await page.advance(0);
  assert.match(page.text("wizard-review"), /research plan only; no selected candidate or submission/);
  assert.doesNotMatch(page.text("wizard-review"), /retain selected candidate/);
  body = await launchNow(page, state);
  assert.equal(body.graphite_mode, "RESEARCH");
  assert.ok(!("submission_policy" in body), "Research cannot retain a selected candidate");
  await toAgentStep(page);
  await page.press(one(page, "#wizard-graphite-mode-build"));
  assert.equal(page.$("wizard-retain-before-submit").checked, true, "the hidden choice survives mode changes");
  body = await launchNow(page, state);
  assert.equal(body.graphite_mode, "BUILD");
  assert.equal(body.submission_policy, "retain_only_v1", "Build carries the same explicit choice");
  await toAgentStep(page);
  await page.press(page.$("wizard-retain-before-submit"));
  body = await launchNow(page, state);
  assert.ok(!("submission_policy" in body), "turning retain off restores omission");
  clean(page);

  const old = graphiteWorld();
  old.operations = old.operations.map(op => op.operation === "launch"
    ? {...op, optional: op.optional.filter(name => name !== "submission_policy")}
    : op);
  const olderPage = await open(old);
  await wizardTo(olderPage, "agent", "graphite");
  await olderPage.press(olderPage.$("wizard-retain-before-submit"));
  assert.equal(olderPage.$("wizard-next").disabled, true);
  assert.match(olderPage.text("wizard-next-reason"), /launch does not take submission_policy/);
  assert.equal(posts(old, "/api/v1/research").length, 0);
  clean(olderPage);
});

scenario("Graphite: a choice the controller's launch does not take blocks the launch, never dropped", async () => {
  const state = graphiteWorld();
  state.operations = state.operations.map(op => op.operation === "launch" ? {...op, optional: op.optional.filter(name => name !== "graphite_mode")} : op);
  const page = await open(state);
  await wizardTo(page, "agent", "graphite");
  await page.press(one(page, "#wizard-graphite-mode-research"));
  assert.equal(page.$("wizard-next").disabled, true, "a Research launch sent without its mode would run as Full");
  assert.match(page.text("wizard-next-reason"), /launch does not take graphite_mode, so these choices cannot be sent\. Next: update Carbon/);
  page.window.CarbonControlCenter.goWizard("launch");
  await page.advance(0);
  assert.equal(page.$("research-launch").disabled, true);
  assert.equal(posts(state, "/api/v1/research").length, 0);
  clean(page);
});

scenario("Graphite: the hunt estimate is Carbon's for the chosen model, else the model's listed price; queries keep to the closed grammar", async () => {
  const state = graphiteWorld({setup: copy(fx.setup_send)});
  // The controller's estimate is for another model: the chosen model's
  // listed price is used, at the controller's Reader tokens per paper.
  const hunt = state.options.graphite.hunt;
  hunt.estimate = {...hunt.estimate, model: "another:model", nanodollars_per_abstract: 1};
  const tokens = hunt.estimate.reader_tokens_per_abstract;
  const page = await open(state);
  await wizardTo(page, "model", "graphite");
  const model = state.caps.model.providers.find(row => row.id === "openai-responses").models[0].id;
  await page.press(byValue(page, "#wizard-model input", "openai-responses/" + model));
  await toAgentStep(page);
  await page.press(page.$("wizard-hunt"));
  const pricing = fx.setup_send.choices.inference.find(choice => choice.id === "openai-responses").models.find(entry => entry.model_id === model).pricing;
  const each = tokens.input * pricing.input + tokens.output * pricing.output_including_reasoning;
  const records = hunt.default_records;
  const estimate = page.text("wizard-hunt-estimate");
  assert.ok(estimate.includes("about " + usd(each * records) + " for up to " + records + " papers"), estimate);
  assert.ok(estimate.includes(usd(each) + " each") && estimate.includes(tokens.input + " input and " + tokens.output + " output tokens a paper"), estimate);
  assert.match(estimate, /skipped before any model call/);
  await page.type(page.$("wizard-hunt-records"), "50");
  assert.ok(page.text("wizard-hunt-estimate").includes(usd(each * 50) + " for up to 50 papers"));
  // Past the controller's own bound: said here, before anything is sent.
  await page.type(page.$("wizard-hunt-records"), String(hunt.max_records + 1));
  assert.equal(page.$("wizard-next").disabled, true);
  assert.match(page.text("wizard-next-reason"), new RegExp("whole number from 1 to " + hunt.max_records));
  await page.type(page.$("wizard-hunt-records"), "50");
  // The closed grammar: refused here before anything is sent.
  const queries = page.$("wizard-hunt-queries");
  for (const [typed, said] of [["neural operator AND surrogate:pde", /characters other than letters/], ["one two three four five six seven", /more than 6 terms/], [Array.from({length: 9}, (_, i) => "query " + i).join("\n"), /at most 8 queries/], ["a" + "b".repeat(40) + " surrogate", /a term longer than 40 characters/]]) {
    await page.type(queries, typed);
    assert.equal(page.$("wizard-next").disabled, true, typed);
    assert.match(page.text("wizard-next-reason"), /hunt query invalid/);
    assert.match(page.text("wizard-next-reason"), said);
  }
  await page.type(queries, "residual MLP surrogate\n  neural   operator  \n\n");
  queries.blur();
  assert.equal(page.$("wizard-next").disabled, false, page.text("wizard-next-reason"));
  const body = await launchNow(page, state);
  assert.deepEqual(body.hunt, {max_records: 50, queries: ["residual MLP surrogate", "neural operator"]});
  // A model with no listed price (setup's choice, priced live): no figure.
  page.window.CarbonControlCenter.goWizard("model");
  await page.advance(0);
  await page.press(byValue(page, "#wizard-model input", G().caps.model.setup_choice.provider_id + "/" + G().caps.model.setup_choice.model_id));
  await toAgentStep(page);
  assert.match(page.text("wizard-hunt-estimate"), /No price is listed here for this model/);
  // The controller's own figure, when it is for the model chosen.
  const second = graphiteWorld({setup: copy(fx.setup_send)});
  second.options.graphite.hunt.estimate = {...second.options.graphite.hunt.estimate, model: "openai-responses:" + model, nanodollars_per_abstract: 123456};
  const other = await open(second);
  await wizardTo(other, "model", "graphite");
  await other.press(byValue(other, "#wizard-model input", "openai-responses/" + model));
  await toAgentStep(other);
  await other.press(other.$("wizard-hunt"));
  const stated = other.text("wizard-hunt-estimate");
  assert.ok(stated.includes("about " + usd(123456 * records) + " for up to " + records + " papers (" + usd(123456) + " each, at Carbon's estimate for " + model + ")"), stated);
  clean(page); clean(other);
});

scenario("Graphite: per-epoch limits are optional; blank sends none, set sends whole numbers", async () => {
  const state = graphiteWorld();
  const page = await open(state);
  await wizardTo(page, "limits", "graphite");
  await page.press(page.$("path-advanced"));
  // U17: Graphite's two provider ceilings, which every Graphite launch needs.
  await page.type(page.$("ceiling-provider_attempts"), "200");
  await page.type(page.$("ceiling-provider_nanodollars"), "5");
  assert.equal(one(page, "#graphite-limits").hidden, false);
  for (const key of ["calls_per_epoch", "trials_per_epoch", "planner_calls"]) assert.equal(page.$("graphite-limit-" + key).value, "", key);
  assert.match(page.text("graphite-limits"), /only your campaign's own limits bind/);
  await page.type(page.$("graphite-limit-calls_per_epoch"), "0");
  assert.equal(page.$("wizard-next").disabled, true);
  assert.ok(page.text("wizard-next-reason").includes("per-round limits: model calls per round is a whole number from 1 to " + state.options.graphite.limits.maximum), page.text("wizard-next-reason"));
  assert.equal(page.$("graphite-limit-calls_per_epoch").max, String(state.options.graphite.limits.maximum), "the input's bound is the controller's");
  await page.type(page.$("graphite-limit-calls_per_epoch"), String(state.options.graphite.limits.maximum + 1));
  assert.equal(page.$("wizard-next").disabled, true, "past the controller's own maximum");
  await page.type(page.$("graphite-limit-calls_per_epoch"), "60");
  await page.type(page.$("graphite-limit-planner_calls"), "12");
  page.$("graphite-limit-planner_calls").blur();
  let body = await launchNow(page, state);
  assert.deepEqual(body.limits, {calls_per_epoch: 60, planner_calls: 12});
  page.window.CarbonControlCenter.goWizard("limits");
  await page.advance(0);
  await page.type(page.$("graphite-limit-calls_per_epoch"), "");
  await page.type(page.$("graphite-limit-planner_calls"), "");
  page.$("graphite-limit-planner_calls").blur();
  body = await launchNow(page, state);
  assert.ok(!("limits" in body), "blank: only the campaign's own limits bind");
  clean(page);
});

scenario("Graphite: a template carries its choices, as launch fields, and loads them back", async () => {
  const state = graphiteWorld();
  const page = await open(state);
  await wizardTo(page, "agent", "graphite");
  await page.press(one(page, "#wizard-graphite-mode-research"));
  await page.press(page.$("wizard-hunt"));
  await page.type(page.$("wizard-hunt-records"), "40");
  page.$("wizard-hunt-records").blur();
  page.window.CarbonControlCenter.goWizard("limits");
  await page.advance(0);
  await page.type(page.$("template-name"), "research forty");
  await page.press(page.$("template-save"));
  const saved = JSON.parse(page.window.localStorage.getItem("carbon.launchpad.launch-templates.v1"))["research forty"];
  assert.deepEqual(saved, {agent: "graphite", graphite_mode: "RESEARCH", graphite_edition: "carbon.graphite.miner-edition.v1", hunt: {max_records: 40}});
  await toAgentStep(page);
  await page.press(one(page, "#wizard-graphite-mode-build"));
  page.window.CarbonControlCenter.goWizard("limits");
  await page.advance(0);
  await page.press(page.$("template-load"));
  assert.match(page.text("message"), /loaded/);
  const body = await launchNow(page, state);
  assert.equal(body.graphite_mode, "RESEARCH");
  assert.deepEqual(body.hunt, {max_records: 40});
  clean(page);
});

scenario("Graphite: the campaign shows its stage, plan, research and build spend, the hunt, and an ended campaign as ended", async () => {
  const state = graphiteWorld();
  const run = graphiteRun();
  state.runs = [run];
  state.view = copy(G().view);
  const page = await open(state);
  page.go("#campaigns");
  await page.advance(0);
  assert.match(page.text(one(page, "#research-runs a.campaign-card")), /Graphite · Full mode · Building/);
  page.go("#campaigns/" + run.id + "/live");
  await page.advance(0);
  await refresh(page);
  const box = () => one(page, "#campaign-detail [data-part=graphite]");
  assert.equal(box().hidden, false);
  const text = page.text(box());
  const g = state.view.graphite, spend = state.view.tiles.spend;
  const research = g.research_spent.provider_nanodollars;
  assert.match(text, /Graphite · Full mode/);
  assert.match(text, /Now: Building/);
  // Each stage with its state; the Planner stopped at the research share.
  assert.ok(text.includes("StagesHunt: done · Plan: stopped (research share reached) · Build: running"), text);
  // The cap the share sets, as the campaign states it.
  assert.equal(g.research_cap.provider_nanodollars, Math.floor(spend.ceiling_nanodollars * 0.1));
  assert.ok(text.includes("Research spend" + usd(research) + " · its share 10% (up to " + usd(g.research_cap.provider_nanodollars) + " of your " + usd(spend.ceiling_nanodollars) + ")"), text);
  assert.ok(text.includes("Build spend" + usd(spend.used_nanodollars - research)), text);
  assert.ok(text.includes("Research model calls" + g.research_spent.provider_attempts), text);
  assert.ok(text.includes("2 found on arXiv · 1 already known, not paid for again · 0 set aside at first reading · 1 read into your Library · 2 Reader calls · cost " + usd(g.hunt.cost_nanodollars)), text);
  assert.ok(!text.includes("literature fetch failed"), "arXiv answered");
  // The plan, read from the Library by its digest: its first hypotheses.
  const plan = G().library.plans[0].plan;
  assert.ok(text.includes(plan.hypotheses[0].hypothesis) && text.includes(plan.hypotheses[2].hypothesis), text);
  assert.ok(!text.includes(plan.hypotheses[3].hypothesis), "three shown, the rest in the Library");
  assert.match(text, /1 more in the Library/);
  assert.equal(one(page, "#campaign-detail [data-part=graphite] a.link").getAttribute("href"), planHref(g.plan_digest));
  // arXiv unreachable (the hunt report's FAILED_INFRA, counted 0 or 1 by
  // the view): said, with its next step, and never as a verdict on a paper.
  state.view = copy(G().view);
  state.view.graphite.hunt.failed_infra = 1;
  for (let i = 0; i < 3; i++) await refresh(page);
  assert.match(page.text(box()), /Could not be reached, so the hunt ended where it was \(literature fetch failed\)\. That is not a verdict on any paper.*Next: hunt again in a later campaign\./);
  // Ended: the campaign says so, with the stage it ended in.
  run.state = "COMPLETED";
  state.view.campaign.state = "COMPLETED";
  for (let i = 0; i < 3; i++) await refresh(page);
  assert.match(page.text(box()), /Now: Done \(last stage: building\)/);
  page.go("#campaigns");
  await page.advance(0);
  assert.match(page.text(one(page, "#research-runs a.campaign-card")), /Graphite · Full mode · Done \(last stage: building\)/);
  // Finished as Graphite says it (its stage `complete`): done, no more.
  page.go("#campaigns/" + run.id + "/live");
  await page.advance(0);
  state.view = copy(state.view);
  state.view.graphite.stage = "complete";
  for (let i = 0; i < 3; i++) await refresh(page);
  assert.match(page.text(box()), /Now: Done(?! \()/);
  // A campaign without Graphite: the part is there, hidden, and empty.
  page.go("#campaigns/" + run.id + "/live");
  await page.advance(0);
  const plain = copy(G().view);
  plain.graphite = null;
  state.view = plain;
  for (let i = 0; i < 3; i++) await refresh(page);
  assert.equal(one(page, "#campaign-detail [data-part=graphite]").hidden, true);
  clean(page);
});

// GRAPHITE-PLAN-OUTPUT-CAP: a FULL campaign (or a BUILD with no chosen plan)
// whose Planner's replies were cut at the output cap ends without a planless
// build (graphite_plan_output_cap);
// the plan stage names the cap and the step, as the campaign view states it.
scenario("Graphite: a plan cut at the output cap names the cap and the step, and its build did not run", async () => {
  const state = graphiteWorld();
  const run = graphiteRun({state: "COMPLETED"});
  state.runs = [run];
  state.view = copy(G().view);
  state.view.graphite.stages = copy(G().plan_output_cap_stages);
  state.view.graphite.stage = "complete";
  state.view.campaign.state = "COMPLETED";
  const plan = state.view.graphite.stages.find(item => item.stage === "plan");
  assert.equal(plan.cause, "turn_hit_output_cap");
  assert.equal(plan.output_cap, 2048);
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/live");
  await page.advance(0);
  await refresh(page);
  const box = one(page, "#campaign-detail [data-part=graphite]");
  const text = page.text(box);
  assert.ok(text.includes("StagesHunt: done · Plan: stopped (replies truncated at 2,048 output tokens) · Build: stopped (graphite plan output cap)"), text);
  assert.ok(text.includes("Plan cut shortReplies were cut at 2,048 output tokens. Set max output tokens higher (the model's maximum if you know it) and launch again."), text);
  const cut = [...all(page, "#campaign-detail [data-part=graphite] dd")].filter(dd => dd.dataset.code === "turn_hit_output_cap");
  assert.equal(cut.length, 1);
  assert.equal(cut[0].className, "reason");
  // A plan stopped at the research share names no cap and no step.
  state.view = copy(G().view);
  for (let i = 0; i < 3; i++) await refresh(page);
  assert.ok(!page.text(one(page, "#campaign-detail [data-part=graphite]")).includes("cut short"));
  clean(page);
});

scenario("Graphite: Review warns when Carbon knows no output maximum for the model, and not once a cap is set", async () => {
  const state = graphiteWorld();
  const choice = state.caps.model.setup_choice;
  const fallback = state.caps.model.output_cap.defaults[choice.provider_id][choice.model_id];
  assert.equal(choice.provider_id, "chutes");
  assert.deepEqual([fallback.basis, fallback.max_output_tokens], ["no_documented_maximum", 2048]);
  const page = await open(state);
  await wizardTo(page, "model", "graphite");
  page.window.CarbonControlCenter.goWizard("review");
  await page.advance(0);
  const warning = "Max output warningCarbon knows no output maximum for " + choice.model_id + ", so each reply is capped at the conservative 2,048 tokens, which can cut a Planner's plan short. Set max output to the model's own maximum.";
  assert.ok(page.text("wizard-review").includes(warning), page.text("wizard-review"));
  // The miner's own cap: the warning goes.
  page.window.CarbonControlCenter.goWizard("model");
  await page.advance(0);
  await page.type(page.$("wizard-max-output"), "16384");
  page.window.CarbonControlCenter.goWizard("review");
  await page.advance(0);
  assert.match(page.text("wizard-review"), /Max output16,384 tokens per reply, your cap/);
  assert.ok(!page.text("wizard-review").includes("Max output warning"), page.text("wizard-review"));
  clean(page);
  // A model whose maximum Carbon records: no warning.
  const documented = graphiteWorld();
  documented.caps.model.output_cap.defaults[choice.provider_id][choice.model_id] = {max_output_tokens: 32768, basis: "model_documented_maximum"};
  const second = await open(documented);
  await wizardTo(second, "model", "graphite");
  second.window.CarbonControlCenter.goWizard("review");
  await second.advance(0);
  assert.match(second.text("wizard-review"), /Max outputNot set: 32,768 tokens \(this model's documented maximum\)/);
  assert.ok(!second.text("wizard-review").includes("Max output warning"), second.text("wizard-review"));
  clean(second);
});

scenario("Library: every card says where it came from and UNCHECKED; search ranks with reasons", async () => {
  const state = graphiteWorld();
  const page = await open(state);
  page.go("#library");
  await page.advance(0);
  assert.match(page.text("library-body"), /Your pins and bans/);
  assert.ok(!/Battery/.test(page.text(page.$("library-challenge"))), "the Rank dropdown lists only what the wizard offers, never Battery");
  await page.type(page.$("library-query"), "mlp");
  await page.press(page.$("library-search-go"));
  const sent = lastPost(state, "/api/v1/library/search").body;
  const chosen = selectable();
  assert.deepEqual(sent, {query: "mlp", challenge: chosen.challenge_id, challenge_version: chosen.version, card_limit: 20});
  const cards = [...all(page, "#library-body [data-part=results] .lib-card")];
  const expected = G().library.cards.filter(card => /mlp/i.test(card.title + card.technique) && !G().library.bans.includes(card.card_id));
  assert.deepEqual(cards.map(node => node.dataset.card).sort(), expected.map(card => card.card_id).sort());
  for (const node of cards) {
    const card = expected.find(item => item.card_id === node.dataset.card);
    assert.equal(one(page, "#library-body [data-part=results] [data-card=" + card.card_id + "] [data-origin]").dataset.origin, card.origin);
    assert.ok(node.textContent.includes({shared: "Shared pack", miner_hunt: "Your hunt", miner_import: "Your import"}[card.origin]), card.card_id);
    assert.equal(node.querySelector("[data-check]").textContent, "UNCHECKED");
    assert.ok(node.textContent.includes("Relevance " + card.score + " of 3"));
    for (const reason of card.reasons) assert.ok(node.textContent.includes(reason), reason);
  }
  // Buildable under the Challenge's contract, as the ranking flags it.
  assert.equal(one(page, "#library-body [data-part=results] [data-card=fixture-shared-0001] [data-buildable]").dataset.buildable, "yes");
  // The banned card is never shown, here or in the results.
  assert.ok(!page.text(one(page, "#library-body [data-part=results]")).includes("banned MLP variant"));
  // Even when a controller serves one by mistake.
  state.library.leakBans = true;
  await page.press(page.$("library-search-go"));
  assert.ok(!page.text(one(page, "#library-body [data-part=results]")).includes("banned MLP variant"), "a banned card is never shown in results");
  state.library.leakBans = false;
  // Not buildable under the contract: a capability request candidate.
  await page.type(page.$("library-query"), "graph");
  await page.press(page.$("library-search-go"));
  const graph = one(page, "#library-body [data-part=results] [data-card=fixture-shared-0002]");
  assert.equal(graph.querySelector("[data-buildable]").dataset.buildable, "no");
  assert.match(graph.textContent, /Not buildable here: a capability request candidate/);
  // Your library: the shared pack, the private snapshot, imports waiting and
  // plans, as the controller states them; no count it did not give.
  const mine = () => page.text(one(page, "#library-body [data-part=mine]"));
  assert.match(mine(), /Shared pack: 1773 cards/);
  assert.match(mine(), /Search above finds them beside the shared pack/);
  assert.match(mine(), /1 plan in your library/);
  assert.ok(!/\b0 so far\b/.test(mine()), mine());
  // A shared pack that is missing is said, with its next step.
  state.library.shared_pack = {available: false, code: "literature_pack_missing"};
  for (let i = 0; i < 9; i++) await refresh(page);
  assert.match(mine(), /\(literature pack missing\)\. Next: re-run the installer with --update/);
  clean(page);
});

scenario("Library: pin and ban are the controller's operations, under a key, and steer what is shown", async () => {
  const state = graphiteWorld();
  const page = await open(state);
  page.go("#library");
  await page.advance(0);
  await page.type(page.$("library-query"), "mlp");
  await page.press(page.$("library-search-go"));
  const button = (id, action) => one(page, "#library-body [data-part=results] [data-card=" + id + "] button[data-curate=" + action + "]");
  const held = () => JSON.parse(page.window.sessionStorage.getItem("carbon.launchpad.pending-operation.v1") || "{}");
  // Already pinned: says so.
  assert.equal(button("fixture-shared-0001", "pin").getAttribute("aria-pressed"), "true");
  await page.press(button("fixture-hunt-0001", "pin"));
  const pin = lastPost(state, "/api/v1/library/pin");
  assert.deepEqual(Object.keys(pin.body).sort(), ["card_id", "idempotency_key"]);
  assert.equal(pin.body.card_id, "fixture-hunt-0001");
  assert.match(pin.body.idempotency_key, /^[0-9a-f-]{36}$/);
  assert.equal(button("fixture-hunt-0001", "pin").getAttribute("aria-pressed"), "true");
  assert.match(page.text(one(page, "#library-body [data-part=curation] [data-list=pin]")), /MLP width schedule/);
  // Ban: gone from the results, listed with Unban.
  await page.press(button("fixture-import-0001", "ban"));
  assert.equal(lastPost(state, "/api/v1/library/ban").body.card_id, "fixture-import-0001");
  assert.equal(all(page, "#library-body [data-part=results] [data-card=fixture-import-0001]").length, 0);
  const banned = one(page, "#library-body [data-part=curation] [data-list=ban]");
  assert.match(page.text(banned), /imported notes on MLP depth/);
  await page.press([...banned.querySelectorAll("button")].find(b => b.textContent === "Unban" && b.dataset.card === "fixture-import-0001"));
  assert.equal(lastPost(state, "/api/v1/library/unban").body.card_id, "fixture-import-0001");
  assert.ok(one(page, "#library-body [data-part=results] [data-card=fixture-import-0001]"));
  // A lost answer to a request that never arrived: the retry is the same
  // request under the same key, never a second one.
  state.script.unshift({match: r => r.path === "/api/v1/library/unpin", answer: {timeout: true}});
  await page.press(button("fixture-hunt-0001", "pin"));
  const lost = lastPost(state, "/api/v1/library/unpin").body.idempotency_key;
  assert.match(page.text("library-note"), /Not confirmed: .*same key/);
  assert.ok(state.library.pins.includes("fixture-hunt-0001"), "the lost request never arrived");
  await page.press(button("fixture-hunt-0001", "pin"));
  assert.equal(lastPost(state, "/api/v1/library/unpin").body.idempotency_key, lost, "the retry is replayed, never repeated");
  assert.equal(button("fixture-hunt-0001", "pin").getAttribute("aria-pressed"), "false");
  // A lost answer to a request that was done: once the library shows its
  // effect, its key is let go, so pinning again later is a new request
  // (never a replay of the first answer, which would pin nothing).
  state.script.unshift({match: r => r.path === "/api/v1/library/pin", answer: request => { state.libraryAnswer(request); return {timeout: true}; }});
  await page.press(button("fixture-hunt-0001", "pin"));
  const first = lastPost(state, "/api/v1/library/pin").body.idempotency_key;
  assert.ok(state.library.pins.includes("fixture-hunt-0001"), "the controller pinned it");
  assert.ok(held()["library_pin:fixture-hunt-0001"], "held while its outcome is unknown");
  for (let i = 0; i < 9; i++) await refresh(page);
  assert.equal(button("fixture-hunt-0001", "pin").getAttribute("aria-pressed"), "true");
  assert.ok(!held()["library_pin:fixture-hunt-0001"], "the library shows it pinned: its key is let go");
  await page.press(button("fixture-hunt-0001", "pin"));
  assert.ok(!state.library.pins.includes("fixture-hunt-0001"), "unpinned");
  await page.press(button("fixture-hunt-0001", "pin"));
  assert.notEqual(lastPost(state, "/api/v1/library/pin").body.idempotency_key, first, "a new request, under a new key");
  assert.ok(state.library.pins.includes("fixture-hunt-0001"), "pinned again");
  // A refusal is shown with the controller's next step, and lets the key go:
  // a card banned from another door since this page last read the library.
  state.library.bans.push("fixture-import-0001");
  await page.press(button("fixture-import-0001", "pin"));
  assert.match(page.text("library-note"), /Refused: card banned\. Next: You banned this card, so it is not served or pinned\. Lift the ban first\./);
  assert.ok(!state.library.pins.includes("fixture-import-0001"), "a refused pin pins nothing");
  assert.equal(page.window.sessionStorage.getItem("carbon.launchpad.pending-operation.v1"), "{}");
  clean(page);
});

scenario("Library: a route the controller does not have falls back to the operations door", async () => {
  const state = graphiteWorld();
  state.script.unshift({keep: true, match: r => r.path === "/api/v1/library/search", answer: {status: 404, body: {error: "route_not_found"}}});
  state.script.unshift({keep: true, match: r => r.path === "/api/v1/operations/library_search", answer: {body: {cards: [{...G().library.cards[0], check_status: "UNCHECKED", pinned: true}]}}});
  const page = await open(state);
  page.go("#library");
  await page.advance(0);
  await page.type(page.$("library-query"), "anything");
  await page.press(page.$("library-search-go"));
  assert.equal(lastPost(state, "/api/v1/operations/library_search").body.query, "anything");
  assert.ok(one(page, "#library-body [data-part=results] [data-card=fixture-shared-0001]"));
  // A refusal on the route itself is never retried elsewhere.
  state.script.unshift({match: r => r.path === "/api/v1/library/card", answer: {status: 404, body: {error: "card_not_found"}}});
  page.go("#library/card/nope");
  await page.advance(0);
  assert.equal(posts(state, "/api/v1/operations/library_card").length, 0);
  assert.match(page.text(one(page, "#library-body [data-part=card]")), /could not be read: card not found/);
  clean(page);
});

scenario("Library: an import queues text for the next launch that hunts", async () => {
  const state = graphiteWorld();
  const page = await open(state);
  page.go("#library/import");
  await page.advance(0);
  // Nothing to import: said here, nothing sent.
  await page.press(page.$("library-import-go"));
  assert.match(page.text("library-import-result"), /Write a title and the text/);
  assert.equal(posts(state, "/api/v1/library/import").length, 0);
  // Longer than an import carries: said here, nothing sent.
  await page.type(page.$("library-import-title"), "Too long");
  await page.type(page.$("library-import-text"), "x".repeat(20001));
  await page.press(page.$("library-import-go"));
  assert.match(page.text("library-import-result"), /at most 20,000 characters; this is 20,001/);
  assert.equal(posts(state, "/api/v1/library/import").length, 0);
  const notes = "Residual connections helped when the data was small.";
  await page.type(page.$("library-import-title"), "My notes on residual MLPs");
  await page.type(page.$("library-import-text"), notes);
  assert.equal(page.text("library-import-count"), notes.length + " / 20,000 characters");
  await page.press(page.$("library-import-go"));
  const sent = lastPost(state, "/api/v1/library/import").body;
  assert.deepEqual(Object.keys(sent).sort(), ["idempotency_key", "text", "title"]);
  assert.equal(sent.title, "My notes on residual MLPs");
  assert.equal(sent.text, notes);
  assert.match(page.text("library-import-result"), /Queued as fixture-import-1: “My notes on residual MLPs”/);
  assert.equal(page.$("library-import-title").value, "");
  assert.equal(page.$("library-import-text").value, "");
  assert.match(page.text(one(page, "#library-body [data-part=pending]")), new RegExp("My notes on residual MLPs · fixture-import-1 · " + notes.length + " characters"));
  clean(page);
});

scenario("Library: the plan editor checks a plan against Graphite's rule, then saves it as a new version", async () => {
  const state = graphiteWorld();
  const page = await open(state);
  const first = G().library.plans[0];
  const chosen = fx.caps.challenges.find(entry => entry.selectable); // the Challenge the fixture's own plan is written for
  page.go(planHref(first.digest));
  await page.advance(0);
  await refresh(page);
  const view = () => page.text(one(page, "#library-body [data-part=plan]"));
  assert.match(view(), /Written byGraphite's Planner/);
  assert.ok(view().includes("For" + chosen.title + " · v" + chosen.version), view());
  assert.ok(view().includes(first.plan.pins_considered[0].consideration), "how the Planner considered the pin");
  assert.ok(view().includes(first.plan.hypotheses[0].hypothesis));
  assert.ok(view().includes("Stops when: " + first.plan.hypotheses[0].stopping_rule));
  // Each cited card links to it and says where it came from.
  const cites = one(page, "#library-body [data-part=plan] .lib-cites");
  assert.deepEqual([...cites.querySelectorAll("[data-origin]")].map(node => node.dataset.origin), ["miner_hunt", "shared"]);
  assert.equal(cites.querySelector("a").getAttribute("href"), "#library/card/fixture-hunt-0001");
  await page.press(page.$("library-plan-edit"));
  assert.equal(page.$("library-plan-hypothesis-0").value, first.plan.hypotheses[0].hypothesis);
  assert.equal(page.$("library-plan-consider-0").value, first.plan.pins_considered[0].consideration, "the Planner's line for the pin is kept");
  await page.type(page.$("library-plan-hypothesis-0"), "A wider and deeper residual MLP lowers the practice error.");
  const save = () => page.press(page.$("library-plan-save"));
  const said = () => page.text("library-plan-result");
  // A pinned card the plan does not consider is refused here, before
  // anything is sent.
  await page.type(page.$("library-plan-consider-0"), "   ");
  await save();
  assert.match(said(), /say how the plan considers every pinned card: Fixture card: residual MLP surrogate .* \(plan invalid\)/);
  await page.type(page.$("library-plan-consider-0"), "Kept: the wider MLP builds on it.");
  // Citing a banned card, or something that is not a card id, is refused here too.
  await page.type(page.$("library-plan-cites-1"), "fixture-shared-0001\nfixture-shared-0003");
  await save();
  // (A banned card is never served, so it is named by its id.)
  assert.match(said(), /hypothesis 2 cites fixture-shared-0003, which you banned \(card banned\)/);
  await page.type(page.$("library-plan-cites-1"), "fixture-shared-0001, bad!id");
  await save();
  assert.match(said(), /hypothesis 2: “bad!id” is not a card id/);
  // A card that is in neither the pack nor the library is read first, and refused.
  await page.type(page.$("library-plan-cites-1"), "fixture-shared-0001, nowhere-0001");
  await save();
  assert.match(said(), /cites nowhere-0001, which is in neither the shared pack nor your library \(card not found\)/);
  // A recipe that is not a JSON object, and text longer than the rule takes.
  await page.type(page.$("library-plan-cites-1"), "fixture-shared-0001");
  await page.type(page.$("library-plan-recipe-1"), "[1, 2]");
  await page.type(page.$("library-plan-stopping_rule-2"), "x".repeat(2001));
  await save();
  assert.match(said(), /hypothesis 2: the recipe is a JSON object/);
  assert.match(said(), /hypothesis 3: its stopping rule is at most 2000 characters/);
  assert.equal(posts(state, "/api/v1/plans/edit").length, 0, "nothing was sent while the plan was refused here");
  await page.type(page.$("library-plan-recipe-1"), "");
  await page.type(page.$("library-plan-stopping_rule-2"), first.plan.hypotheses[2].stopping_rule);
  // Reorder: the third hypothesis first. Typed text survives the redraw.
  await page.press([...one(page, "#library-body [data-part=editor] [data-row='2']").querySelectorAll("button")].find(b => b.textContent === "Move up"));
  assert.equal(page.$("library-plan-hypothesis-0").value, "A wider and deeper residual MLP lowers the practice error.");
  assert.equal(page.$("library-plan-hypothesis-1").value, first.plan.hypotheses[2].hypothesis);
  await save();
  const sent = lastPost(state, "/api/v1/plans/edit").body;
  assert.deepEqual(Object.keys(sent).sort(), ["idempotency_key", "plan_document"]);
  const plan = sent.plan_document;
  // Graphite's plan in its closed shape: exactly these fields.
  assert.deepEqual(Object.keys(plan).sort(), ["challenge", "created_by", "hypotheses", "parent", "pins_considered", "schema"]);
  assert.equal(plan.schema, "carbon.graphite.miner-plan.v1");
  assert.deepEqual(plan.challenge, first.plan.challenge);
  assert.equal(plan.parent, first.digest);
  assert.equal(plan.created_by, "miner");
  assert.deepEqual(plan.pins_considered, [{card_id: "fixture-shared-0001", consideration: "Kept: the wider MLP builds on it."}]);
  assert.deepEqual(plan.hypotheses.map(h => h.rank), [1, 2, 3, 4], "ranked by place, after the move");
  for (const h of plan.hypotheses) assert.ok(Object.keys(h).every(name => ["rank", "hypothesis", "expected_effect", "stopping_rule", "cites", "recipe"].includes(name)), Object.keys(h).join());
  assert.equal(plan.hypotheses[0].hypothesis, "A wider and deeper residual MLP lowers the practice error.");
  assert.deepEqual(plan.hypotheses[0].recipe, first.plan.hypotheses[0].recipe);
  assert.deepEqual(plan.hypotheses[0].cites, first.plan.hypotheses[0].cites);
  assert.equal(plan.hypotheses[1].hypothesis, first.plan.hypotheses[2].hypothesis);
  assert.deepEqual(plan.hypotheses[2].cites, [{card_id: "fixture-shared-0001", origin: "shared"}]);
  assert.ok(!("recipe" in plan.hypotheses[2]));
  // Graphite's rule took it: the new version opens, read back as stored.
  const created = state.library.plans[state.library.plans.length - 1];
  assert.equal(created.parent, first.digest, "saved by the controller");
  assert.equal(page.window.location.hash, planHref(created.digest));
  await refresh(page);
  assert.match(view(), /Written byYour edit/);
  assert.equal(all(page, "#library-body [data-part=list] tr[data-plan]").length, 2);
  assert.match(page.text("library-note"), /Saved as a new version/);
  // The controller's own refusal, with the rule's reason and its next step:
  // a card pinned from another door since, which this edit leaves out.
  await page.press(page.$("library-plan-edit"));
  state.library.pins.push("fixture-hunt-0001");
  await save();
  assert.match(said(), /Refused: plan invalid\. Next: .*Reason: plan_invalid\./);
  clean(page);
});

scenario("Library: a plan written from scratch names its Challenge and has no parent", async () => {
  const state = graphiteWorld();
  const page = await open(state);
  page.go("#library/plans");
  await page.advance(0);
  // Cancel lets a new plan go and leaves its page.
  await page.press(page.$("library-plan-new"));
  assert.equal(one(page, "#library-body [data-part=editor]").hidden, false);
  await page.press(page.$("library-plan-cancel"));
  assert.equal(page.window.location.hash, "#library/plans");
  assert.equal(one(page, "#library-body [data-part=editor]").hidden, true);
  await page.press(page.$("library-plan-new"));
  const chosen = selectable();
  assert.equal(page.$("library-plan-challenge").value, JSON.stringify({id: chosen.challenge_id, version: chosen.version}), "the Library's Challenge, to start with");
  await page.type(page.$("library-plan-hypothesis-0"), "Mine: a smaller MLP keeps the score.");
  await page.type(page.$("library-plan-expected_effect-0"), "the same score");
  await page.type(page.$("library-plan-stopping_rule-0"), "one practice run");
  const typed = page.$("library-plan-stopping_rule-0");
  await page.type(page.$("library-plan-consider-0"), "Mine starts from it.");
  // A card pinned meanwhile (from another door) gets its own line, once the
  // line in hand is let go; the hypothesis being written is never redrawn.
  state.library.pins.push("fixture-hunt-0001");
  for (let i = 0; i < 8; i++) await refresh(page);
  assert.equal(all(page, "#library-plan-consider-1").length, 0, "not redrawn under a focused line");
  page.$("library-plan-consider-0").blur();
  await refresh(page);
  assert.ok(typed.isConnected, "the hypothesis fields were not redrawn for a pin");
  assert.equal(page.$("library-plan-hypothesis-0").value, "Mine: a smaller MLP keeps the score.");
  assert.equal(page.$("library-plan-consider-0").value, "Mine starts from it.", "the line written before is kept");
  assert.match(page.text(one(page, "#library-body [data-part=considered]")), /MLP width schedule from a hunt · pinned/);
  await page.press(page.$("library-plan-save"));
  assert.match(page.text("library-plan-result"), /say how the plan considers every pinned card: Fixture card: MLP width schedule from a hunt \(plan invalid\)/);
  await page.type(page.$("library-plan-consider-1"), "Its widening schedule is the second idea.");
  await page.press(page.$("library-plan-save"));
  const plan = lastPost(state, "/api/v1/plans/edit").body.plan_document;
  assert.deepEqual(plan, {
    schema: "carbon.graphite.miner-plan.v1",
    challenge: {id: chosen.challenge_id, version: chosen.version},
    hypotheses: [{rank: 1, hypothesis: "Mine: a smaller MLP keeps the score.", expected_effect: "the same score", stopping_rule: "one practice run", cites: []}],
    pins_considered: [{card_id: "fixture-shared-0001", consideration: "Mine starts from it."}, {card_id: "fixture-hunt-0001", consideration: "Its widening schedule is the second idea."}],
    parent: null,
    created_by: "miner",
  });
  assert.equal(state.library.plans.length, 2, "Graphite's rule took it");
  clean(page);
});

scenario("Library: a draft is kept when another plan is opened or a new one started", async () => {
  const state = graphiteWorld();
  const page = await open(state);
  const first = G().library.plans[0];
  page.go(planHref(first.digest));
  await page.advance(0);
  await refresh(page);
  await page.press(page.$("library-plan-edit"));
  await page.type(page.$("library-plan-hypothesis-0"), "Half-edited hypothesis.");
  page.$("library-plan-hypothesis-0").blur();
  await page.press(page.$("library-plan-new"));
  await page.advance(0);
  assert.equal(page.$("library-plan-hypothesis-0").value, "", "a new plan starts empty");
  await page.type(page.$("library-plan-hypothesis-0"), "A new idea.");
  page.$("library-plan-hypothesis-0").blur();
  page.go(planHref(first.digest));
  await page.advance(0);
  assert.equal(page.$("library-plan-hypothesis-0").value, "Half-edited hypothesis.", "the edit is kept");
  assert.match(page.text(one(page, "#library-body [data-part=list]")), /editing/);
  page.go("#library/plans/new");
  await page.advance(0);
  assert.equal(page.$("library-plan-hypothesis-0").value, "A new idea.", "the new plan is kept too");
  clean(page);
});

scenario("Graphite and the Library: a refresh with nothing new changes nothing; typing survives new data", async () => {
  const state = graphiteWorld();
  const run = graphiteRun({state: "COMPLETED"});
  const view = copy(G().view);
  view.campaign.state = "COMPLETED";
  view.tiles.elapsed_seconds = null;
  state.runs = [run];
  state.view = view;
  const page = await open(state);
  const still = async label => {
    for (let i = 0; i < 2; i++) await refresh(page);
    const before = page.doc.mutations;
    page.doc.trace = [];
    // Past the Library's own re-read, and the campaign view's.
    for (let i = 0; i < 9; i++) await refresh(page);
    assert.equal(page.doc.mutations, before, label + ": " + [...new Set(page.doc.trace)].join(" | "));
  };
  await wizardTo(page, "agent", "graphite");
  await page.press(one(page, "#wizard-graphite-mode-research"));
  await page.press(page.$("wizard-hunt"));
  await still("the wizard's Graphite choices");
  await page.press(one(page, "#wizard-graphite-mode-build"));
  await still("the wizard's Graphite choices, in Build");
  page.window.CarbonControlCenter.goWizard("review");
  await page.advance(0);
  await still("the review");
  page.go("#library");
  await page.advance(0);
  await page.type(page.$("library-query"), "mlp");
  await page.press(page.$("library-search-go"));
  page.$("library-query").blur();
  await still("the Library's cards");
  page.go(planHref(G().library.plans[0].digest));
  await page.advance(0);
  await still("a plan");
  await page.press(page.$("library-plan-edit"));
  await still("the plan editor");
  page.go("#campaigns/" + run.id + "/live");
  await page.advance(0);
  await still("the campaign's Graphite part");
  // Typing in the Library survives a re-read that brings something new.
  page.go("#library/import");
  await page.advance(0);
  const text = page.$("library-import-text");
  await page.type(text, "Half-written notes");
  page.go("#library");
  await page.advance(0);
  const query = page.$("library-query");
  await page.type(query, "graph");
  state.library.imports.push({import_id: "fixture-import-9", title: "Queued from another door", characters: 12, origin: "miner_import"});
  for (let i = 0; i < 9; i++) await refresh(page);
  assert.ok(query.isConnected && query.value === "graph", "the query being typed is untouched");
  assert.match(page.text(one(page, "#library-body [data-part=mine]")), /1 import waiting for a launch that hunts/);
  page.go("#library/import");
  await page.advance(0);
  assert.ok(text.isConnected && text.value === "Half-written notes", "an import being written is untouched");
  assert.match(page.text(one(page, "#library-body [data-part=pending]")), /Queued from another door/);
  clean(page);
});

scenario("Library: opened before connecting, it says to connect", async () => {
  const state = graphiteWorld();
  const page = await openPage(ROOT, state.server, {hash: "#library"});
  await page.advance(0);
  assert.equal(page.$("library").hidden, false);
  assert.equal(page.text("library-body"), "Connect this browser to read your library.");
  assert.equal(page.requests.length, 0, "nothing is asked before connecting");
  clean(page);
});

scenario("Library: a controller without it says so, and nothing is asked of it", async () => {
  const state = graphiteWorld({operations: copy(G().operations_without_library)});
  const page = await open(state);
  page.go("#library");
  await page.advance(0);
  assert.match(page.text("library-body"), /does not offer the Library: it predates Graphite's miner edition/);
  await wizardTo(page, "agent", "graphite");
  await page.press(one(page, "#wizard-graphite-mode-build"));
  assert.match(page.text("wizard-graphite-plan-note"), /does not list plans/);
  assert.equal(page.requests.filter(r => /^\/api\/v1\/(library|plans)\//.test(r.path)).length, 0);
  clean(page);
});

scenario("Library: a session link opened on a Library address connects, and only this tab keeps the token", async () => {
  const LINK = "link_" + "L1b2-R3d4_".repeat(4);
  const state = graphiteWorld();
  const session = new Storage(), local = new Storage();
  const page = await openPage(ROOT, state.server, {sessionStorage: session, localStorage: local, hash: "#token=" + LINK});
  page.state = state;
  await page.advance(0);
  assert.equal(page.text("connection-state"), "Connected");
  assert.equal(page.window.location.hash, "");
  page.go(planHref(G().library.plans[0].digest));
  await page.advance(0);
  await refresh(page);
  assert.match(page.text(one(page, "#library-body [data-part=plan]")), /Written by/);
  assert.match(kept(local), /#library\/plans\//);
  assert.ok(!kept(local).includes(LINK) && kept(session).includes(LINK));
  assert.ok(page.requests.every(r => r.headers.Authorization === "Bearer " + LINK));
  for (const r of page.requests) assert.ok(!JSON.stringify(r.body || {}).includes(LINK) && !r.path.includes(LINK));
  clean(page);
});

// Smoke items S23-S26 (2026-10-21).
scenario("the launch notice ends when the miner leaves the campaign it opened (S23)", async () => {
  const state = launchable(world());
  const page = await open(state);
  await wizardTo(page, "launch");
  const id = "d".repeat(32);
  state.script.push({match: r => r.path === "/api/v1/research" && r.method === "POST", answer: {body: {id}}});
  await page.press(page.$("research-launch"));
  assert.match(page.text("message"), /Research launch recorded/);
  page.go("#campaigns/" + id + "/result");
  await page.advance(0);
  assert.match(page.text("message"), /Research launch recorded/, "still on its own campaign");
  page.go("#challenges");
  await page.advance(0);
  assert.doesNotMatch(page.text("message"), /Research launch recorded/);
  assert.match(page.text("message"), /Connected\. Records persist on this machine\./);
  clean(page);
});

scenario("the wallet page does not say connect while connected, and uses plain words (S25, S26)", async () => {
  const state = world();
  const page = await open(state);
  page.go("#wallet");
  await page.advance(0);
  const panel = page.text("onboarding-panel");
  assert.doesNotMatch(panel, /Connect this browser to read/);
  assert.match(panel, /Joining cost/);
  assert.doesNotMatch(panel, /Recycle|recycle|BURNED_REGISTRATION|COLDKEY|ss58/);
  assert.match(panel, /Joining is paid from your money key/);
  clean(page);
});

scenario("a campaign card in a list gives the reason, not the code or the long next action (S24)", async () => {
  const state = world();
  const run = manualRun();
  Object.assign(run, {state: "INTERRUPTED", last_refusal: {kind: "interrupted", code: "research_share_too_small", next_action: "Cap max_output_tokens or max_input_tokens in model_settings.", at: 1800000100}});
  state.runs = [run];
  const page = await open(state);
  page.go("#overview");
  await page.advance(0);
  const card = page.text(one(page, "#overview-active .campaign-card"));
  assert.doesNotMatch(card, /max_output_tokens|max_input_tokens|Code:/);
  assert.match(card, /Interrupted: research share too small/);
  assert.match(card, /Open the campaign to see what to do\./);
  clean(page);
});

scenario("Setup: a miner with no wallet is pointed at the identity helper, in plain words, holding nothing secret", async () => {
  const state = world();
  state.setup = {...copy(fx.setups.none), registered_hotkey: null};
  const page = await open(state);
  page.go("#setup/register");
  await page.advance(0);
  const card = one(page, "#setup-identity-help");
  const text = card.textContent;
  assert.match(text, /1\. Make your keys/);
  assert.match(text, /No wallet yet\?/);
  assert.equal(one(page, "#setup-identity-copy").closest(".copy-row").querySelector("code").textContent, "carbon-miner-identity");
  assert.match(text, /Both are public/);
  // Funding comes before joining, in plain words, with no balance or price claimed until the miner checks.
  const fund = one(page, "#setup-fund").textContent;
  assert.match(fund, /2\. Get some test TAO/);
  assert.match(fund, /How do I get test TAO\?/);
  assert.match(fund, /Paste your money-key address/);
  assert.doesNotMatch(fund, /\d{2,}|\$/);
  const folds = [...card.querySelectorAll("details > summary")].map(node => node.textContent);
  assert.deepEqual(folds, ["What are the two keys?", "Is my key safe?", "Lost my phrase?", "What does joining cost?"]);
  // The cost answer names who pays, that Carbon neither charges nor receives it, and where the amount is read: no figure.
  const cost = [...card.querySelectorAll("details")].find(node => /joining cost/.test(node.textContent)).textContent;
  assert.match(cost, /paid from your own money key/);
  assert.match(cost, /Carbon neither charges nor receives it/);
  assert.match(cost, /Joining cost in Wallet & Identity/);
  assert.doesNotMatch(cost, /\d/);
  assert.equal(card.querySelector("a").getAttribute("href"), "#wallet");
  // The page holds no field for a key, phrase or password, and asks the helper for nothing.
  assert.equal(card.querySelectorAll("input, textarea").length, 0);
  assert.ok(page.requests.every(request => !/identity/.test(request.path)), "no request to any helper");
  clean(page);
  // Once a hotkey is registered the card is gone: the miner has a wallet.
  const done = world();
  done.setup = copy(fx.setups.none);
  const other = await open(done);
  other.go("#setup/register");
  await other.advance(0);
  assert.equal(all(other, "#setup-identity-help").length, 0);
  clean(other);
});

scenario("setup starts with keys, funding and joining, then the signer (Dana 1)", async () => {
  const state = world();
  state.setup = {...copy(fx.setups.none), registered_hotkey: null};
  // Nothing done yet: the controller's own status says so.
  for (const row of state.setup.status.steps) if (row.id === "register" || row.id === "signer") row.state = "open";
  const page = await open(state);
  page.go("#setup");
  await page.advance(0);
  const order = [...all(page, "#setup-progress button")].map(button => button.dataset.setupStep);
  assert.deepEqual(order.slice(0, 2), ["register", "signer"]);
  assert.equal(page.text("setup-heading"), "Get your keys and join", "heading: " + page.text("setup-heading"));
  assert.match(page.text("setup-eyebrow"), /Step 1 of 6/);
  // Until the miner has joined, the next step cannot be taken, and says why in plain words.
  assert.equal(page.$("setup-next").disabled, true, "next disabled");
  assert.match(page.text("setup-next-reason"), /Confirm you have joined first/);
  // The three parts are in order: make keys, fund, join.
  const body = page.text(one(page, "[data-step-panel=register]"));
  assert.ok(body.indexOf("1. Make your keys") < body.indexOf("2. Get some test TAO") && body.indexOf("2. Get some test TAO") < body.indexOf("3. Join"));
  // The technical terms appear once, in brackets beside the plain ones, never as the label.
  assert.doesNotMatch(body, /ss58|hotkey address|recycle/i);
  assert.equal(one(page, "label[for=setup-register-address]").textContent, "Your mining-key address");
  clean(page);
});

scenario("miners are offered only the latest version of each Challenge, and no reserved, retired, deferred or historical one (owner U-f)", async () => {
  const state = world();
  const page = await open(state);
  const historical = new Set(state.caps.challenges.filter(entry => entry.portfolio === "historical_development").map(entry => entry.challenge_id));
  assert.ok(historical.size, "the fixture retains historical Challenge records");
  // Offered = the latest version of each Challenge that has a door (this fixture is a testnet profile).
  const offered = state.caps.challenges.filter(entry => !["RESERVED", "RETIRED", "DEFERRED"].includes(entry.status) && entry.portfolio !== "historical_development" && entry.has_door !== false);
  const latest = id => offered.filter(entry => entry.challenge_id === id).map(entry => entry.version).sort((a, b) => parseFloat(b) - parseFloat(a))[0];
  assert.ok(state.caps.challenges.filter(entry => entry.challenge_id === "electric-motor-magnetics").length > 1, "the fixture has several Motor versions");
  assert.ok(state.caps.challenges.filter(entry => entry.challenge_id === "chip-cold-plate").length > 1, "the fixture has several Cooling versions");
  page.go("#launch");
  await page.advance(0);
  const inputs = [...all(page, "#wizard-challenges input")];
  const pairs = inputs.map(input => input.value);
  assert.equal(new Set(inputs.map(input => input.dataset.challenge)).size, inputs.length, "one entry per Challenge: " + pairs);
  for (const input of inputs) assert.equal(input.dataset.version, latest(input.dataset.challenge) || "", "the latest version of " + input.value);
  assert.ok(!pairs.some(pair => /photonic|power-magnetics|airfoil|burgers-dynamics/.test(pair)), "no reserved, deferred or retired entry: " + pairs);
  assert.ok(inputs.every(input => !historical.has(input.dataset.challenge)), "historical Challenges are absent from the wizard");
  page.go("#challenges");
  await page.advance(0);
  const text = page.text("challenge-catalog");
  assert.ok(all(page, "#challenge-catalog [data-challenge]").every(card => !historical.has(card.dataset.challenge)), "historical Challenges are absent from the catalog DOM");
  assert.doesNotMatch(text, /Reserved|Deferred|Retired/);
  assert.doesNotMatch(text, /chip-cold-plate · version 1\.(0|2)/);
  assert.ok(!text.includes("electric-motor-magnetics"), "Motor has no testnet door and is not listed");
  assert.ok(text.includes("chip-cold-plate · version " + latest("chip-cold-plate")), "Cooling is listed at its latest version that has a door");
  clean(page);
});

scenario("a partly installed backbone catalog is said as it is, and an empty one names its versions", async () => {
  const state = world();
  const picks = listedChallenges(state.caps).filter(entry => entry.selectable);
  assert.ok(picks.length >= 2, "the fixture offers at least two launchable entries");
  picks[0].catalog_install = {entries: 5, installed: 0};
  picks[1].catalog_install = {entries: 10, installed: 7};
  const page = await openPage(ROOT, state.server);
  page.$("token").value = "fixture-token";
  await page.press(one(page, "#connect-form button[type=submit]"));
  await page.advance(0);
  const text = page.text("overview-prerequisites");
  const plain = title => title.replace(/\s*\(.*$/, "").trim() || title;
  assert.ok(text.includes("No backbone is installed on this machine for " + plain(picks[0].title) + " " + picks[0].version));
  assert.ok(!text.includes("The backbone catalog isn't installed on this machine"),
    "the old sentence read as if nothing was installed anywhere");
  assert.ok(text.includes("Backbone catalog partly installed: " + plain(picks[1].title) + " " + picks[1].version + " 7 of 10"));
  clean(page);
});

scenario("the installed-catalog check shows its progress, is read again until it is done, and shows a stale or failed one as it is", async () => {
  const state = world();
  const picks = listedChallenges(state.caps).filter(entry => entry.selectable);
  picks[0].catalog_install = {entries: 5, installed: null, status: "verifying", checked: 10, total: 241};
  picks[1].catalog_install = {entries: 10, installed: null, status: "verifying", checked: 10, total: 241};
  const page = await openPage(ROOT, state.server);
  page.$("token").value = "fixture-token";
  await page.press(one(page, "#connect-form button[type=submit]"));
  await page.advance(0);
  const reads = () => page.requests.filter(r => r.path === "/api/v1/control-center/capabilities").length;
  let text = page.text("overview-prerequisites");
  assert.ok(text.includes("Checking which backbones are installed on this machine: 10 of 241 checked"));
  assert.ok(!text.includes("No backbone is installed"), "a check in progress is never shown as nothing installed");
  assert.ok(!text.includes("partly installed"), "and never as a count");
  const before = reads();
  for (const entry of state.caps.challenges) {
    if (entry.catalog_install && entry.catalog_install.status === "verifying") entry.catalog_install = {...entry.catalog_install, installed: entry.catalog_install.entries, status: "ready"};
  }
  picks[0].catalog_install = {entries: 5, installed: 5, status: "ready", checked: 241, total: 241};
  picks[1].catalog_install = {entries: 10, installed: 10, status: "ready", checked: 241, total: 241, stale: true, checked_at: Date.now() / 1000 - 600};
  await page.advance(3100);
  assert.ok(reads() > before, "the page read the capabilities again while the check ran");
  text = page.text("overview-prerequisites");
  assert.ok(!text.includes("Checking which backbones are installed on this machine: 10 of 241"));
  assert.ok(text.includes("last checked") && text.includes("being checked again"), "a stale result says how old it is");
  picks[1].catalog_install.stale = false;
  await page.advance(3100); // the read already scheduled while the result was stale sees it current
  const after = reads();
  await page.advance(12000);
  assert.equal(reads(), after, "the page stops reading the capabilities when no check is running");
  clean(page);
});

scenario("the setup's catalog document: checking and could-not-check are said so, and an unfinished install can be started again", async () => {
  const build = (extra) => ({schema: "carbon.launchpad.catalog-build.v1", state: "COMPLETE", note: null, skipped: [], installed: 241, total: 241, challenges: [], ...extra});
  const state = world({setup: {...copy(fx.setups.none), catalog_build: build({state: "VERIFYING", installed: null, total: null, readiness: {status: "verifying", checked: 12, total: 241}})}});
  const picks = listedChallenges(state.caps).filter(entry => entry.selectable);
  picks[0].catalog_install = {entries: 5, installed: 0};
  const page = await openPage(ROOT, state.server);
  page.$("token").value = "fixture-token";
  await page.press(one(page, "#connect-form button[type=submit]"));
  await page.advance(0);
  let text = page.text("overview-prerequisites");
  assert.ok(text.includes("Checking which backbones are installed on this machine: 12 of 241 checked"));
  assert.ok(!text.includes("No backbone is installed"), "a check in progress is never shown as nothing installed");
  state.setup.catalog_build = build({state: "UNKNOWN", installed: null, total: null, readiness: {status: "unknown", code: "docker_unavailable"}});
  await page.advance(10000);
  text = page.text("overview-prerequisites");
  assert.ok(text.includes("Couldn't check which backbones are installed on this machine (docker unavailable); trying again."));
  assert.ok(!text.includes("No backbone is installed"), "an unreadable daemon is never shown as nothing installed");
  state.setup.catalog_build = build({state: "INCOMPLETE", installed: 200, total: 241, note: "Installed every entry it could; not installed: x: it was skipped."});
  await page.advance(10000);
  text = page.text("overview-prerequisites");
  assert.ok(text.includes("Installed every entry it could"));
  state.script.push({match: r => r.path === "/api/v1/page/catalog_install", answer: () => ({body: build({state: "RUNNING", installed: 200, total: 241})})});
  await page.press(one(page, "#overview-prerequisites button[data-catalog-install]"));
  await page.advance(0);
  const post = state.posted.find(item => item.path === "/api/v1/page/catalog_install");
  assert.deepEqual(post && post.body, {start: true}, "the retry sends the closed start request");
  assert.ok(page.text("overview-prerequisites").includes("Installing the backbone catalog in the background: 200 of 241 installed."));
  clean(page);
});

scenario("a refused practice says why in words: the specific code, not the generic one (clean-machine L1)", async () => {
  const state = launchable(world());
  const run = manualRun();
  run.journey.frozen_awaiting_submission = false;
  state.runs = [run];
  state.view = copy(fx.view);
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/experiments");
  await page.advance(0);
  state.script.push({match: r => r.path === "/api/v1/operations/practice", answer: () => ({body: {...run, state: "PRACTICING"}})});
  run.state = "PRACTICING";
  await page.press(one(page, "#journey-practice-" + run.id));
  Object.assign(run, {state: "READY", refusals: [{operation: "start_research_task", reason: "contract_incompatibility", correction_code: "catalog_entry_not_installed"}]});
  await refresh(page);
  await refresh(page);
  const said = page.text("message") + " " + page.text("campaign-detail");
  assert.match(said, /This backbone is not installed on this machine yet/);
  assert.doesNotMatch(said, /Not done: contract incompatibility/);
  clean(page);
});

scenario("the backbone picker marks what is not installed yet and starts on an installed current entry (clean-machine L2)", async () => {
  const state = launchable(world());
  const run = manualRun();
  run.journey.frozen_awaiting_submission = false;
  state.runs = [run];
  state.view = copy(fx.view);
  const entry = state.caps.challenges.find(item => item.challenge_id === run.challenge.id && item.version === run.challenge.version);
  const recipeOf = id => ({schema: "carbon.construction-recipe.v1", source: {kind: "catalog", catalog_id: id}, procedure: {entrypoint: null, configuration: {}, train_use: {}, initial_state: null}});
  const settings = {configuration: ["learning_rate"], train_use: ["steps"]};
  entry.catalog_recipes = [
    {catalog_id: "old.Legacy", backbone: "Legacy", legacy: "an older entry", recipe: recipeOf("old.Legacy"), settings, installed: true},
    {catalog_id: "v2.Missing", backbone: "Missing", recipe: recipeOf("v2.Missing"), settings, installed: false},
    {catalog_id: "v2.Ready", backbone: "Ready", recipe: recipeOf("v2.Ready"), settings, installed: true},
    {catalog_id: "v2.Unknown", backbone: "Unknown", recipe: recipeOf("v2.Unknown"), settings, installed: null},
  ];
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/experiments");
  await page.advance(0);
  const pick = one(page, "#journey-backbone-" + run.id);
  assert.deepEqual([...pick.options].map(option => option.textContent), ["Legacy (legacy)", "Missing (not installed yet)", "Ready", "Unknown"], "only a measured absence is marked; nothing is hidden");
  assert.equal(pick.value, "v2.Ready", "it starts on an installed current entry, never on the legacy one");
  const note = () => one(page, "#journey-backbone-missing-" + run.id);
  assert.equal(note().hidden, true);
  await page.change(pick, "v2.Missing");
  assert.equal(note().hidden, false);
  assert.match(page.text(note()), /not installed on this machine yet/);
  await page.change(pick, "v2.Unknown");
  assert.equal(note().hidden, true, "an unknown state gets no guess");
  clean(page);
});

scenario("a default backbone that was not installed moves to an installed one when the install reports it; a person's own pick stays (L14)", async () => {
  const build = installed => ({schema: "carbon.launchpad.catalog-build.v1", state: "RUNNING", note: null, skipped: [], installed, total: 241, challenges: []});
  const state = launchable(world({setup: {...copy(fx.setups.none), catalog_build: build(0)}}));
  const run = manualRun();
  run.journey.frozen_awaiting_submission = false;
  state.runs = [run];
  state.view = copy(fx.view);
  const entry = state.caps.challenges.find(item => item.challenge_id === run.challenge.id && item.version === run.challenge.version);
  const recipeOf = id => ({schema: "carbon.construction-recipe.v1", source: {kind: "catalog", catalog_id: id}, procedure: {entrypoint: null, configuration: {}, train_use: {}, initial_state: null}});
  const settings = {configuration: ["learning_rate"], train_use: ["steps"]};
  const make = (id, installed) => ({catalog_id: id, backbone: id, recipe: recipeOf(id), settings, installed});
  entry.catalog_recipes = [make("v2.A", false), make("v2.B", false)];
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/experiments");
  await page.advance(0);
  const pick = () => one(page, "#journey-backbone-" + run.id);
  assert.equal(pick().value, "v2.A", "nothing is installed yet: the first current entry");
  entry.catalog_recipes = [make("v2.A", false), make("v2.B", true)];
  state.setup.catalog_build = build(5);
  await page.advance(30000);
  await page.advance(15000);
  assert.equal(pick().value, "v2.B", "the default moved to the installed entry");
  await page.change(pick(), "v2.A");
  entry.catalog_recipes = [make("v2.A", false), make("v2.B", true)];
  state.setup.catalog_build = build(9);
  await page.advance(30000);
  assert.equal(pick().value, "v2.A", "an entry the person picked is kept");
  clean(page);
});

scenario("an unset learning-curve basis never shows the placeholder word (GTM F4)", async () => {
  const state = launchable(world());
  const run = manualRun();
  state.runs = [run];
  state.view = copy(fx.view);
  state.view.learning_curve = {...(state.view.learning_curve || {}), basis: "HUMAN_INPUT"};
  const page = await open(state);
  page.go("#campaigns/" + run.id + "/live");
  await page.advance(0);
  const text = page.text("campaign-detail");
  assert.ok(/Learning curve/.test(text), "the live tab drew");
  assert.ok(!/HUMAN_INPUT/.test(text), text.slice(0, 200));
  clean(page);
});

scenario("an old installed-check is read again until it is current: a finished install never stays 'last checked N minutes ago' (L3b)", async () => {
  const state = world({setup: {...copy(fx.setups.none), catalog_build: {schema: "carbon.launchpad.catalog-build.v1", state: "COMPLETE", note: null, skipped: [], installed: 241, total: 241, challenges: []}}});
  const picks = listedChallenges(state.caps).filter(entry => entry.selectable);
  picks[0].catalog_install = {entries: 5, installed: 2, status: "ready", checked: 241, total: 241, stale: true, checked_at: Date.now() / 1000 - 85 * 60};
  const page = await open(state);
  assert.ok(/last checked/.test(page.text("overview-prerequisites")), "the old check is said");
  picks[0].catalog_install = {entries: 5, installed: 5, status: "ready", checked: 241, total: 241};
  await page.advance(10000);
  const text = page.text("overview-prerequisites");
  assert.ok(!text.includes("minute(s) ago"), text);
  assert.ok(!text.includes("partly installed"), text);
  clean(page);
});

scenario("while the catalog installs the page says so once, in plain titles, and reads again when it ends (clean-machine L3)", async () => {
  const build = (extra) => ({schema: "carbon.launchpad.catalog-build.v1", state: "COMPLETE", note: null, skipped: [], installed: 241, total: 241, challenges: [], ...extra});
  const state = world({setup: {...copy(fx.setups.none), catalog_build: build({state: "RUNNING", installed: 11})}});
  const picks = listedChallenges(state.caps).filter(entry => entry.selectable);
  picks[0].title = picks[0].title.replace(/\s*\(.*$/, "") + " (DEVELOPMENT periodic cell, a long registry title)";
  picks[0].catalog_install = {entries: 5, installed: 0};
  const page = await open(state);
  const reads = () => page.requests.filter(r => r.path === "/api/v1/control-center/capabilities").length;
  let text = page.text("overview-prerequisites");
  assert.ok(text.includes("Installing the backbone catalog in the background: 11 of 241 installed."));
  assert.ok(!text.includes("No backbone is installed"), "the installing line is not contradicted");
  assert.ok(!text.includes("a long registry title"), "titles in the banner are the plain names");
  const before = reads();
  state.setup.catalog_build = build({state: "COMPLETE"});
  picks[0].catalog_install = {entries: 5, installed: 5, status: "ready", checked: 241, total: 241};
  await page.advance(30000);
  assert.ok(reads() > before, "the capabilities were read again when the install ended");
  clean(page);
});

scenario("a missing model key is a note, not a fix, while Manual or your own agent is available (clean-machine L4)", async () => {
  const state = launchable(world());
  state.caps.model.providers.forEach(provider => { provider.availability = "unavailable"; });
  const page = await open(state);
  await page.advance(0);
  const text = page.text("overview-prerequisites");
  assert.ok(text.includes("only Carbon's own agent (Graphite) needs one"));
  assert.ok(!/Needed[^]*Model key/.test(text), "no Needed line for the model key");
  clean(page);
});

scenario("Save my settings is offered on the Compute step once steps 3 to 5 are checked, and starts the same save (clean-machine B)", async () => {
  const setup = copy(fx.setups.none);
  setup.steps.compute = {...setup.steps.compute, checked: true, choice: setup.steps.compute?.choice || "local-isolated-worker"};
  setup.steps.review = {...setup.steps.review, ready: true, profile_written: false};
  const state = launchable(world({setup}));
  const page = await open(state);
  page.go("#setup/compute");
  await page.advance(0);
  const button = page.$("setup-save-early");
  assert.ok(button, "the early save is offered");
  assert.match(page.text(button.parentNode), /starts installing the model catalog in the background/);
  state.script.push({match: r => r.path === "/api/v1/setup/review", answer: () => ({body: {...copy(setup), steps: {...setup.steps, review: {...setup.steps.review, profile_written: true}}, attached: true}})});
  await page.press(button);
  assert.deepEqual(lastPost(state, "/api/v1/setup/review").body, {confirm: true}, "the same request the Review step sends by default");
  clean(page);
});

scenario("Save my settings is not offered early before steps 3 to 5 are checked, or once the profile is written", async () => {
  for (const [ready, written] of [[false, false], [true, true]]) {
    const setup = copy(fx.setups.none);
    setup.steps.compute = {...setup.steps.compute, checked: true, choice: setup.steps.compute?.choice || "local-isolated-worker"};
    setup.steps.review = {...setup.steps.review, ready, profile_written: written};
    const page = await open(launchable(world({setup})));
    page.go("#setup/compute");
    await page.advance(0);
    assert.equal(page.$("setup-save-early"), null);
    clean(page);
  }
});

scenario("the Challenge description reads as words: no 'undefined', no empty brackets, positional inputs said once (clean-machine L5)", async () => {
  const state = launchable(world());
  const chosen = listedChallenge(state.caps);
  const entry = state.caps.challenges.find(item => item.challenge_id === chosen.challenge_id && item.version === chosen.version);
  entry.description = {task: "Predict y.", interface: {inputs: {"0": {}, "1": {}, "2": {}}, outputs: {torque_nm: {shape: []}, field: {shape: [4], unit: "T"}}}, public_material: {train: {cases: 150}, practice: {cases: 30}}};
  const page = await open(state);
  page.go("#launch");
  await page.advance(0);
  await page.press(byValue(page, "#wizard-challenges input", chosen.challenge_id + "@" + chosen.version));
  const text = page.text("wizard-challenge-description");
  assert.ok(!/undefined/.test(text) && !/\[\]/.test(text), text);
  assert.ok(text.includes("3 numbers, in order (positions 0 to 2)"), text);
  assert.ok(text.includes("TRAIN: 150 cases"), text);
  assert.ok(text.includes("torque_nm") && text.includes("field [4] T"), text);
  clean(page);
});

scenario("a catalog check that could not finish is said so and is never shown as installed", async () => {
  const state = world();
  const picks = listedChallenges(state.caps).filter(entry => entry.selectable);
  picks[0].catalog_install = {entries: 5, installed: null, status: "failed", checked: 12, total: 241, code: "docker_unavailable"};
  const page = await openPage(ROOT, state.server);
  page.$("token").value = "fixture-token";
  await page.press(one(page, "#connect-form button[type=submit]"));
  await page.advance(0);
  const text = page.text("overview-prerequisites");
  assert.ok(text.includes("Could not check which backbones are installed on this machine"));
  assert.ok(text.includes("docker unavailable"));
  assert.ok(!text.includes("No backbone is installed"));
  const launchable = text.slice(text.indexOf("You can launch:"));
  assert.ok(text.includes("You can launch:") && !/Battery/.test(launchable.split(".")[0]),
    "the sentence names what the wizard offers, never Battery (out of the launch set)");
  clean(page);
});

scenario("plainWords keeps E10's secret warning and names an address as a mining key address, with no epoch word for a round", async () => {
  const source = fs.readFileSync(path.join(__dirname, "..", "..", "scripts", "dev", "miner_launchpad", "app.js"), "utf8");
  const text = source.match(/function plainWords[(]text[)] [{][^]*?\n  [}]/)[0];
  const plainWords = new Function(text + "; return plainWords;")();
  const e10 = "(public, starts with 5…; never a key, password or seed phrase";
  assert.equal(plainWords(e10), e10, "the sentence survives plainWords untouched");
  assert.equal(plainWords("its public ss58 address"), "its public mining key address");
  assert.equal(plainWords("the hotkey address"), "the mining key address");
  assert.doesNotMatch(plainWords("hotkey ss58 coldkey subnet netuid"), /wallet|hotkey|ss58|coldkey|subnet|netuid/);
  assert.doesNotMatch(source, /Model calls per epoch|Practice trials per epoch|end an epoch sooner/);
});

(async () => {
  const passed = [], failed = [];
  for (const [name, run] of scenarios) {
    if (ONLY && !name.includes(ONLY)) continue;
    try { await run(); passed.push(name); }
    catch (error) { failed.push(name + ": " + String(error && error.message || error).split("\n")[0]); if (!process.argv[3]) { error.message = name + ": " + error.message; throw error; } }
  }
  process.stdout.write(JSON.stringify({passed, failed, plans_sent: PLANS_SENT}));
})().catch(error => { process.stderr.write(String(error && error.stack || error) + "\n"); process.exit(1); });
