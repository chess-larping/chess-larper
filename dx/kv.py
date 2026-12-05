"""Storage for a hosted copy without a disk of its own (Vercel): a Redis database.

Works with Vercel's Upstash integration (KV_REST_API_URL + KV_REST_API_TOKEN, or UPSTASH_REDIS_REST_URL + _TOKEN,
also with a custom prefix such as STORAGE_KV_REST_API_URL), and with a plain Redis connection string
(REDIS_URL / KV_URL, redis:// or rediss://, as the "Redis" marketplace database sets). Without any of them
everything stays in files under the data folder."""
import json
import os
import urllib.error
import urllib.request


def _find(*suffixes):
    """The first environment variable whose name is one of these or ends with _<one of these> (Vercel prefixes)."""
    for s in suffixes:
        if os.environ.get(s):
            return os.environ[s]
    for k, v in sorted(os.environ.items()):
        if v and any(k.endswith("_" + s) for s in suffixes):
            return v
    return ""


URL = _find("KV_REST_API_URL", "UPSTASH_REDIS_REST_URL", "REDIS_REST_URL").rstrip("/")
TOKEN = _find("KV_REST_API_TOKEN", "UPSTASH_REDIS_REST_TOKEN", "REDIS_REST_TOKEN")
REDIS_URL = "" if (URL and TOKEN) else _find("REDIS_URL", "KV_URL")
_client = None


def enabled():
    return bool((URL and TOKEN) or REDIS_URL.startswith(("redis://", "rediss://")))


def kind():
    if URL and TOKEN:
        return "redis-rest"
    if enabled():
        return "redis"
    return "files"


def data_dir(here):
    """Where files go: DX_DATA if set, /tmp on a read-only host, the data folder otherwise."""
    d = os.environ.get("DX_DATA")
    if d:
        return d
    if os.environ.get("VERCEL"):
        return "/tmp/dx-data"
    return os.path.join(here, "data")


def _redis():
    global _client
    if _client is None:
        import redis
        _client = redis.Redis.from_url(REDIS_URL, decode_responses=True, socket_timeout=15)
    return _client


def cmd(*args):
    if not (URL and TOKEN):
        return _redis().execute_command(*[str(a) for a in args])
    body = json.dumps([str(a) for a in args]).encode("utf-8")
    req = urllib.request.Request(URL, data=body, method="POST",
                                 headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            out = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"storage answered HTTP {e.code}")
    if out.get("error"):
        raise RuntimeError(f"storage: {out['error']}")
    return out.get("result")


def check():
    """'ok', or why the storage can't be used."""
    if not enabled():
        return "not connected"
    try:
        cmd("SET", "dx:ping", "1")
        return "ok" if cmd("GET", "dx:ping") == "1" else "no answer"
    except Exception as e:
        return f"{type(e).__name__}: {e}"


def get_json(key):
    v = cmd("GET", key)
    return json.loads(v) if v else None


def get_many_json(keys, chunk=10):   # reviews are big: small batches stay under the storage's size limits
    """Many keys in a few round trips (MGET) instead of one each."""
    out = []
    keys = list(keys)
    for i in range(0, len(keys), chunk):
        for v in cmd("MGET", *keys[i:i + chunk]) or []:
            out.append(json.loads(v) if v else None)
    return out


def set_json(key, value):
    cmd("SET", key, json.dumps(value))


def delete(key):
    cmd("DEL", key)


def add(set_key, member):
    cmd("SADD", set_key, member)


def members(set_key):
    return cmd("SMEMBERS", set_key) or []
