"""Staff accounts and login sessions.

Passwords are stored as scrypt hashes (hashlib, standard library). A login creates a random session token; only its
SHA-256 is stored, so a copy of the database can't be replayed as a cookie. Users and sessions live in their own file
(users.db) so the demo's throwaway orders database never touches them.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    password_hash TEXT NOT NULL,
    disabled INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    language TEXT,
    admin INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    username TEXT NOT NULL REFERENCES users(username),
    expires_at TEXT NOT NULL
);
"""

USERNAME = re.compile(r"^[a-z0-9][a-z0-9._-]{1,39}$")
MIN_PASSWORD = 10
PRODUCTION_SCRYPT_N = 2**15   # what is documented in the TOM; the tests lower SCRYPT_N to stay fast
SCRYPT_N, SCRYPT_R, SCRYPT_P = PRODUCTION_SCRYPT_N, 8, 1


class AuthError(ValueError):
    """A user-facing problem with a username or password."""


def hash_password(password: str, *, n: int | None = None) -> str:
    n = n or SCRYPT_N
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=n, r=SCRYPT_R, p=SCRYPT_P, maxmem=128 * n * SCRYPT_R * 2)
    return f"scrypt${n}${SCRYPT_R}${SCRYPT_P}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def check_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        n, r, p = int(n), int(r), int(p)
        expected = base64.b64decode(digest)
        actual = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=n, r=r, p=p,
                                maxmem=128 * n * r * 2, dklen=len(expected))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds")


class Auth:
    def __init__(self, path: str | Path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.db.execute("PRAGMA foreign_keys=ON")
            self.db.executescript(SCHEMA)
            if "language" not in {row["name"] for row in self.db.execute("PRAGMA table_info(users)")}:
                self.db.execute("ALTER TABLE users ADD COLUMN language TEXT")   # databases from before the language switch
            if "admin" not in {row["name"] for row in self.db.execute("PRAGMA table_info(users)")}:
                self.db.execute("ALTER TABLE users ADD COLUMN admin INTEGER NOT NULL DEFAULT 0")
        # A hash to compare against when the username doesn't exist, so a login takes as long either way.
        self._dummy = hash_password("not-a-real-password")

    @staticmethod
    def clean_username(username: str) -> str:
        name = (username or "").strip().lower()
        if not USERNAME.match(name):
            raise AuthError("A username is 2 to 40 characters: lowercase letters, digits, dot, dash, underscore.")
        return name

    @staticmethod
    def check_strength(password: str) -> None:
        if len(password) < MIN_PASSWORD:
            raise AuthError(f"A password needs at least {MIN_PASSWORD} characters.")

    # ---- users -------------------------------------------------------------------------------------------------

    def add_user(self, username: str, password: str, *, admin: bool = False) -> str:
        name = self.clean_username(username)
        self.check_strength(password)
        stored = hash_password(password)
        try:
            with self.lock:
                self.db.execute("INSERT INTO users(username, password_hash, created_at, admin) VALUES (?,?,?,?)",
                                (name, stored, _iso(datetime.now(UTC)), int(admin)))
        except sqlite3.IntegrityError:
            raise AuthError(f"User {name} already exists.") from None
        return name

    def _require(self, username: str) -> str:
        name = self.clean_username(username)
        with self.lock:
            if not self.db.execute("SELECT 1 FROM users WHERE username = ?", (name,)).fetchone():
                raise AuthError(f"No such user: {name}.")
        return name

    def set_password(self, username: str, password: str) -> None:
        name = self._require(username)
        self.check_strength(password)
        with self.lock:
            self.db.execute("UPDATE users SET password_hash = ? WHERE username = ?", (hash_password(password), name))
            self.db.execute("DELETE FROM sessions WHERE username = ?", (name,))   # a new password logs everyone out

    def set_disabled(self, username: str, disabled: bool) -> None:
        name = self._require(username)
        with self.lock:
            self.db.execute("UPDATE users SET disabled = ? WHERE username = ?", (int(disabled), name))
            if disabled:
                self.db.execute("DELETE FROM sessions WHERE username = ?", (name,))

    def is_admin(self, username: str) -> bool:
        with self.lock:
            row = self.db.execute("SELECT admin FROM users WHERE username = ?", (username,)).fetchone()
        return bool(row and row["admin"])

    def set_admin(self, username: str, admin: bool) -> None:
        name = self._require(username)
        with self.lock:
            self.db.execute("UPDATE users SET admin = ? WHERE username = ?", (int(admin), name))

    def language(self, username: str) -> str | None:
        """The board language this user picked, if any."""
        with self.lock:
            row = self.db.execute("SELECT language FROM users WHERE username = ?", (username,)).fetchone()
        return row["language"] if row else None

    def set_language(self, username: str, language: str) -> None:
        with self.lock:
            self.db.execute("UPDATE users SET language = ? WHERE username = ?", (language, username))

    def users(self) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT username, disabled, admin, created_at FROM users ORDER BY username").fetchall()
        return [dict(row) for row in rows]

    def verify(self, username: str, password: str) -> str | None:
        """The username when the password is right and the account is enabled, else None."""
        name = (username or "").strip().lower()
        with self.lock:
            row = self.db.execute("SELECT password_hash, disabled FROM users WHERE username = ?", (name,)).fetchone()
        stored = row["password_hash"] if row else self._dummy
        ok = check_password(password or "", stored)
        return name if ok and row and not row["disabled"] else None

    # ---- sessions ----------------------------------------------------------------------------------------------

    @staticmethod
    def _digest(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def create_session(self, username: str, *, hours: float) -> str:
        token = secrets.token_urlsafe(32)
        with self.lock:
            self.db.execute("DELETE FROM sessions WHERE expires_at < ?", (_iso(datetime.now(UTC)),))
            self.db.execute("INSERT INTO sessions(token_hash, username, expires_at) VALUES (?,?,?)",
                            (self._digest(token), username, _iso(datetime.now(UTC) + timedelta(hours=hours))))
        return token

    def session_user(self, token: str | None) -> str | None:
        if not token:
            return None
        with self.lock:
            row = self.db.execute(
                "SELECT s.username FROM sessions s JOIN users u ON u.username = s.username "
                "WHERE s.token_hash = ? AND s.expires_at >= ? AND u.disabled = 0",
                (self._digest(token), _iso(datetime.now(UTC)))).fetchone()
        return row["username"] if row else None

    def end_session(self, token: str | None) -> None:
        if token:
            with self.lock:
                self.db.execute("DELETE FROM sessions WHERE token_hash = ?", (self._digest(token),))

    def close(self) -> None:
        with self.lock:
            self.db.close()


class LoginThrottle:
    """Slows password guessing: a few failures per client and username within a window, then a wait."""

    def __init__(self, *, failures: int = 5, window: float = 300.0, clock=time.monotonic):
        self.failures, self.window, self.clock = failures, window, clock
        self._seen: dict[tuple[str, str], list[float]] = {}

    def _recent(self, key: tuple[str, str]) -> list[float]:
        cutoff = self.clock() - self.window
        recent = [t for t in self._seen.get(key, []) if t > cutoff]
        if recent:
            self._seen[key] = recent
        else:
            self._seen.pop(key, None)
        return recent

    def blocked(self, client: str, username: str) -> bool:
        return len(self._recent((client, username.lower()))) >= self.failures

    def failed(self, client: str, username: str) -> None:
        key = (client, username.lower())
        self._seen[key] = [*self._recent(key), self.clock()]
        if len(self._seen) > 5000:
            self._seen.clear()

    def succeeded(self, client: str, username: str) -> None:
        self._seen.pop((client, username.lower()), None)
