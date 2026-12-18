// Execute real middleware and lifecycle hooks. No sockets or servers are opened.
import assert from "node:assert/strict";
import {IncomingMessage, ServerResponse} from "node:http";
import {readFileSync} from "node:fs";
import {setImmediate, setTimeout as delay} from "node:timers/promises";
import express from "express";
import montreal from "express-idempotency";
import {idempotencyMiddleware, MemoryStore} from "express-idempotency-middleware";
import core from "@node-idempotency/core";
import storage from "@node-idempotency/storage-adapter-memory";

const app = express();
const path = "/checkout";
const headers = key => ({"idempotency-key": key, "content-type":"application/json"});
const input = JSON.parse(readFileSync(0, "utf8"));
const versions = JSON.parse(readFileSync(new URL("./package.json", import.meta.url))).dependencies;
for (const [name, version] of Object.entries(versions)) {
  const path = new URL("./node_modules/" + name + "/package.json", import.meta.url);
  assert.equal(JSON.parse(readFileSync(path)).version, version);
}

function nodeCore(shortLived) {
  const engine = new core.Idempotency(new storage.MemoryStorageAdapter(),
    shortLived ? {cacheTTLMS:1000} : {});
  return async function send({key, body}, handle) {
    const req = {path, method:"POST", headers:headers(key), body};
    let cached;
    try {
      cached = await engine.onRequest(req);
    } catch (error) {
      if (error.code === core.IdempotencyErrorCodes.REQUEST_IN_PROGRESS) return ["busy", error.code];
      if (error.code === core.IdempotencyErrorCodes.IDEMPOTENCY_FINGERPRINT_MISSMATCH)
        return ["conflict", error.code];
      throw error;
    }
    if (cached) return ["cache", ...cached.body];
    const reply = handle();
    if (reply === null) return ["held"];
    await engine.onResponse(req, {body:reply});
    return ["run", ...reply];
  };
}

function middleware(kind, shortLived) {
  const city = kind === "montreal";
  const service = city ? new montreal.IdempotencyService() : null;
  const invoke = city ? service.provideMiddlewareFunction : idempotencyMiddleware({
    store: new MemoryStore(), namespace: "campus", scope: "single-order",
    ...(shortLived ? {ttlMs:1000} : {}),
  });
  return async function send({key, body}, handle) {
    // Parsed request and Express response prototypes. Only the final byte sink
    // is replaced, so the libraries' own send hooks and buffering still run.
    const req = new IncomingMessage(null);
    Object.setPrototypeOf(req, app.request);
    Object.assign(req, {method:"POST", url:path, originalUrl:path, body, headers:headers(key)});
    const res = new ServerResponse(req);
    Object.setPrototypeOf(res, app.response);
    res.req = req;
    req.res = res;
    let release;
    const done = new Promise(resolve => { release = resolve; });
    res.end = function (chunk) {
      release(JSON.parse(chunk.toString()));
      this.emit("finish");
      return this;
    };
    let failure, held = false, ran = false;
    await invoke(req, res, error => {
      if (error) { failure = error; return; }
      if (city && service.isHit(req)) return;
      ran = true;
      const receipt = handle();
      if (receipt === null) { held = true; return; }
      res.status(receipt[0]).send({version:receipt[1]});
    });
    if (failure instanceof montreal.IdempotencyIntentMismatchError)
      return ["conflict", failure.statusCode];
    if (failure instanceof montreal.IdempotencyConflictError) return ["busy", failure.statusCode];
    if (failure) throw failure;
    if (held) return ["held"];
    const reply = await done;
    await setImmediate(); // Flush the in-memory adapter's async send hook.
    if (reply.error?.code === "idempotency_conflict") return ["conflict", res.statusCode];
    if (reply.error?.code === "idempotency_inflight") return ["busy", res.statusCode];
    assert.ok(Number.isInteger(reply.version), JSON.stringify(reply));
    return [ran ? "run" : "cache", res.statusCode, reply.version];
  };
}

async function trace(kind, scenario) {
  const make = () => kind === "node_core" ? nodeCore(scenario.ttl) : middleware(kind, scenario.ttl);
  let send = make();
  const rows = [];
  for (const req of scenario.steps) {
    if (req.reset) send = make();
    if (req.age) await delay(2100);
    let calls = 0;
    const result = await send(req, () => { calls++; return req.receipt; });
    assert.equal(calls, Number(["run","held"].includes(result[0])));
    rows.push(result);
  }
  return rows;
}

async function study(kind) {
  const matrix = [];
  for (const steps of input.grid) {
    const rows = await trace(kind, {steps});
    rows.slice(0,-1).forEach((row,i) => assert.deepEqual(row, ["run",200,i + 1]));
    matrix.push(rows.at(-1));
  }
  const cases = {};
  for (const [name, scenario] of Object.entries(input.cases)) {
    if (scenario.ttl && kind === "montreal") continue;
    cases[name] = await trace(kind, scenario);
  }
  return [kind, {matrix, cases}];
}
const reports = await Promise.all(["node_core","montreal","express_v3"].map(study));
process.stdout.write(JSON.stringify(Object.fromEntries(reports)));
