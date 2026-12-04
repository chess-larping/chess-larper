"""Optional accounts: a name and password, so your progress (puzzle rating, opening practice, settings, chess.com
username) follows you to any device. The Groq key is never part of it: it stays in each browser.

Stored in data/accounts.json on a PC, or one Redis key per account and per sign-in on the website: passwords as salted PBKDF2 hashes, sessions as hashes of random tokens (the token itself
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


# Storage. On the website (Redis) every account is its own key "user:<name>" and every sign-in its own key
# "session:<id>" that expires by itself, so two requests at once can never undo each other's changes (they used to share
# one "accounts" key, and a sign-in or progress save could write back an old copy without a newer account).
# On a PC it's one file, guarded by LOCK (one server process).

def _check_storage():
    if os.environ.get("VERCEL") and not kv.enabled():
        raise ValueError(NO_STORAGE)   # /tmp is wiped and not shared between servers: an account there would vanish


def _load():
    try:
        with open(FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"users": {}, "sessions": {}}


def _save(db):
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(db, f)
    os.replace(tmp, FILE)


def _legacy():
    """The old shared "accounts" key on the website, read once to move accounts out of it."""
    return kv.get_json("accounts") or {"users": {}, "sessions": {}}


def get_user(key):
    _check_storage()
    if not kv.enabled():
        return _load()["users"].get(key)
    u = kv.get_json(f"user:{key}")
    if u is None:
        u = _legacy()["users"].get(key)
        if u:
            kv.cmd("SET", f"user:{key}", json.dumps(u), "NX")   # move it out; NX keeps a newer copy if one appeared
            u = kv.get_json(f"user:{key}")
    return u


def put_user(u, new=False):
    """Save an account. With new=True it fails (returns False) if the name is taken."""
    _check_storage()
    key = u["name"].lower()
    if kv.enabled():
        if new and (get_user(key) is not None):
            return False
        return kv.cmd("SET", f"user:{key}", json.dumps(u), *(["NX"] if new else [])) is not None
    with LOCK:
        db = _load()
        if new and key in db["users"]:
            return False
        db["users"][key] = u
        _save(db)
    return True


def _get_session(tid):
    if kv.enabled():
        s = kv.get_json(f"session:{tid}")
        if s is None:
            s = _legacy()["sessions"].get(tid)
            if s and s["t"] > time.time() - SESSION_DAYS * 86400:
                _put_session(tid, s)
            else:
                s = None
        return s
    return _load()["sessions"].get(tid)


def _put_session(tid, s):
    if kv.enabled():
        left = int(s["t"] + SESSION_DAYS * 86400 - time.time())
        kv.cmd("SET", f"session:{tid}", json.dumps(s), "EX", max(left, 60))
        return
    with LOCK:
        db = _load()
        db["sessions"][tid] = s
        old = time.time() - SESSION_DAYS * 86400   # forget sessions older than a year
        db["sessions"] = {k: v for k, v in db["sessions"].items() if v["t"] > old}
        _save(db)


def _drop_session(tid):
    if kv.enabled():
        kv.delete(f"session:{tid}")
        legacy = _legacy()
        if tid in legacy["sessions"]:   # don't let an old copy bring it back
            legacy["sessions"].pop(tid)
            kv.set_json("accounts", legacy)
        return
    with LOCK:
        db = _load()
        db["sessions"].pop(tid, None)
        _save(db)


def _hash(pw, salt):
    return hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt), 200_000).hex()


def _token_id(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _new_session(name):
    token = secrets.token_urlsafe(32)
    _put_session(_token_id(token), {"user": name, "t": time.time()})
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
    salt = secrets.token_hex(16)
    u = {"name": name, "salt": salt, "hash": _hash(password, salt), "created": time.time(), "state": None, "state_t": 0}
    if not put_user(u, new=True):
        raise ValueError("That name is taken.")
    return _new_session(name.lower()), public(u)


def login(name, password, ip):
    _throttle(ip)
    u = get_user(str(name or "").strip().lower())
    if not u or not hmac.compare_digest(_hash(str(password or ""), u["salt"]), u["hash"]):
        _attempts.setdefault(ip, []).append(time.time())
        raise ValueError("Wrong name or password.")
    return _new_session(u["name"].lower()), public(u)


def logout(token):
    if token:
        _check_storage()
        _drop_session(_token_id(token))


def who(token):
    """The account behind a session cookie, or None."""
    if not token:
        return None
    _check_storage()
    s = _get_session(_token_id(token))
    return get_user(s["user"]) if s else None


def save_state(token, state, t, base=None):
    raw = json.dumps(state)
    if len(raw) > MAX_STATE:
        raise ValueError("Too much data to save.")
    u = who(token or "")
    if not u:
        raise ValueError("Not signed in.")
    # base: the account copy this device last merged. If another device saved since, don't overwrite its progress:
    # hand the newer copy back so this device merges both and saves again.
    if base is not None and u.get("state") and float(u.get("state_t") or 0) > float(base) + 0.5:
        return {"conflict": True, "user": public(u)}
    # Only this account's own key is written, so nothing else can be lost.
    u["state"], u["state_t"] = state, float(t or time.time())
    put_user(u)
    return {"saved": u["state_t"]}


def public(u):
    return {"name": u["name"], "state": u.get("state"), "state_t": u.get("state_t", 0)}
