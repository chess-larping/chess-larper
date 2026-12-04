"""Optional accounts: a name and password, so your progress (puzzle rating, opening practice, settings, chess.com
username) follows you to any device. The Groq key is never part of it: it stays in each browser.

Stored in data/accounts.json: passwords as salted PBKDF2 hashes, sessions as hashes of random tokens (the token itself
only lives in the visitor's cookie)."""
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time

import kv  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(kv.data_dir(HERE), "accounts.json")
NAME = re.compile(r"^[A-Za-z0-9_-]{3,24}$")
MAX_STATE = 600_000            # bytes of saved progress per account
SESSION_DAYS = 365
LOCK = threading.Lock()
_attempts = {}                 # ip -> [times of failed logins], to slow down password guessing


NO_STORAGE = ("Accounts aren't set up on this site yet: its database isn't connected. "
              "(Owner: connect Upstash Redis under Storage in Vercel, then redeploy.)")


def _load():
    if os.environ.get("VERCEL") and not kv.enabled():
        raise ValueError(NO_STORAGE)   # /tmp is wiped and not shared between servers: an account there would vanish
    if kv.enabled():
        return kv.get_json("accounts") or {"users": {}, "sessions": {}}
    try:
        with open(FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"users": {}, "sessions": {}}


def _save(db):
    if kv.enabled():
        kv.set_json("accounts", db)
        return
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(db, f)
    os.replace(tmp, FILE)


def _hash(pw, salt):
    return hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt), 200_000).hex()


def _token_id(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _new_session(db, name):
    token = secrets.token_urlsafe(32)
    db["sessions"][_token_id(token)] = {"user": name, "t": time.time()}
    # forget sessions older than a year
    old = time.time() - SESSION_DAYS * 86400
    db["sessions"] = {k: s for k, s in db["sessions"].items() if s["t"] > old}
    return token


def _throttle(ip):
    now = time.time()
    recent = [t for t in _attempts.get(ip, []) if now - t < 600]
    _attempts[ip] = recent
    if len(recent) >= 10:
        raise ValueError("Too many attempts. Wait a few minutes and try again.")


def register(name, password):
    name, password = str(name or "").strip(), str(password or "")
    if not NAME.match(name):
        raise ValueError("Pick a name of 3 to 24 letters, digits, _ or -.")
    if len(password) < 6:
        raise ValueError("Use a password of at least 6 characters.")
    with LOCK:
        db = _load()
        if name.lower() in db["users"]:
            raise ValueError("That name is taken.")
        salt = secrets.token_hex(16)
        db["users"][name.lower()] = {"name": name, "salt": salt, "hash": _hash(password, salt), "created": time.time(), "state": None, "state_t": 0}
        token = _new_session(db, name.lower())
        _save(db)
    return token, public(db["users"][name.lower()])


def login(name, password, ip):
    _throttle(ip)
    with LOCK:
        db = _load()
        u = db["users"].get(str(name or "").strip().lower())
        if not u or not hmac.compare_digest(_hash(str(password or ""), u["salt"]), u["hash"]):
            _attempts.setdefault(ip, []).append(time.time())
            raise ValueError("Wrong name or password.")
        token = _new_session(db, u["name"].lower())
        _save(db)
    return token, public(u)


def logout(token):
    if not token:
        return
    with LOCK:
        db = _load()
        db["sessions"].pop(_token_id(token), None)
        _save(db)


def who(token):
    """The account behind a session cookie, or None."""
    if not token:
        return None
    db = _load()
    s = db["sessions"].get(_token_id(token))
    return db["users"].get(s["user"]) if s else None


def save_state(token, state, t):
    raw = json.dumps(state)
    if len(raw) > MAX_STATE:
        raise ValueError("Too much data to save.")
    with LOCK:
        db = _load()
        s = db["sessions"].get(_token_id(token or ""))
        if not s:
            raise ValueError("Not signed in.")
        u = db["users"][s["user"]]
        u["state"], u["state_t"] = state, float(t or time.time())
        _save(db)
    return {"saved": u["state_t"]}


def public(u):
    return {"name": u["name"], "state": u.get("state"), "state_t": u.get("state_t", 0)}
