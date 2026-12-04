"""Games from chess.com's public API (no login, no key): https://api.chess.com/pub/player/<name>/games/archives

Months that are over are saved under trainer/data/chesscom/<user>/ and never fetched again.
The current month is fetched again after a few minutes, so new games show up."""
import io
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request

import chess.pgn

HERE = os.path.dirname(os.path.abspath(__file__))
import kv  # noqa: E402
CACHE = os.path.join(kv.data_dir(HERE), "chesscom")
API = "https://api.chess.com/pub/player"
UA = {"User-Agent": "double-exclam-trainer (personal chess study tool)"}
FRESH = 300  # seconds before the current month is fetched again


class ChessComError(ValueError):
    pass


def fetch(url):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise ChessComError("chess.com has no player with that username.")
        if e.code == 429:
            raise ChessComError("chess.com asked us to slow down. Try again in a minute.")
        raise ChessComError(f"chess.com answered HTTP {e.code}.")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ChessComError(f"Could not reach chess.com ({getattr(e, 'reason', e)}).")


def clean_user(user):
    user = (user or "").strip().lower()
    if not user:
        raise ChessComError("Enter your chess.com username on My Games first.")
    if not re.fullmatch(r"[a-z0-9_-]{2,40}", user):
        raise ChessComError("That does not look like a chess.com username.")
    return user


def month_games(user, url, fresh=False):
    """One monthly archive, from the cache when it can be (fresh: ask chess.com again)."""
    ym = "-".join(url.rstrip("/").split("/")[-2:])
    folder = os.path.join(CACHE, user)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, ym + ".json")
    current = ym == time.strftime("%Y-%m", time.gmtime())
    if not fresh and os.path.exists(path) and (not current or time.time() - os.path.getmtime(path) < FRESH):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            pass   # half-written or locked by another request: fetch it again
    games = fetch(url).get("games", [])
    write_json(path, games)
    return games


def write_json(path, data):
    """Write to a temporary file and swap it in, so a request reading at the same moment never sees half a file.
    Windows refuses the swap while another request has the file open: retry briefly, then give up (it's only a cache)."""
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    for _ in range(20):
        try:
            os.replace(tmp, path)
            return True
        except PermissionError:
            time.sleep(0.05)
    try:
        os.remove(tmp)
    except OSError:
        pass
    return False


def opening(eco_url, pgn_moves):
    """The opening's name and how many plies of it the game followed, read from chess.com's ECOUrl.
    The URL ends with the named line, for example Scotch-Game-3...exd4-4.Nxd4-Nxd4-5.Qxd4."""
    slug = (eco_url or "").rstrip("/").split("/")[-1]
    if not slug:
        return None, 0
    slug = re.sub(r"([A-Za-z])\.\.\.(\d)", r"\1-\2", slug)  # "Scotch-Game...4.Nxd4" -> "Scotch-Game-4.Nxd4"
    if slug.lower() == "undefined":
        return None, 0
    parts = slug.split("-")
    name, plies, ply = [], 0, None
    for p in parts:
        m = re.match(r"^(\d+)\.(\.\.)?(.*)$", p)
        if m:
            ply = (int(m.group(1)) - 1) * 2 + (2 if m.group(2) else 1)
            plies = ply
        elif ply is not None and re.match(r"^[KQRBNa-hO][\w=+#]*$", p):
            ply += 1
            plies = ply
        elif ply is None:
            name.append(p)
    text = " ".join(name).replace(" s ", "'s ")
    return text or None, min(plies, pgn_moves)


def summary(g, user):
    """The facts the games list needs, from one chess.com game record."""
    if g.get("rules") != "chess" or "pgn" not in g:
        return None
    white, black = g["white"], g["black"]
    you_white = white["username"].lower() == user
    you, them = (white, black) if you_white else (black, white)
    res = you["result"]
    outcome = "win" if res == "win" else "draw" if res in ("agreed", "repetition", "stalemate", "insufficient", "50move", "timevsinsufficient") else "loss"
    pgn = g["pgn"]
    numbers = [int(n) for n in re.findall(r"(?:^|\s)(\d+)\.\s", pgn.split("\n\n", 1)[-1])]  # not clock times like 0:02:59.9
    moves = max(numbers, default=0)
    name, book = opening(g.get("eco"), moves * 2)
    return {
        "id": g["url"].rstrip("/").split("/")[-1], "url": g["url"], "end": g.get("end_time", 0),
        "time_class": g.get("time_class"), "time_control": g.get("time_control"), "rated": g.get("rated", False),
        "white": white["username"], "black": black["username"], "white_elo": white.get("rating"), "black_elo": black.get("rating"),
        "you_white": you_white, "you_elo": you.get("rating"), "opp": them["username"], "opp_elo": them.get("rating"),
        "outcome": outcome, "how": res if outcome != "win" else them["result"], "opening": name, "book_plies": book,
        "moves": moves, "pgn": pgn,
    }


_archives = {}  # user -> (fetched at, monthly archive URLs)


def recent(user, limit=60, time_class=None, fresh=False):
    """The newest games first, across as many monthly archives as it takes.
    fresh: skip the cache for the list of months and the two newest months (the Refresh button)."""
    user = clean_user(user)
    hit = _archives.get(user)
    if hit and not fresh and time.time() - hit[0] < FRESH:
        archives = hit[1]
    else:
        archives = fetch(f"{API}/{user}/games/archives").get("archives", [])
        _archives[user] = (time.time(), archives)
    out = []
    for k, url in enumerate(reversed(archives)):
        for g in reversed(month_games(user, url, fresh and k < 2)):
            s = summary(g, user)
            if s and (not time_class or s["time_class"] == time_class):
                out.append(s)
        if len(out) >= limit:
            break
    return out[:limit]


def ratings(user):
    """Current and best ratings per time control."""
    stats = fetch(f"{API}/{clean_user(user)}/stats")
    out = {}
    for key, v in stats.items():
        if key.startswith("chess_") and isinstance(v, dict) and "last" in v:
            out[key[6:]] = {"now": v["last"].get("rating"), "best": (v.get("best") or {}).get("rating"), "record": v.get("record")}
    return out


def read_pgn(pgn):
    return chess.pgn.read_game(io.StringIO(pgn))
