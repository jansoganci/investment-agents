"""Sends what the cloud copy lacks to the ingest Worker (docs/RADAR_SYNC.md). Off unless `radar.sync.enabled` is true.

A batch is recorded as delivered only after the receiver accepted it, so whatever fails is sent again. A sync is closed with a
commit; until then the receiver does not count it as complete. The Eye does not know this module and is never held up by it."""

from __future__ import annotations

import http.client
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from shared import clock, runlog
from shared import db as dbmod
from shared.radar import changes, contract, view

JOB = "radar-sync"
LOCK_FILE = "radar-sync.lock"
SOURCE_KEY = "radar_source_id"           # the `settings` row that names this database to the receiver
EYE_JOB, EYE_POLL_SECONDS = "eye", 60
ID_VAR, SECRET_VAR = "RADAR_ACCESS_CLIENT_ID", "RADAR_ACCESS_CLIENT_SECRET"
LOCAL_HOSTS = ("127.0.0.1", "localhost")
# D1 rows one record is expected to cost, index entries included (the receiver counts the real number).
ITEM_WRITES, DAY_WRITES, BATCH_WRITES = 10, 2, 3


class SyncError(Exception):
    pass


class Unreachable(SyncError):
    """The receiver could not be reached or failed. The next run tries again."""


class Refused(SyncError):
    def __init__(self, status: int, code: str):
        super().__init__(f"the receiver refused (HTTP {status}, {code}). {EXPLAIN.get(code, '')}".strip())
        self.status, self.code = status, code


EXPLAIN = {
    "unauthorized": "Check the service token in .env and in Access.",
    "wrong_source": "The cloud copy belongs to another database.",
    "not_initialised": "Run sync --init once.",
    "stale": "A newer sync has already arrived.",
    "sync_closed": "That sync was already completed; the next run starts a new one.",
    "clock": "Check this machine's clock.",
    "window": "radar.window_days and the receiver's WINDOW_DAYS differ.",
    "removal_refused": "A removal that age does not explain. Run sync --verify.",
    "contract": "The receiver does not accept a record. Nothing is skipped; this has to be fixed.",
    "paused": "The receiver is paused.",
    "schema": "The cloud database lacks the tables of this version (migration 0002).",
}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None                       # a login page must never receive the token


class Http:
    """The receiver over HTTPS, with the Access service token. Nothing it sends or receives is printed."""

    def __init__(self, base: str, client_id: str, client_secret: str, *, timeout: float = 30, sleep=time.sleep):
        parts = urllib.parse.urlsplit(base)
        local = parts.hostname in LOCAL_HOSTS
        if parts.scheme != "https" and not (local and parts.scheme == "http"):
            raise SyncError("the receiver's address must be https")
        self.base, self.timeout, self.sleep = base.rstrip("/"), timeout, sleep
        self.auth = {"CF-Access-Client-Id": client_id, "CF-Access-Client-Secret": client_secret}
        handlers = [_NoRedirect()] + ([urllib.request.ProxyHandler({})] if local else [])
        self.opener = urllib.request.build_opener(*handlers)

    def __call__(self, method: str, path: str, body: dict | None = None, headers: dict | None = None) -> dict:
        data = None if body is None else json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        send = {**self.auth, **(headers or {}), "User-Agent": "radar-sync", "Content-Type": "application/json"}
        for attempt in (1, 2):
            try:
                request = urllib.request.Request(self.base + path, data=data, headers=send, method=method)
                with self.opener.open(request, timeout=self.timeout) as response:
                    answer = json.loads(response.read())
                if not isinstance(answer, dict):
                    raise ValueError("not an object")
                return answer
            except urllib.error.HTTPError as exc:
                status, code = exc.code, _code(exc)
                if 300 <= status < 400 or status in (401, 403):
                    raise Refused(status, "unauthorized") from None
                if status < 500 or status == 507 or code in ("config", "schema"):
                    raise Refused(status, code) from None
                problem = f"HTTP {status}"
            except (OSError, ValueError, http.client.HTTPException) as exc:          # no network, a cut connection, or an answer that is not ours
                problem = type(exc).__name__
            if attempt == 1:
                self.sleep(2)
        raise Unreachable(f"the receiver could not be reached or failed ({problem})")


def _code(error: urllib.error.HTTPError) -> str:
    """The receiver's short error code; any other text in the answer is ignored."""
    try:
        code = json.loads(error.read(2000)).get("error")
    except (ValueError, AttributeError, OSError):
        code = None
    return code if isinstance(code, str) and re.fullmatch(r"[a-z0-9_]{1,40}", code) else "unknown"


def settings() -> dict:
    return view.cfg()["sync"]


def transport_for(target: str) -> Http:
    base = (settings()["targets"] or {}).get(target)
    if not base:
        raise SyncError(f"radar.sync.targets has no '{target}'")
    client_id, secret = os.environ.get(ID_VAR), os.environ.get(SECRET_VAR)
    if not client_id or not secret:
        raise SyncError(f"{ID_VAR} and {SECRET_VAR} are not set in .env")
    return Http(base, client_id, secret)


def source_id(conn) -> str | None:
    row = conn.execute("SELECT value FROM settings WHERE key = ? AND void = 0 ORDER BY id DESC LIMIT 1", (SOURCE_KEY,)).fetchone()
    return row[0] if row else None


def _current(now: datetime):
    reader = view.connect()
    try:
        current = view.build(reader, now)
        return current, view.health(reader, current)
    finally:
        reader.close()


def _state(conn, transport) -> dict:
    """The receiver as it is, after checking that it speaks our versions and belongs to this database."""
    state = transport("GET", "/v1/state")
    if (state.get("sync_contract"), state.get("batch_contract")) != (contract.SYNC_VERSION, contract.VERSION):
        raise SyncError("the receiver speaks another version; nothing was sent")
    if not state.get("source_id"):
        raise SyncError("the cloud copy is not initialised. Run sync --init once.")
    if state["source_id"] != source_id(conn):
        raise SyncError("the cloud copy belongs to another database; nothing was sent")
    if not re.fullmatch(r"[0-9a-f]{16}", str(state.get("epoch"))):
        raise SyncError("the receiver's answer is not understood; nothing was sent")
    return state


def _later(state: dict, now: datetime) -> datetime:
    """The time of this sync, which is also its id: after anything the receiver has seen, so that two syncs in one second
    never share an id (a completed one accepts nothing more)."""
    last = state.get("watermark")
    return max(now, clock.parse_utc(last) + timedelta(seconds=1)) if last else now


def ledger(target: str, state: dict) -> str:
    """The `radar_deliveries` target. A rebuilt cloud database has a new epoch, so everything is sent to it again."""
    return f"{target}:{state['epoch']}"


def estimate(batch: changes.Batch) -> int:
    doc = batch.doc
    return (ITEM_WRITES * (len(doc["items"]) + len(doc["remove"]["items"]))
            + DAY_WRITES * (len(doc["days"]) + len(doc["remove"]["days"])) + BATCH_WRITES)


def used_today(conn, target: str, now: datetime) -> tuple[int, int]:
    """(expected D1 rows, batches) this machine has had accepted for `target` in this UTC day, the day D1 counts."""
    since = now.strftime("%Y-%m-%dT00:00:00Z")
    items, days, batches = conn.execute(
        "SELECT count(*) FILTER (WHERE kind = 'item'), count(*) FILTER (WHERE kind = 'day'), count(DISTINCT batch_id) "
        "FROM radar_deliveries WHERE target LIKE ? AND delivered_at >= ?", (f"{target}:%", since)).fetchone()
    return items * ITEM_WRITES + days * DAY_WRITES + batches * BATCH_WRITES, batches


@dataclass
class Report:
    sent: int = 0                 # records the receiver accepted
    waiting: int = 0              # changed records not sent in this run
    complete: bool = False
    notes: list = field(default_factory=list)


def _records(doc: dict) -> int:
    return len(doc["items"]) + len(doc["days"]) + len(doc["remove"]["items"]) + len(doc["remove"]["days"])


def _send(conn, transport, key: str, target: str, batches: list, now: datetime, state: dict, report: Report,
          *, repair: bool = False) -> int:
    """Send in order and record each accepted batch. Returns how many went. Stops at a limit; raises on anything else."""
    limits = settings()
    writes, requests = used_today(conn, target, now)
    headers = {"X-Radar-Source": state["source_id"], **({"X-Radar-Repair": "1"} if repair else {})}
    sent, full = 0, False
    for batch in batches:
        only_removals = not (batch.doc["items"] or batch.doc["days"])
        if full and not only_removals:
            continue
        if writes + estimate(batch) > limits["daily_write_limit"] or requests + 1 > limits["daily_request_limit"]:
            report.notes.append("Today's sending limit is reached; the rest goes tomorrow.")
            break
        try:
            answer = transport("POST", "/v1/batches", batch.doc, headers)
        except Refused as exc:
            if exc.code in ("write_budget", "d1_quota"):
                report.notes.append("The cloud's daily write limit is reached; the rest goes tomorrow.")
                break
            if exc.code == "storage_full":
                report.notes.append("The cloud database is full: only removals are sent. Shorten the cloud window.")
                full = True
                continue
            raise
        if answer.get("batch_id") != batch.doc["batch_id"]:
            raise Unreachable("the receiver did not confirm the batch")
        changes.acknowledge(conn, key, batch, now)
        writes, requests, sent = writes + estimate(batch), requests + 1, sent + 1
        report.sent += _records(batch.doc)
    report.waiting = sum(_records(b.doc) for b in batches) - report.sent
    return sent


def _commit(transport, state: dict, sync_id: str, current, health: dict, sent: int, report: Report) -> None:
    doc = {"contract": contract.SYNC_VERSION, "sync_id": sync_id, "complete": report.waiting == 0,
           "window": dict(current.window), "batches": sent, "records": report.sent, "health": health}
    contract.check_commit(doc)
    transport("POST", "/v1/commit", doc, {"X-Radar-Source": state["source_id"]})
    report.complete = doc["complete"]


def _expiry_note(now: datetime) -> str | None:
    last = settings()["token_expires"]
    if not last:
        return None
    left = (date.fromisoformat(str(last)) - clock.local(now).date()).days
    return f"The service token expires in {left} day(s), on {last}." if left <= 30 else None


def eye_is_running(now: datetime | None = None) -> bool:
    """An Eye pass is under way. A row older than any job can run belongs to a dead process and does not count."""
    since = clock.utc_iso((now or clock.now_utc()) - runlog.ABANDONED_AFTER)
    conn = dbmod.connect_readonly()
    try:
        return conn.execute("SELECT 1 FROM runs WHERE job = ? AND status = 'running' AND started_at >= ? LIMIT 1",
                            (EYE_JOB, since)).fetchone() is not None
    finally:
        conn.close()


def wait_for_eye(sleep=time.sleep) -> bool:
    """Before a scheduled sync: let a late or long Eye pass end, so its articles leave with this sync. Waits at most
    `wait_for_eye_minutes` and then lets the sync go on. Only the sync waits; the Eye is not touched.
    Returns whether the pass is still running."""
    for _ in range(int(settings()["wait_for_eye_minutes"])):
        if not eye_is_running():
            return False
        sleep(EYE_POLL_SECONDS)
    return eye_is_running()


def sync(conn, transport, target: str, now: datetime | None = None) -> Report:
    """One ordinary sync. `conn` is a write connection; it is used for the delivery record only."""
    now = now or clock.now_utc()
    report = Report()
    state = _state(conn, transport)
    if state.get("paused"):
        report.notes.append("The receiver is paused; nothing was sent.")
        return report
    now = _later(state, now)
    current, health = _current(now)
    key = ledger(target, state)
    batches = changes.plan(conn, current, key, now)
    sent = _send(conn, transport, key, target, batches, now, state, report)
    _commit(transport, state, clock.utc_iso(now), current, health, sent, report)
    note = _expiry_note(now)
    if note:
        report.notes.append(note)
    return report


def init(conn, transport, now: datetime | None = None) -> str:
    """Bind the cloud copy to this database, once. A database with no news in the window is never bound."""
    current, _ = _current(now or clock.now_utc())
    if not current.items:
        raise SyncError("this database has no news in the window; it is not the one to publish")
    mine = source_id(conn)
    if mine is None:
        mine = secrets.token_hex(16)
        with conn:
            conn.execute("INSERT INTO settings (key, value, created_at) VALUES (?, ?, ?)", (SOURCE_KEY, mine, clock.utc_iso(now)))
    state = transport("GET", "/v1/state")
    if state.get("source_id") == mine:
        return "Already initialised for this database."
    if state.get("source_id"):
        raise SyncError("the cloud copy belongs to another database; it was not changed")
    transport("POST", "/v1/init", {"source_id": mine})
    return "Initialised. Run sync to send the window."


def cloud_records(transport) -> dict:
    """(kind, key) → ("upsert", hash, window day) for everything the receiver says it holds."""
    found = {}
    for kind, plural in (("item", "items"), ("day", "days")):
        after = ""
        while True:
            page = transport("GET", f"/v1/manifest?kind={plural}&after={urllib.parse.quote(after)}")
            for key, digest, window_day in page["rows"]:
                found[(kind, key)] = ("upsert", digest, window_day)
            if not page.get("next"):
                break
            if page["next"] <= after:
                raise SyncError("the receiver's list does not end")
            after = page["next"]
    return found


@dataclass
class Difference:
    missing: int = 0             # recorded as delivered, but not in the cloud
    different: int = 0           # in the cloud with other content
    extra: int = 0               # in the cloud, unknown to this database's delivery record

    @property
    def none(self) -> bool:
        return not (self.missing or self.different or self.extra)


def verify(conn, transport, target: str) -> Difference:
    """Compare the cloud copy with what this database recorded as delivered. Changes nothing."""
    state = _state(conn, transport)
    mine = {k: v for k, v in changes.held(conn, ledger(target, state)).items() if v[0] == "upsert"}
    cloud = cloud_records(transport)
    return Difference(missing=len(mine.keys() - cloud.keys()),
                      different=sum(mine[k][1] != cloud[k][1] for k in mine.keys() & cloud.keys()),
                      extra=len(cloud.keys() - mine.keys()))


def repair(conn, transport, target: str, now: datetime | None = None) -> Report:
    """Make the cloud copy match this database: send what is missing or different, and remove what should not be there —
    at most 1 record in 20 at a time beyond what age explains. By hand only."""
    now = now or clock.now_utc()
    report = Report()
    state = _state(conn, transport)
    now = _later(state, now)
    current, health = _current(now)
    key = ledger(target, state)
    cloud = cloud_records(transport)
    batches = changes.plan(conn, current, key, now, have=cloud, repair_limit=max(1, len(cloud) // 20))
    sent = _send(conn, transport, key, target, batches, now, state, report, repair=True)
    _commit(transport, state, clock.utc_iso(now), current, health, sent, report)
    return report


def failures_in_a_row(job: str = JOB) -> int:
    """How many of the newest runs of `job` ended in an error."""
    conn = dbmod.connect_readonly()
    try:
        rows = conn.execute("SELECT status FROM runs WHERE job = ? ORDER BY id DESC LIMIT 3", (job,)).fetchall()
    finally:
        conn.close()
    count = 0
    for (status,) in rows:
        if status != "error":
            break
        count += 1
    return count
