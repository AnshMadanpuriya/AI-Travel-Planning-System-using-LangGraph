"""Local-first account sync, revision-safe collaboration, and minimal public shares.

SQLite is intended for one deployment with an attached persistent volume. All
authorization is enforced server-side; browser storage is never an auth source.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator

router = APIRouter(prefix="/api/studio", tags=["Trip studio"])
COOKIE = "voyagegraph_session"
SESSION_TTL = 7 * 24 * 3600
SHARE_TTL = 7 * 24 * 3600
MAX_RECORD_BYTES = 512_000
MAX_TRIPS = 30
PROJECT_ROOT = Path(__file__).resolve().parents[2]
Id = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,80}$")]
Token = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{40,100}$")]

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
 id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
 password_hash TEXT NOT NULL, salt TEXT NOT NULL, created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
 token_hash TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
 expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS trips (
 id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
 local_id TEXT NOT NULL, version INTEGER NOT NULL, record TEXT NOT NULL, updated INTEGER NOT NULL,
 UNIQUE(owner_id, local_id)
);
CREATE TABLE IF NOT EXISTS shares (
 token_hash TEXT PRIMARY KEY, trip_id TEXT NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
 role TEXT NOT NULL CHECK(role IN ('view','edit')), expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS collaborators (
 trip_id TEXT NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
 account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
 PRIMARY KEY(trip_id, account_id)
);
CREATE TABLE IF NOT EXISTS attempts (bucket TEXT PRIMARY KEY, count INTEGER NOT NULL, expires INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS studio_trips_owner_idx ON trips(owner_id);
CREATE INDEX IF NOT EXISTS studio_members_account_idx ON collaborators(account_id);
CREATE INDEX IF NOT EXISTS studio_sessions_expire_idx ON sessions(expires);
"""


@contextmanager
def database():
    path = Path(os.getenv("VOYAGEGRAPH_DB_PATH") or PROJECT_ROOT / "data" / "studio.sqlite3")
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA journal_mode = WAL")
        db.executescript(SCHEMA)
        with db:
            yield db
    finally:
        db.close()


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def password_hash(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600_000).hex()


def now() -> int:
    return int(time.time())


def json_mutation(request: Request) -> None:
    # SameSite cookie plus Origin/fetch-metadata and JSON-only writes protect
    # against cross-origin forms. No CORS is enabled for account routes.
    origin = request.headers.get("origin")
    if origin:
        try:
            parsed = urlsplit(origin)
            if parsed.scheme not in {"https", "http"} or parsed.netloc != request.url.netloc:
                raise HTTPException(403, "Cross-origin request rejected.")
        except ValueError as error:
            raise HTTPException(403, "Cross-origin request rejected.") from error
    if request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}:
        raise HTTPException(403, "Cross-origin request rejected.")
    if request.headers.get("content-type", "").split(";", 1)[0].strip() != "application/json":
        raise HTTPException(415, "Send JSON.")


def throttle(request: Request, action: str, maximum: int, window: int) -> None:
    # Commit counters before rejecting a credential. Reverse proxies should
    # also enforce IP-based ingress limits and forward only trusted headers.
    ip = request.client.host if request.client else "unknown"
    bucket = digest(f"{action}:{ip}")
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM attempts WHERE expires <= ?", (now(),))
        db.execute(
            "INSERT INTO attempts VALUES(?,1,?) ON CONFLICT(bucket) DO UPDATE SET count=count+1",
            (bucket, now() + window),
        )
        count = db.execute("SELECT count FROM attempts WHERE bucket=?", (bucket,)).fetchone()[0]
    if count > maximum:
        raise HTTPException(429, "Too many attempts. Please try again later.")


def get_account(request: Request, db: sqlite3.Connection, *, required: bool = True):
    token = request.cookies.get(COOKIE, "")
    row = None
    if token and len(token) <= 100:
        row = db.execute(
            """SELECT a.id, a.username FROM accounts a JOIN sessions s ON a.id=s.account_id
               WHERE s.token_hash=? AND s.expires>?""",
            (digest(token), now()),
        ).fetchone()
    if row is None and required:
        raise HTTPException(401, "Sign in to sync trips.")
    return dict(row) if row else None


def issue_session(request: Request, response: Response, db, account_id: str):
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessions WHERE expires<=?", (now(),))
    old = request.cookies.get(COOKIE, "")
    if old and len(old) <= 100:
        db.execute("DELETE FROM sessions WHERE token_hash=?", (digest(old),))
    db.execute(
        "INSERT INTO sessions VALUES (?,?,?)", (digest(token), account_id, now() + SESSION_TTL)
    )
    secure = request.url.scheme == "https" or os.getenv("VOYAGEGRAPH_SECURE_COOKIE") == "1"
    response.set_cookie(
        COOKIE,
        token,
        max_age=SESSION_TTL,
        httponly=True,
        secure=secure,
        samesite="strict",
        path="/",
    )


# Email is an optional sign-in identifier, not a verified email address.
# Do not use it for ownership proofs, password reset or communication.
USERNAME_PATTERN = re.compile(r"[A-Za-z0-9_.-]{3,32}")
EMAIL_PATTERN = re.compile(
    r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~.-]{1,64}@"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+"
)


class LoginCredentials(BaseModel):
    username: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("username", mode="before")
    @classmethod
    def normalize_identifier(cls, value):
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("username")
    @classmethod
    def validate_identifier(cls, value: str) -> str:
        if USERNAME_PATTERN.fullmatch(value):
            return value
        if EMAIL_PATTERN.fullmatch(value):
            local = value.split("@", 1)[0]
            if not local.startswith(".") and not local.endswith(".") and ".." not in local:
                return value
        raise ValueError("Invalid sign-in identifier.")


class RegisterCredentials(LoginCredentials):
    password: str = Field(min_length=12, max_length=128)

    @field_validator("password")
    @classmethod
    def nonblank_password(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Password must not be blank.")
        return value


class TripWrite(BaseModel):
    record: dict
    cloud_id: Id | None = None
    version: int | None = Field(default=None, ge=1, le=2_000_000_000)


class ShareWrite(BaseModel):
    role: Literal["view", "edit"]


class ShareToken(BaseModel):
    token: Token


def _is_text(value, max_length, *, optional=False):
    return (optional and value is None) or (isinstance(value, str) and len(value) <= max_length)


def validate_record(record: dict) -> str:
    """Accept bounded, structurally valid snapshots, not arbitrary application state."""
    allowed = {
        "id",
        "created_at",
        "brief",
        "draft",
        "draft_error",
        "evidence",
        "budget",
        "budget_state",
        "map_plan",
        "map_state",
        "refinements",
        "partial",
        "edited_at",
    }
    record = {key: value for key, value in record.items() if key in allowed}
    brief = record.get("brief")
    draft = record.get("draft")
    if not isinstance(brief, dict) or not isinstance(draft, dict):
        raise HTTPException(422, "A complete trip itinerary is required for sync.")
    if not all(_is_text(brief.get(k), 120) and brief[k].strip() for k in ("origin", "destination")):
        raise HTTPException(422, "Trip origin and destination are required.")
    try:
        departure = date.fromisoformat(brief["departure"])
        returning = date.fromisoformat(brief["return_date"])
    except (KeyError, TypeError, ValueError) as error:
        raise HTTPException(422, "Invalid trip dates.") from error
    days = draft.get("days")
    if (
        not isinstance(days, list)
        or not 1 <= len(days) <= 31
        or len(days) != (returning - departure).days + 1
    ):
        raise HTTPException(422, "Invalid itinerary days.")
    if type(brief.get("budget_inr")) is not int or not 1000 <= brief["budget_inr"] <= 10_000_000:
        raise HTTPException(422, "Invalid trip budget.")
    if type(brief.get("travelers")) is not int or not 1 <= brief["travelers"] <= 9:
        raise HTTPException(422, "Invalid traveler count.")
    for number, day in enumerate(days, 1):
        if (
            not isinstance(day, dict)
            or type(day.get("day")) is not int
            or day["day"] != number
            or not _is_text(day.get("title"), 180)
        ):
            raise HTTPException(422, "Invalid itinerary day.")
        try:
            valid_date = (date.fromisoformat(day["date"]) - departure).days == number - 1
        except (KeyError, TypeError, ValueError):
            valid_date = False
        if not valid_date:
            raise HTTPException(422, "Itinerary dates must match trip dates.")
        activities = day.get("activities")
        if not isinstance(activities, list) or len(activities) > 20:
            raise HTTPException(422, "At most 20 activities per day.")
        for activity in activities:
            if not isinstance(activity, dict) or not (
                _is_text(activity.get("title"), 180)
                and activity["title"].strip()
                and _is_text(activity.get("detail"), 1500)
                and _is_text(activity.get("slot"), 40)
                and _is_text(activity.get("time"), 5, optional=True)
            ):
                raise HTTPException(422, "Invalid activity.")
            if activity.get("place") is not None and not isinstance(activity["place"], dict):
                raise HTTPException(422, "Invalid activity location.")
    for key in ("evidence", "refinements"):
        if key in record and (
            not isinstance(record[key], list) or not all(isinstance(x, dict) for x in record[key])
        ):
            raise HTTPException(422, "Invalid trip data.")
    for key in ("budget", "budget_state", "map_plan", "map_state"):
        if record.get(key) is not None and not isinstance(record[key], dict):
            raise HTTPException(422, "Invalid trip data.")
    map_snapshot = record.get("map_plan")
    if map_snapshot is not None:
        map_days = map_snapshot.get("days")
        if not isinstance(map_days, list) or len(map_days) != len(days):
            raise HTTPException(422, "Map days must match the trip.")
        for index, map_day in enumerate(map_days):
            if (
                not isinstance(map_day, dict)
                or map_day.get("day") != index + 1
                or map_day.get("date") != days[index]["date"]
            ):
                raise HTTPException(422, "Invalid map day.")
            for key in ("stops", "unlocated"):
                entries = map_day.get(key, [])
                if (
                    not isinstance(entries, list)
                    or len(entries) > 30
                    or not all(isinstance(entry, dict) for entry in entries)
                ):
                    raise HTTPException(422, "Invalid map stops.")
                for entry in entries:
                    windows = entry.get("opening_windows")
                    if windows is not None and (
                        not isinstance(windows, list)
                        or not all(
                            isinstance(w, list)
                            and len(w) == 2
                            and all(isinstance(x, str) for x in w)
                            for w in windows
                        )
                    ):
                        raise HTTPException(422, "Invalid map opening hours.")
        for key in ("hotels", "unscheduled"):
            entries = map_snapshot.get(key, [])
            if not isinstance(entries, list) or not all(
                isinstance(entry, dict) for entry in entries
            ):
                raise HTTPException(422, "Invalid map options.")
    budget = record.get("budget")
    if budget and (
        budget.get("version") != 1
        or not isinstance(budget.get("groups"), list)
        or not isinstance(budget.get("allowances_paise"), dict)
    ):
        raise HTTPException(422, "Invalid budget snapshot.")
    try:
        encoded = json.dumps(record, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    except (ValueError, TypeError, RecursionError) as error:
        raise HTTPException(422, "Invalid trip data.") from error
    if len(encoded.encode()) > MAX_RECORD_BYTES:
        raise HTTPException(413, "Trip is too large to sync. Export a local copy.")
    return encoded


def trip_row(db, account_id, trip_id):
    row = db.execute(
        """SELECT t.*, CASE WHEN t.owner_id=? THEN 'owner' ELSE 'editor' END AS role
           FROM trips t LEFT JOIN collaborators c ON t.id=c.trip_id AND c.account_id=?
           WHERE t.id=? AND (t.owner_id=? OR c.account_id IS NOT NULL)""",
        (account_id, account_id, trip_id, account_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Trip not found.")
    return row


def serialize_trip(row):
    return {
        "id": row["id"],
        "version": row["version"],
        "updated": row["updated"],
        "role": row["role"],
        "record": json.loads(row["record"]),
    }


@router.get("/session")
def session(request: Request):
    with database() as db:
        return {"account": get_account(request, db, required=False)}


@router.post("/register")
def register(payload: RegisterCredentials, request: Request, response: Response):
    json_mutation(request)
    throttle(request, "register", 8, 3600)
    username, salt = payload.username, secrets.token_hex(16)
    account_id = secrets.token_hex(16)
    hashed = password_hash(payload.password, salt)
    with database() as db:
        try:
            db.execute(
                "INSERT INTO accounts VALUES(?,?,?,?,?)",
                (account_id, username, hashed, salt, now()),
            )
        except sqlite3.IntegrityError as error:
            raise HTTPException(
                409, "This username or email is already registered. Sign in instead."
            ) from error
        issue_session(request, response, db, account_id)
    return {"account": {"id": account_id, "username": username}}


@router.post("/login")
def login(payload: LoginCredentials, request: Request, response: Response):
    json_mutation(request)
    throttle(request, "login", 20, 900)
    with database() as db:
        row = db.execute("SELECT * FROM accounts WHERE username=?", (payload.username,)).fetchone()
        candidate = password_hash(payload.password, row["salt"] if row else "0" * 32)
        if row is None or not hmac.compare_digest(candidate, row["password_hash"]):
            raise HTTPException(
                401, "The username/email or password is incorrect. Try again or create an account."
            )
        issue_session(request, response, db, row["id"])
        return {"account": {"id": row["id"], "username": row["username"]}}


@router.post("/logout")
def logout(request: Request, response: Response):
    json_mutation(request)
    with database() as db:
        token = request.cookies.get(COOKIE, "")
        if token and len(token) <= 100:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (digest(token),))
    response.delete_cookie(COOKIE, path="/", samesite="strict")
    return {"ok": True}


@router.get("/trips")
def list_trips(request: Request):
    with database() as db:
        account = get_account(request, db)
        rows = db.execute(
            """SELECT t.id,t.version,t.updated,t.local_id,
               CASE WHEN t.owner_id=? THEN 'owner' ELSE 'editor' END AS role
               FROM trips t LEFT JOIN collaborators c ON t.id=c.trip_id AND c.account_id=?
               WHERE t.owner_id=? OR c.account_id IS NOT NULL ORDER BY t.updated DESC LIMIT ?""",
            (account["id"], account["id"], account["id"], MAX_TRIPS * 2),
        ).fetchall()
        return {"trips": [dict(r) for r in rows]}


@router.get("/trips/{trip_id}")
def get_trip(trip_id: Id, request: Request):
    with database() as db:
        account = get_account(request, db)
        return serialize_trip(trip_row(db, account["id"], trip_id))


@router.post("/trips")
def write_trip(payload: TripWrite, request: Request):
    json_mutation(request)
    throttle(request, "save", 180, 300)
    encoded = validate_record(payload.record)
    local_id = payload.record.get("id")
    if (
        not isinstance(local_id, str)
        or not 1 <= len(local_id) <= 80
        or not all(c.isascii() and (c.isalnum() or c in "_-") for c in local_id)
    ):
        raise HTTPException(422, "Invalid local trip ID.")
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        account = get_account(request, db)
        if payload.cloud_id:
            row = trip_row(db, account["id"], payload.cloud_id)
            if payload.version != row["version"]:
                raise HTTPException(
                    409, "This trip changed. Load the latest version or save your edits as a copy."
                )
            if local_id != row["local_id"]:
                raise HTTPException(422, "Trip identity cannot change.")
            db.execute(
                "UPDATE trips SET record=?,version=version+1,updated=? WHERE id=?",
                (encoded, now(), row["id"]),
            )
            trip_id = row["id"]
        else:
            if payload.version is not None:
                raise HTTPException(422, "New trips cannot have a cloud revision.")
            count = db.execute(
                "SELECT count(*) FROM trips WHERE owner_id=?", (account["id"],)
            ).fetchone()[0]
            if count >= MAX_TRIPS:
                raise HTTPException(409, "Account trip limit reached. Delete a trip first.")
            trip_id = secrets.token_hex(16)
            try:
                db.execute(
                    "INSERT INTO trips VALUES(?,?,?,?,?,?)",
                    (trip_id, account["id"], local_id, 1, encoded, now()),
                )
            except sqlite3.IntegrityError as error:
                raise HTTPException(
                    409, "A synced copy of this trip already exists. Refresh your account trips."
                ) from error
        return serialize_trip(trip_row(db, account["id"], trip_id))


@router.delete("/trips/{trip_id}")
def delete_trip(trip_id: Id, request: Request):
    json_mutation(request)
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        account = get_account(request, db)
        row = trip_row(db, account["id"], trip_id)
        if row["role"] == "owner":
            db.execute("DELETE FROM trips WHERE id=?", (trip_id,))
        else:
            db.execute(
                "DELETE FROM collaborators WHERE trip_id=? AND account_id=?",
                (trip_id, account["id"]),
            )
    return {"ok": True}


@router.post("/trips/{trip_id}/shares")
def create_share(trip_id: Id, payload: ShareWrite, request: Request):
    json_mutation(request)
    throttle(request, "share", 30, 3600)
    token = secrets.token_urlsafe(32)
    with database() as db:
        account = get_account(request, db)
        row = trip_row(db, account["id"], trip_id)
        if row["role"] != "owner":
            raise HTTPException(403, "Only the trip owner can invite others.")
        db.execute("DELETE FROM shares WHERE expires<=?", (now(),))
        db.execute(
            "INSERT INTO shares VALUES(?,?,?,?)",
            (digest(token), trip_id, payload.role, now() + SHARE_TTL),
        )
    return {"token": token, "role": payload.role, "expires_in": SHARE_TTL}


@router.delete("/trips/{trip_id}/shares")
def revoke_sharing(trip_id: Id, request: Request):
    json_mutation(request)
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        account = get_account(request, db)
        row = trip_row(db, account["id"], trip_id)
        if row["role"] != "owner":
            raise HTTPException(403, "Only the trip owner can revoke access.")
        db.execute("DELETE FROM shares WHERE trip_id=?", (trip_id,))
        db.execute("DELETE FROM collaborators WHERE trip_id=?", (trip_id,))
    return {"ok": True}


def active_share(db, token):
    row = db.execute(
        """SELECT s.role,s.trip_id,t.record FROM shares s JOIN trips t ON t.id=s.trip_id
           WHERE s.token_hash=? AND s.expires>?""",
        (digest(token), now()),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Share link expired or was revoked.")
    return row


def public_record(record):
    # Public views do not disclose notes, hotel/base coordinates, user identity,
    # detailed expenses, provider traces or other private account information.
    brief = record["brief"]
    return {
        "brief": {k: brief[k] for k in ("origin", "destination", "departure", "return_date")},
        "draft": {
            "days": [
                {
                    "day": d["day"],
                    "date": d["date"],
                    "title": d["title"],
                    "activities": [
                        {k: a[k] for k in ("title", "slot", "time") if k in a}
                        for a in d["activities"]
                    ],
                }
                for d in record["draft"]["days"]
            ]
        },
    }


@router.post("/shares/preview")
def share_preview(payload: ShareToken, request: Request):
    json_mutation(request)
    throttle(request, "preview", 120, 300)
    with database() as db:
        row = active_share(db, payload.token)
        return {"role": row["role"], "record": public_record(json.loads(row["record"]))}


@router.post("/shares/accept")
def accept_share(payload: ShareToken, request: Request):
    json_mutation(request)
    throttle(request, "accept", 30, 3600)
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        account = get_account(request, db)
        row = active_share(db, payload.token)
        if row["role"] != "edit":
            raise HTTPException(403, "This link is read-only.")
        owner = db.execute("SELECT owner_id FROM trips WHERE id=?", (row["trip_id"],)).fetchone()[0]
        if owner != account["id"]:
            count = db.execute(
                "SELECT count(*) FROM collaborators WHERE account_id=?", (account["id"],)
            ).fetchone()[0]
            already = db.execute(
                "SELECT 1 FROM collaborators WHERE trip_id=? AND account_id=?",
                (row["trip_id"], account["id"]),
            ).fetchone()
            if count >= MAX_TRIPS and not already:
                raise HTTPException(409, "Shared trip limit reached.")
            db.execute(
                "INSERT OR IGNORE INTO collaborators VALUES(?,?)", (row["trip_id"], account["id"])
            )
        # Editor invitation is single-use; revoke access to remove its grant.
        db.execute("DELETE FROM shares WHERE token_hash=?", (digest(payload.token),))
        return serialize_trip(trip_row(db, account["id"], row["trip_id"]))
