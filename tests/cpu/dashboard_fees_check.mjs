// Node verification harness for carbon/dashboard/worker/fees.mjs and web/dashboard.js Buyback & Burn panels.
import assert from "node:assert/strict";
import fs from "node:fs";
import {createRequire} from "node:module";

const require = createRequire(import.meta.url);
const fees = await import(new URL("../../carbon/dashboard/worker/fees.mjs", import.meta.url));
const D = require("../../carbon/dashboard/web/dashboard.js");

const input = JSON.parse(fs.readFileSync(0, "utf8"));
const checked = {};

for (const c of input.cases || []) {
  try {
    checked[c.name] = {ok: true, value: fees.checkFees(c.text, c.challenge)};
  } catch (error) {
    if (!(error instanceof fees.FeesRefused)) throw error;
    checked[c.name] = {ok: false, code: error.code};
  }
}

const tickers = {};
for (const t of input.tickers || []) {
  tickers[t.name] = fees.parseTaoUsdTicker(t.text);
}

const urls = {};
for (const u of input.urls || []) {
  urls[u] = fees.feesUrl(u);
}

let ui = null;
if (input.ui) {
  const {index, boards, feesDoc, motorBoard, motorFeeDoc, now} = input.ui;
  D.setNames({names: {
    "ai-chip-cooling": {name: "AI Chip Cooling", order: 1},
    "electric-motor-magnetics": {name: "Motor", order: 2},
    "f08-ribbed-bracket": {name: "Ribbed Bracket", order: 3},
  }});

  class FakeNode {
    constructor(tag, ns) { this.tag = tag; this.ns = ns || null; this.attrs = {}; this.childNodes = []; this.data = null; }
    setAttribute(k, v) {
      assert.ok(!/^on/i.test(k), "no inline handler: " + k);
      assert.notEqual(k.toLowerCase(), "style", "no inline style");
      this.attrs[k] = String(v);
    }
    appendChild(child) { this.childNodes.push(child); return child; }
  }
  const fakeDoc = {
    createElement: tag => new FakeNode(tag),
    createElementNS: (ns, tag) => new FakeNode(tag, ns),
    createTextNode: text => { const n = new FakeNode("#text"); n.data = String(text); return n; },
  };
  function verifyTree(tree) {
    const text = D.textOf(tree);
    assert.ok(!/qualif/i.test(text));
    D.walk(tree, n => {
      if (n.tag === "#text") assert.ok(!/[<>]/.test(n.text), "plain text: " + n.text);
      for (const [k, v] of Object.entries(n.attrs)) {
        assert.ok(!/^on/i.test(k) && k !== "style");
        if (k === "href") assert.ok(v.startsWith("#/") || v.startsWith("https://github.com/carbonphysicsai/Carbon/"));
      }
      if (n.tag === "table") {
        const tb = n.children.find(c => c.tag === "tbody");
        assert.ok(tb && tb.children.length > 0, "non-empty table");
      }
    });
    D.mount(tree, fakeDoc);
    return text;
  }

  // 1. Default scope = All-Time
  D.setBurnScope("all_time");
  const homeAll = verifyTree(D.homePage(index, boards, {now, fees: feesDoc, net: "mainnet"}));
  const homeTestnet = verifyTree(D.homePage(index, boards, {now, fees: feesDoc, net: "testnet"}));
  const boardAll = verifyTree(D.boardPage(motorBoard, {now, fees: motorFeeDoc, classes: ["gpu"]}));
  const noUsdDoc = {...feesDoc, tao_usd: null};
  const homeNoUsd = verifyTree(D.homePage(index, boards, {now, fees: noUsdDoc, net: "mainnet"}));

  // 2. Toggled scope = Since Open / Exam
  D.setBurnScope("exam");
  const homeExam = verifyTree(D.homePage(index, boards, {now, fees: feesDoc, net: "mainnet"}));
  const boardExam = verifyTree(D.boardPage(motorBoard, {now, fees: motorFeeDoc, classes: ["gpu"]}));
  D.setBurnScope("all_time");

  ui = {homeAll, homeTestnet, boardAll, homeNoUsd, homeExam, boardExam};
}

process.stdout.write(JSON.stringify({checked, tickers, urls, ui}));
