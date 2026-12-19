"""Accounts, sessions, CSRF protection and login throttling."""

import functools
import hmac
import os
import re
import secrets
import threading
import time

from flask import g, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

import config
import db

# Plain names ("saanthosh") or email addresses ("name@college.edu").
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.+@-]{3,80}$")

_failures = {}
_failures_lock = threading.Lock()


class AuthError(ValueError):
    """Invalid account data (returned as HTTP 400)."""


def load_secret_key():
    """Persist a random secret key so sessions survive restarts."""
    env_key = os.getenv("SECRET_KEY")
    if env_key:
        return env_key
    os.makedirs(config.DATA_DIR, exist_ok=True)
    if os.path.exists(config.SECRET_KEY_FILE):
        with open(config.SECRET_KEY_FILE, "r", encoding="utf-8") as fh:
            key = fh.read().strip()
            if key:
                return key
    key = secrets.token_hex(32)
    with open(config.SECRET_KEY_FILE, "w", encoding="utf-8") as fh:
        fh.write(key)
    return key


# ------------------------------------------------------------- accounts

def validate_username(username):
    username = (username or "").strip()
    if not USERNAME_RE.match(username):
        raise AuthError(
            "Username must be 3-80 characters with no spaces: letters, numbers, "
            "or . _ - @ + (an email address works)."
        )
    return username


def validate_password(password):
    password = password or ""
    if len(password) < config.MIN_PASSWORD_LENGTH:
        raise AuthError(
            f"Password must be at least {config.MIN_PASSWORD_LENGTH} characters."
        )
    if len(password) > 200:
        raise AuthError("Password is too long.")
    return password


def create_user(username, display_name, password, role="teacher"):
    username = validate_username(username)
    password = validate_password(password)
    display_name = (display_name or "").strip()[:80] or username
    if role not in {"admin", "teacher"}:
        raise AuthError("Role must be admin or teacher.")
    if db.query_one("SELECT id FROM users WHERE username = ?", (username,)):
        raise AuthError("That username is already taken.")
    return db.execute(
        "INSERT INTO users (username, display_name, password_hash, role, active, created_at) "
        "VALUES (?, ?, ?, ?, 1, ?)",
        (username, display_name, generate_password_hash(password), role, db.now()),
    )


def set_password(user_id, password):
    password = validate_password(password)
    db.execute(
        "UPDATE users SET password_hash = ? WHERE id = ?",
        (generate_password_hash(password), user_id),
    )


def public_user(user):
    if not user:
        return None
    return {
        "id": user["id"],
        "username": user["username"],
        "display_name": user["display_name"],
        "role": user["role"],
        "active": bool(user["active"]),
        "created_at": user["created_at"],
    }


def user_count():
    return db.query_one("SELECT COUNT(*) AS n FROM users")["n"]


# ------------------------------------------------------- login throttle

def _throttle_key(username):
    return f"{(username or '').lower()}|{request.remote_addr}"


def is_locked(username):
    key = _throttle_key(username)
    with _failures_lock:
        failures = [t for t in _failures.get(key, []) if time.time() - t < config.LOGIN_LOCK_MINUTES * 60]
        _failures[key] = failures
        return len(failures) >= config.LOGIN_MAX_FAILURES


def record_failure(username):
    key = _throttle_key(username)
    with _failures_lock:
        _failures.setdefault(key, []).append(time.time())


def clear_failures(username):
    with _failures_lock:
        _failures.pop(_throttle_key(username), None)


def reset_throttle():
    with _failures_lock:
        _failures.clear()


def authenticate(username, password):
    """Return the user row for valid, active credentials, else None."""
    user = db.query_one("SELECT * FROM users WHERE username = ?", ((username or "").strip(),))
    if user is None:
        # Same work as a real check, so timing doesn't reveal usernames.
        check_password_hash(generate_password_hash("x"), password or "")
        return None
    if not user["active"] or not check_password_hash(user["password_hash"], password or ""):
        return None
    return user


# ------------------------------------------------------------- sessions

def login_session(user):
    session.clear()
    session.permanent = True
    session["user_id"] = user["id"]
    session["csrf"] = secrets.token_urlsafe(32)


def logout_session():
    session.clear()


def current_user():
    if "user" in g:
        return g.user
    user_id = session.get("user_id")
    user = None
    if user_id is not None:
        user = db.query_one("SELECT * FROM users WHERE id = ? AND active = 1", (user_id,))
        if user is None:
            session.clear()
    g.user = user
    return user


def csrf_token():
    return session.get("csrf")


def csrf_ok():
    expected = session.get("csrf")
    supplied = request.headers.get("X-CSRF-Token", "")
    return bool(expected) and hmac.compare_digest(expected, supplied)


def _deny(message, status):
    return jsonify({"success": False, "error": message}), status


def login_required(view):
    @functools.wraps(view)
    def wrapper(*args, **kwargs):
        if current_user() is None:
            return _deny("Please sign in.", 401)
        if request.method not in {"GET", "HEAD", "OPTIONS"} and not csrf_ok():
            return _deny("Your session expired. Please reload the page.", 403)
        return view(*args, **kwargs)

    return wrapper


def admin_required(view):
    @functools.wraps(view)
    @login_required
    def wrapper(*args, **kwargs):
        if current_user()["role"] != "admin":
            return _deny("Only an administrator can do that.", 403)
        return view(*args, **kwargs)

    return wrapper
