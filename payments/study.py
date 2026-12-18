"""Run released payment clients against an in-process IPv4 loopback receiver."""

import argparse
import hashlib
import json
import os
import re
import socket
import sys
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler
from importlib.metadata import version
from socketserver import TCPServer
from threading import Thread
from urllib.parse import parse_qs

from .audit import audit
from .design import PATHS, ROOT, design, schedule, summarize

ADDRESS = "127.0.0.1"
DUMMY = "local-fixture-only"


def restrict_network(endpoint):
    # A dedicated CLI process keeps the audit hook active through interpreter exit.
    def local_only(event, args):
        if event == "socket.connect" and args[1] != endpoint:
            raise PermissionError("Only the fixture may receive client connections")
        if event == "socket.getaddrinfo" and args[0] != ADDRESS:
            raise PermissionError("The fixture uses no external hostnames")
    sys.addaudithook(local_only)
    for k in list(os.environ):
        if k.upper().endswith("_PROXY") or k.upper().startswith(("SQUARE_", "STRIPE_")):
            del os.environ[k]


class Receiver:
    def __init__(self, experiment):
        self.experiment = experiment
        self.keys = {}
        self.effects = 0
        self.posts = []
        self.calls = []
        self.error = None

    def receive(self, path, headers, raw):
        _, sdk, _, case, caller, policy = self.experiment
        if path != PATHS[sdk] or headers.get("Authorization") != "Bearer " + DUMMY:
            raise ValueError("Unexpected path or authorization")
        if sdk == "stripe":
            key = headers.get("Idempotency-Key")
            payload = parse_qs(raw.decode(), strict_parsing=True)
            expected = {"amount": ["1250"], "currency": ["usd"]}
        else:
            payload = json.loads(raw)
            key = payload.pop("idempotency_key")
            expected = {"source_id": DUMMY, "amount_money": {"amount": 1250, "currency": "USD"}}
        if payload != expected:
            raise ValueError("Changed request payload")
        if caller != "generated" and key != self.supplied_key():
            raise ValueError("Caller key differed on the wire")
        if not key or (caller == "generated" and not re.fullmatch(r"[a-f0-9-]{36}", key)):
            raise ValueError("Missing or malformed key")
        label = self.keys.setdefault(key, "K" + str(len(self.keys) + 1))
        step = schedule(case, len(self.posts) + 1)
        status = "disconnect" if step.startswith("drop") else 200 if step == "ok" else int(step[:3])
        # The injection point is independent of the cached result. A fault
        # after handling can hide either an original receipt or a replay.
        effect = None
        if step == "ok" or step.endswith("_after"):
            if policy == "remember":
                effect = next((p["effect"] for p in self.posts
                               if p["effect"] is not None and p["key"] == label), None)
            if effect is None:
                self.effects += 1
                effect = self.effects
        self.posts.append({"call": len(self.calls) + 1, "key": label,
                           "body_sha256": hashlib.sha256(raw).hexdigest(),
                           "response": status, "effect": effect, "effects": self.effects})
        if status == "disconnect":
            return status, None
        if status != 200:
            if sdk == "stripe":
                return status, {"error": {"type": "api_error", "message": "fixture"}}
            return status, {"errors": [{"category": "API_ERROR", "code": "INTERNAL_SERVER_ERROR"}]}
        if sdk == "stripe":
            return status, {"object": "payment_intent", "id": f"pi_{effect}"}
        return status, {"payment": {"id": f"pay_{effect}"}}

    def supplied_key(self):
        policy = self.experiment[4]
        if policy == "generated":
            return None
        return "order-fixture-" + str(len(self.calls) + 1 if policy == "fresh" else 1)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        run = self.server.run
        try:
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            status, data = run.receive(self.path, self.headers, raw)
        except Exception as exc:
            run.error = exc
            status, data = 400, {}
        if status == "disconnect":
            self.close_connection = True
            self.connection.shutdown(socket.SHUT_RDWR)
            return
        data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@contextmanager
def client(sdk, budget, base_url):
    if sdk == "stripe":
        import requests
        import stripe
        options = {} if budget == "default" else {"max_network_retries": budget}
        with requests.Session() as session:
            session.trust_env = False
            transport = stripe.RequestsClient(session=session, timeout=5)
            api = stripe.StripeClient(DUMMY, base_addresses={"api": base_url},
                                      http_client=transport, **options)

            def stripe_create(key):
                try:
                    obj = api.v1.payment_intents.create(
                        {"amount": 1250, "currency": "usd"},
                        options={"idempotency_key": key} if key else {})
                except stripe.StripeError as exc:
                    return {"outcome": exc.http_status or "disconnect", "error": type(exc).__name__}
                return {"outcome": 200, "receipt": obj.id}
            yield stripe_create
    else:
        import httpx
        from square import Square
        from square.core.api_error import ApiError
        options = {} if budget == "default" else {"request_options": {"max_retries": budget}}
        with httpx.Client(trust_env=False, follow_redirects=False, timeout=5) as transport:
            api = Square(token=DUMMY, base_url=base_url, httpx_client=transport)

            def square_create(key):
                try:
                    obj = api.payments.create(source_id=DUMMY, idempotency_key=key,
                                              amount_money={"amount": 1250, "currency": "USD"},
                                              **options)
                except ApiError as exc:
                    return {"outcome": exc.status_code, "error": type(exc).__name__}
                except httpx.RemoteProtocolError as exc:
                    return {"outcome": "disconnect", "error": type(exc).__name__}
                return {"outcome": 200, "receipt": obj.payment.id}
            yield square_create


def run(server, experiment):
    block, sdk, budget, *_ = experiment
    state = server.run = Receiver(experiment)
    with client(sdk, budget, "http://%s:%d" % server.server_address) as create:
        for _ in range(2 if block == "resubmit" else 1):
            result = create(state.supplied_key())
            if state.error:
                raise state.error
            state.calls.append(result)
    return {"design": list(experiment), "posts": state.posts, "calls": state.calls}


def measure():
    lock = (ROOT / "requirements.txt").read_bytes()
    pins = dict(re.findall(r"^([\w-]+)==([\w.]+)", lock.decode(), re.M))
    for pkg, expected in pins.items():
        if version(pkg) != expected:
            raise RuntimeError(f"Install the locked release of {pkg}")
    with TCPServer((ADDRESS, 0), Handler) as server:
        restrict_network(server.server_address)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            rows = [run(server, experiment) for experiment in design()]
        finally:
            server.shutdown()
            thread.join()
    return {"versions": pins, "lock_sha256": hashlib.sha256(lock).hexdigest(), "rows": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Re-run the clients and compare to the archive")
    args = parser.parse_args()
    report = measure()
    audit(report)
    rows = report["rows"]
    for name, data in (("results.json", json.dumps(report, sort_keys=True, indent=2) + "\n"),
                       ("summary.csv", summarize(rows))):
        file = ROOT / name
        if args.check:
            if file.read_bytes() != data.encode():
                raise SystemExit(f"{name} does not match the new measurements")
        else:
            file.write_bytes(data.encode())
    print(len(rows), "episodes,", sum(len(r["calls"]) for r in rows), "calls,",
          sum(len(r["posts"]) for r in rows), "received POSTs")
