"""Phase 2: Multi-admin RBAC service with salted scrypt hashing & login rate limiting."""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timedelta
import hashlib
import hmac
import secrets
import sqlite3
import threading
import time
from typing import Any


RBAC_ROLES = ("super_admin", "operator", "auditor")
ROLE_PERMISSIONS = {
    "super_admin": {
        "read": True,
        "write": True,
        "manage_rbac": True,
        "manage_license": True,
    },
    "operator": {
        "read": True,
        "write": True,
        "manage_rbac": False,
        "manage_license": False,
    },
    "auditor": {
        "read": True,
        "write": False,
        "manage_rbac": False,
        "manage_license": False,
    },
}


class RateLimitError(RuntimeError):
    def __init__(self, retry_after_seconds: int):
        self.retry_after_seconds = retry_after_seconds
        super().__init__(f"too_many_failed_attempts_retry_after_{retry_after_seconds}s")


class AdminRbacService:
    """Manages individual administrator accounts, roles, sessions, and login throttling."""

    def __init__(
        self,
        db_path: str,
        *,
        max_failures: int = 5,
        window_seconds: int = 300,
        lockout_seconds: int = 900,
        session_ttl_hours: int = 12,
    ):
        self.db_path = str(db_path)
        self.max_failures = max(2, int(max_failures))
        self.window_seconds = max(30, int(window_seconds))
        self.lockout_seconds = max(30, int(lockout_seconds))
        self.session_ttl_hours = max(1, int(session_ttl_hours))
        self._lock = threading.Lock()
        self._failures: dict[str, list[float]] = {}
        self._locked_until: dict[str, float] = {}
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        from pathlib import Path
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS admin_accounts (
                    id TEXT PRIMARY KEY,
                    username TEXT NOT NULL UNIQUE,
                    display_name TEXT NOT NULL,
                    role TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_login_at TEXT DEFAULT ''
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS admin_sessions (
                    token TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    username TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    role TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    @staticmethod
    def hash_password(password: str) -> str:
        if len(str(password or "")) < 8:
            raise ValueError("password_too_short_min_8")
        salt = secrets.token_bytes(16)
        digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
        return f"scrypt${salt.hex()}${digest.hex()}"

    @staticmethod
    def verify_password(password: str, stored_hash: str) -> bool:
        try:
            scheme, salt_hex, digest_hex = str(stored_hash).split("$", 2)
            if scheme != "scrypt":
                return False
            salt = bytes.fromhex(salt_hex)
            expected = bytes.fromhex(digest_hex)
        except (ValueError, TypeError):
            return False
        actual = hashlib.scrypt(str(password or "").encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
        return hmac.compare_digest(actual, expected)

    @staticmethod
    def _serialize_account(row: sqlite3.Row) -> dict[str, Any]:
        role = row["role"] if row["role"] in RBAC_ROLES else "auditor"
        return {
            "id": row["id"],
            "username": row["username"],
            "display_name": row["display_name"],
            "role": role,
            "permissions": ROLE_PERMISSIONS[role],
            "is_active": bool(row["is_active"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "last_login_at": row["last_login_at"] or "",
        }

    def list_accounts(self) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM admin_accounts ORDER BY created_at ASC"
            ).fetchall()
        return [self._serialize_account(row) for row in rows]

    def create_account(
        self,
        *,
        username: str,
        display_name: str,
        password: str,
        role: str = "operator",
    ) -> dict[str, Any]:
        clean_user = str(username or "").strip()
        clean_name = str(display_name or "").strip() or clean_user
        if not clean_user or len(clean_user) < 2:
            raise ValueError("invalid_username")
        if role not in RBAC_ROLES:
            raise ValueError("invalid_role")

        now = datetime.now().isoformat(timespec="seconds")
        account_id = f"adm_{secrets.token_hex(6)}"
        pw_hash = self.hash_password(password)

        with self._lock, closing(self._connect()) as conn:
            existing = conn.execute(
                "SELECT id FROM admin_accounts WHERE username = ?",
                (clean_user,),
            ).fetchone()
            if existing:
                raise ValueError("username_already_exists")
            conn.execute(
                """
                INSERT INTO admin_accounts
                (id, username, display_name, role, password_hash, is_active, created_at, updated_at, last_login_at)
                VALUES (?, ?, ?, ?, ?, 1, ?, ?, '')
                """,
                (account_id, clean_user, clean_name, role, pw_hash, now, now),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM admin_accounts WHERE id = ?", (account_id,)).fetchone()
        return self._serialize_account(row)

    def update_account(
        self,
        account_id: str,
        *,
        display_name: str | None = None,
        role: str | None = None,
        is_active: bool | None = None,
        new_password: str | None = None,
    ) -> dict[str, Any]:
        with self._lock, closing(self._connect()) as conn:
            row = conn.execute("SELECT * FROM admin_accounts WHERE id = ?", (account_id,)).fetchone()
            if not row:
                raise KeyError("account_not_found")

            next_name = str(display_name).strip() if display_name is not None and str(display_name).strip() else row["display_name"]
            next_role = role if role is not None else row["role"]
            if next_role not in RBAC_ROLES:
                raise ValueError("invalid_role")
            next_active = int(bool(is_active)) if is_active is not None else int(row["is_active"])
            next_hash = self.hash_password(new_password) if new_password else row["password_hash"]
            now = datetime.now().isoformat(timespec="seconds")

            conn.execute(
                """
                UPDATE admin_accounts
                SET display_name = ?, role = ?, is_active = ?, password_hash = ?, updated_at = ?
                WHERE id = ?
                """,
                (next_name, next_role, next_active, next_hash, now, account_id),
            )
            if not next_active or new_password:
                conn.execute("DELETE FROM admin_sessions WHERE account_id = ?", (account_id,))
            else:
                conn.execute(
                    "UPDATE admin_sessions SET display_name = ?, role = ? WHERE account_id = ?",
                    (next_name, next_role, account_id),
                )
            conn.commit()
            updated = conn.execute("SELECT * FROM admin_accounts WHERE id = ?", (account_id,)).fetchone()
        return self._serialize_account(updated)

    def _prune_throttle_maps_locked(self, now: float) -> None:
        if len(self._locked_until) > 512:
            self._locked_until = {k: v for k, v in self._locked_until.items() if v > now}
        if len(self._failures) > 512:
            self._failures = {
                k: [ts for ts in vals if now - ts <= self.window_seconds]
                for k, vals in self._failures.items()
            }
            self._failures = {k: v for k, v in self._failures.items() if v}

    def _check_rate_limit(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            self._prune_throttle_maps_locked(now)
            locked_until = self._locked_until.get(key, 0.0)
            if locked_until > now:
                raise RateLimitError(int(locked_until - now) + 1)
            attempts = [ts for ts in self._failures.get(key, []) if now - ts <= self.window_seconds]
            if attempts:
                self._failures[key] = attempts
            else:
                self._failures.pop(key, None)

    def _record_failure(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            self._prune_throttle_maps_locked(now)
            attempts = [ts for ts in self._failures.get(key, []) if now - ts <= self.window_seconds]
            attempts.append(now)
            self._failures[key] = attempts
            if len(attempts) >= self.max_failures:
                self._locked_until[key] = now + self.lockout_seconds
                self._failures.pop(key, None)

    def _clear_failures(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)

    def authenticate(self, *, username: str, password: str, client_key: str = "local") -> dict[str, Any]:
        clean_user = str(username or "").strip()
        throttle_key = f"{client_key}:{clean_user}"
        self._check_rate_limit(throttle_key)

        with closing(self._connect()) as conn:
            row = conn.execute("SELECT * FROM admin_accounts WHERE username = ?", (clean_user,)).fetchone()

        if not row or not bool(row["is_active"]) or not self.verify_password(password, row["password_hash"]):
            self._record_failure(throttle_key)
            raise PermissionError("invalid_credentials")

        self._clear_failures(throttle_key)
        token = f"adm_sess_{secrets.token_urlsafe(32)}"
        now_dt = datetime.now()
        now_iso = now_dt.isoformat(timespec="seconds")
        expires_iso = (now_dt + timedelta(hours=self.session_ttl_hours)).isoformat(timespec="seconds")
        role = row["role"] if row["role"] in RBAC_ROLES else "auditor"

        with self._lock, closing(self._connect()) as conn:
            conn.execute(
                """
                INSERT INTO admin_sessions (token, account_id, username, display_name, role, created_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (token, row["id"], row["username"], row["display_name"], role, now_iso, expires_iso),
            )
            conn.execute(
                "UPDATE admin_accounts SET last_login_at = ? WHERE id = ?",
                (now_iso, row["id"]),
            )
            conn.commit()

        return {
            "session_token": token,
            "expires_at": expires_iso,
            "account": {
                "id": row["id"],
                "username": row["username"],
                "display_name": row["display_name"],
                "role": role,
                "permissions": ROLE_PERMISSIONS[role],
            },
        }

    def verify_session(self, token: str | None) -> dict[str, Any] | None:
        clean = str(token or "").strip()
        if not clean:
            return None
        with closing(self._connect()) as conn:
            row = conn.execute(
                """
                SELECT s.*, a.is_active
                FROM admin_sessions s
                JOIN admin_accounts a ON a.id = s.account_id
                WHERE s.token = ?
                """,
                (clean,),
            ).fetchone()
            if not row or not bool(row["is_active"]):
                return None
            try:
                expires_dt = datetime.fromisoformat(row["expires_at"])
            except ValueError:
                return None
        if expires_dt < datetime.now():
            with self._lock, closing(self._connect()) as del_conn:
                del_conn.execute("DELETE FROM admin_sessions WHERE token = ?", (clean,))
                del_conn.commit()
            return None

        role = row["role"] if row["role"] in RBAC_ROLES else "auditor"
        return {
            "account_id": row["account_id"],
            "username": row["username"],
            "display_name": row["display_name"],
            "role": role,
            "permissions": ROLE_PERMISSIONS[role],
            "expires_at": row["expires_at"],
        }

    def logout(self, token: str | None) -> None:
        clean = str(token or "").strip()
        if not clean:
            return
        with self._lock, closing(self._connect()) as conn:
            conn.execute("DELETE FROM admin_sessions WHERE token = ?", (clean,))
            conn.commit()
