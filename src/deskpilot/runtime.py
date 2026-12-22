"""Durable goal runs. SQL transactions never span external actions."""

import fcntl
import hashlib
import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from graphlib import TopologicalSorter
from pathlib import Path

READ = {
    "read",
    "extract",
    "wait",
    "tabs",
    "snapshot",
    "verify",
    "verify_checked",
    "verify_value",
}
CHECK = {"verify", "verify_checked", "verify_value"}


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def effect(step):
    if "web" in step:
        return step["web"]["action"] not in READ
    return "line" in step or "click" in step


def assertion(step):
    return (
        bool(set(step) & {"expect", "title", "check"})
        or step.get("web", {}).get("action") in CHECK
    )


def compile_plan(nodes, requirements):
    if (
        not nodes
        or len(nodes) > 64
        or not requirements
        or len(set(requirements)) != len(requirements)
    ):
        raise ValueError("Expected 1-64 nodes and unique requirements")
    graph = {}
    covered = set()
    for n in nodes:
        key = n["id"]
        if not isinstance(key, str) or not key or key in graph:
            raise ValueError("Duplicate or invalid node")
        graph[key] = set(n.get("after", []))
        if len(n["step"]) != 1:
            raise ValueError("One operation per node")
        if "proves" in n:
            if not assertion(n["step"]) or n["proves"] in covered:
                raise ValueError("Require a unique assertion")
            covered.add(n["proves"])
    if covered != set(requirements) or any(
        deps - graph.keys() for deps in graph.values()
    ):
        raise ValueError("Uncovered requirement or unknown dependency")
    order = list(TopologicalSorter(graph).static_order())
    by_id = {n["id"]: n for n in nodes}
    writes = {n["id"] for n in nodes if effect(n["step"])}
    ancestors = {}
    for k in order:
        ancestors[k] = graph[k].union(*(ancestors[d] for d in graph[k]))
        if "proves" in by_id[k] and not writes <= ancestors[k]:
            raise ValueError("Final checks must depend on every write")
    return [by_id[k] for k in order]


class Ledger:
    def __init__(self, root=None):
        self.root = root or Path.home() / ".deskpilot" / "runs"
        self.db = self.root / "ledger.sqlite3"

    @contextmanager
    def connect(self):
        self.root.mkdir(parents=True, mode=0o700, exist_ok=True)
        db = sqlite3.connect(self.db, timeout=3)
        try:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, state TEXT);
            CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, run TEXT, body TEXT);
            CREATE INDEX IF NOT EXISTS history ON events(run,seq);
            """)
            with db:
                yield db
        finally:
            db.close()

    @contextmanager
    def lease(self, keys):
        self.root.mkdir(parents=True, mode=0o700, exist_ok=True)
        locks = []
        try:
            for key in sorted(set(keys)):
                f = (self.root / (digest(key) + ".lock")).open("a")
                locks.append(f)
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise RuntimeError("Resource busy") from None
            yield
        finally:
            for f in locks:
                f.close()

    def commit(self, state, kind, **fields):
        state["revision"] += 1
        event = {
            "time": time.time(),
            "revision": state["revision"],
            "kind": kind,
            **fields,
        }
        with self.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO runs VALUES(?,?)",
                (state["id"], json.dumps(state)),
            )
            db.execute(
                "INSERT INTO events(run,body) VALUES(?,?)",
                (state["id"], json.dumps(event)),
            )

    def load(self, id):
        with self.connect() as db:
            row = db.execute("SELECT state FROM runs WHERE id=?", (id,)).fetchone()
        if not row:
            raise ValueError("Unknown run")
        return json.loads(row[0])

    def events(self, id, offset=0):
        with self.connect() as db:
            return [
                json.loads(r[0])
                for r in db.execute(
                    "SELECT body FROM events WHERE run=? ORDER BY seq LIMIT 25 OFFSET ?",
                    (id, offset),
                )
            ]


class Runtime:
    def __init__(self, runner, root=None):
        self.runner = runner
        self.store = Ledger(root)
        self.active = None
        self.cancel = False

    def scope(self):
        b = self.runner.backend
        if b.name == "native":
            return ["native", b.pid, str(b.app.launchDate())]
        if b.name == "browser":
            return ["browser", b.profile]
        if b.name != "sandbox":
            raise ValueError("Use the delegated task API")
        return [b.name]

    def status(self, id):
        state = self.store.load(id)
        if state["status"] == "running":
            try:
                with self.store.lease(["run:" + id]):
                    state = self.store.load(id)
                    if state["status"] == "running":
                        state["status"] = (
                            "uncertain" if state["pending"] else "interrupted"
                        )
                        self.store.commit(state, "interruption_detected")
            except RuntimeError:
                pass
        return self.summary(state)

    def context_id(self):
        b = self.runner.backend
        if b.name == "browser":
            page = b.page
            if not page or page.is_closed():
                return None
            return digest([b.profile, page.url])
        if b.name == "native":
            return digest([b.pid, b.window()])
        return None

    def submit(self, nodes, requirements, resource="", budget=128):
        plan = compile_plan(nodes, requirements)
        self.runner.validate_steps([n["step"] for n in plan])
        if not len(plan) <= budget <= 512:
            raise ValueError("Invalid step budget")
        scope = self.scope()
        state = {
            "context": self.context_id(),
            "id": uuid.uuid4().hex,
            "scope": scope,
            "requirements": requirements,
            "plan": plan,
            "resource": resource,
            "remaining": budget,
            "status": "ready",
            "done": [],
            "pending": None,
            "revision": 0,
            "proof": {},
            "version": 1,
        }
        self.store.commit(state, "submitted", plan_hash=digest(plan))
        return self.summary(state)

    @staticmethod
    def summary(state):
        return {k: v for k, v in state.items() if k != "plan"}

    def reconcile(self, id, decision, note):
        if decision not in ("applied", "not_applied") or not note.strip():
            raise ValueError("Need explicit observation")
        with self.store.lease(["run:" + id]):
            s = self.store.load(id)
            if not s["pending"] or self.scope() != s["scope"]:
                raise ValueError("Check run and scope")
            if decision == "applied":
                s["done"].append(s["pending"])
            s["pending"] = None
            s["status"] = "ready"
            self.store.commit(s, "reconciled", decision=decision, note=note[:512])
            return self.summary(s)

    def replan(self, id, nodes):
        with self.store.lease(["run:" + id]):
            s = self.store.load(id)
            if s["pending"] or s["status"] != "failed" or s["version"] >= 4:
                raise ValueError("Replan unavailable")
            plan = compile_plan(nodes, s["requirements"])
            self.runner.validate_steps([n["step"] for n in plan])
            if plan == s["plan"]:
                raise ValueError("Unchanged plan")
            old = {n["id"]: n for n in s["plan"]}
            new = {n["id"]: n for n in plan}
            before = {n["proves"]: n["step"] for n in old.values() if "proves" in n}
            after = {n["proves"]: n["step"] for n in plan if "proves" in n}
            if before != after:
                raise ValueError("Cannot weaken or change acceptance criteria")
            for key in s["done"]:
                if effect(old[key]["step"]) and new.get(key) != old[key]:
                    raise ValueError("Completed writes must be retained unchanged")
            s["done"] = [k for k in s["done"] if effect(old[k]["step"])]
            s.update(plan=plan, version=s["version"] + 1, status="ready", proof={})
            self.store.commit(
                s, "replanned", previous=list(old), plan_hash=digest(plan)
            )
            return self.summary(s)

    async def run(self, id):
        if self.active or self.runner.busy:
            raise RuntimeError("Busy")
        with self.store.lease(["run:" + id]):
            s = self.store.load(id)
            if s["scope"] != self.scope():
                raise ValueError("Rebind original target")
            if s["pending"]:
                s["status"] = "uncertain"
                return self.summary(s)
            if s["status"] == "verified":
                return self.summary(s)
            if s.get("context") and s["context"] != self.context_id():
                raise ValueError("Restore the saved page/window before resuming")
            keys = ["desktop" if s["scope"][0] == "native" else str(s["scope"])]
            if s["resource"]:
                keys.append("business:" + s["resource"])
            with self.store.lease(keys):
                self.active = id
                self.cancel = False
                try:
                    return await self.drive(s)
                finally:
                    self.active = None

    async def drive(self, s):
        s["status"] = "running"
        s["proof"] = {}
        s["done"] = [
            n["id"] for n in s["plan"] if n["id"] in s["done"] and effect(n["step"])
        ]
        self.store.commit(s, "started")
        for n in s["plan"]:
            k = n["id"]
            step = n["step"]
            if k in s["done"]:
                continue
            if self.cancel or s["remaining"] <= 0:
                s["status"] = "cancelled" if self.cancel else "budget_exhausted"
                break
            s["remaining"] -= 1
            if effect(step):
                if s["context"] and self.context_id() != s["context"]:
                    s["status"] = "needs_input"
                    break
                s["pending"] = k
            self.store.commit(s, "intent", node=k, write=effect(step))
            t = time.monotonic()
            try:
                result = await self.runner.run([step])
                if result["status"] == "stopped":
                    self.cancel = True
                if result["status"] == "stopped" and not result["steps"]:
                    s["status"] = "uncertain" if s["pending"] else "cancelled"
                    break
                if result.get("verification") == "incomplete":
                    raise ValueError("Incomplete evidence")
            except BaseException as exc:
                s["status"] = "uncertain" if s["pending"] else "failed"
                self.store.commit(s, "error", node=k, reason=type(exc).__name__)
                if not isinstance(exc, Exception):
                    raise
                return self.summary(s)
            observed_context = self.context_id()
            if s["context"] and not effect(step) and s["context"] != observed_context:
                s["status"] = "needs_input"
                self.store.commit(s, "context_changed", node=k)
                return self.summary(s)
            s["context"] = observed_context
            s["done"].append(k)
            s["pending"] = None
            if "proves" in n:
                s["proof"][n["proves"]] = s["revision"] + 1
            self.store.commit(
                s,
                "asserted" if assertion(step) else "receipt",
                node=k,
                expected=step if assertion(step) else None,
                result=result,
                context=s["context"],
                result_bytes=len(json.dumps(result, ensure_ascii=False).encode()),
                elapsed_ms=round((time.monotonic() - t) * 1000),
            )
        else:
            s["status"] = (
                "verified"
                if set(s["proof"]) == set(s["requirements"])
                else "unverified"
            )
        self.store.commit(s, s["status"])
        return self.summary(s)
