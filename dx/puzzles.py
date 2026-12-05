"""Puzzles: real ones from Lichess games (its public puzzle API, no login), famous moments from classic games,
and positions from your own reviewed games where you went wrong.

Every puzzle has the same shape: `fen` is the position BEFORE the opponent's last move `setup` (it is played on the
board first, like on Lichess), then the solver plays `solution[0]`, the opponent `solution[1]`, and so on.
Lichess puzzles are cached in data/puzzles/lichess.jsonl. Run `python trainer/puzzles.py` to check the famous ones.
"""
import json
import os
import random
import threading
import time
import urllib.parse
import urllib.request

import chess

HERE = os.path.dirname(os.path.abspath(__file__))
import chesscom  # noqa: E402
import kv  # noqa: E402
DIR = os.path.join(kv.data_dir(HERE), "puzzles")
SEED = os.path.join(HERE, "data", "puzzles")   # puzzles shipped with the site (read-only on a host)
POOL_FILE = os.path.join(DIR, "lichess.jsonl")
UA = "double-exclam-trainer (personal chess study tool)"

# Anonymous Lichess batches are rated around 1500 shifted by the difficulty: these are the ranges they came back with.
DIFFICULTY = [(900, "easiest"), (1250, "easier"), (1650, "normal"), (1900, "harder"), (9999, "hardest")]


# ---------------------------------------------------------------- famous games (validated by running this file)
FAMOUS = [
    {"id": "opera", "white": "Paul Morphy", "black": "Duke Karl of Brunswick and Count Isouard", "year": 1858, "event": "Paris, the Opera Game",
     "moves": "e4 e5 Nf3 d6 d4 Bg4 dxe5 Bxf3 Qxf3 dxe5 Bc4 Nf6 Qb3 Qe7 Nc3 c6 Bg5 b5 Nxb5 cxb5 Bxb5+ Nbd7 O-O-O Rd8 Rxd7 Rxd7 Rd1 Qe6 Bxd7+ Nxd7",
     "solution": "Qb8+ Nxb8 Rd8#", "rating": 1250,
     "story": "Paul Morphy played this game in a box at the Paris opera house in 1858, during a performance, against the Duke of Brunswick "
              "and Count Isouard, who consulted each other. It is known as the Opera Game."},
    {"id": "reti", "white": "Richard Réti", "black": "Savielly Tartakower", "year": 1910, "event": "Vienna",
     "moves": "e4 c6 d4 d5 Nc3 dxe4 Nxe4 Nf6 Qd3 e5 dxe5 Qa5+ Bd2 Qxe5 O-O-O Nxe4",
     "solution": "Qd8+ Kxd8 Bg5+ Kc7 Bd8#", "rating": 1500,
     "story": "Richard Réti beat Savielly Tartakower with this queen sacrifice in Vienna in 1910. The whole game lasted eleven moves."},
    {"id": "immortal", "white": "Adolf Anderssen", "black": "Lionel Kieseritzky", "year": 1851, "event": "London, the Immortal Game",
     "moves": "e4 e5 f4 exf4 Bc4 Qh4+ Kf1 b5 Bxb5 Nf6 Nf3 Qh6 d3 Nh5 Nh4 Qg5 Nf5 c6 g4 Nf6 Rg1 cxb5 h4 Qg6 h5 Qg5 Qf3 Ng8 Bxf4 Qf6 "
              "Nc3 Bc5 Nd5 Qxb2 Bd6 Bxg1 e5 Qxa1+ Ke2 Na6",
     "solution": "Nxg7+ Kd8 Qf6+ Nxf6 Be7#", "rating": 1800,
     "story": "Adolf Anderssen played this casual game against Lionel Kieseritzky in London in 1851. He gave away both rooks, a bishop and "
              "finally his queen, and it became known as the Immortal Game."},
    {"id": "evergreen", "white": "Adolf Anderssen", "black": "Jean Dufresne", "year": 1852, "event": "Berlin, the Evergreen Game",
     "moves": "e4 e5 Nf3 Nc6 Bc4 Bc5 b4 Bxb4 c3 Ba5 d4 exd4 O-O d3 Qb3 Qf6 e5 Qg6 Re1 Nge7 Ba3 b5 Qxb5 Rb8 Qa4 Bb6 Nbd2 Bb7 "
              "Ne4 Qf5 Bxd3 Qh5 Nf6+ gxf6 exf6 Rg8 Rad1 Qxf3",
     "solution": "Rxe7+ Nxe7 Qxd7+ Kxd7 Bf5+ Ke8 Bd7+ Kf8 Bxe7#", "rating": 1950,
     "story": "Adolf Anderssen beat Jean Dufresne in Berlin in 1852. Wilhelm Steinitz later called it the evergreen in Anderssen's laurel "
              "wreath, and the name stuck."},
    {"id": "lasker", "white": "Edward Lasker", "black": "George Thomas", "year": 1912, "event": "London",
     "moves": "d4 e6 Nf3 f5 Nc3 Nf6 Bg5 Be7 Bxf6 Bxf6 e4 fxe4 Nxe4 b6 Ne5 O-O Bd3 Bb7 Qh5 Qe7",
     "solution": "Qxh7+ Kxh7 Nxf6+ Kh6 Neg4+ Kg5 h4+ Kf4 g3+ Kf3 Be2+ Kg2 Rh2+ Kg1 Kd2#", "rating": 1850,
     "story": "Edward Lasker played this against George Thomas in London in 1912. After the queen sacrifice Black's king is chased all "
              "the way to g1, and a quiet king move gives mate."},
    {"id": "fischer", "white": "Donald Byrne", "black": "Bobby Fischer", "year": 1956, "event": "New York, the Game of the Century",
     "moves": "Nf3 Nf6 c4 g6 Nc3 Bg7 d4 O-O Bf4 d5 Qb3 dxc4 Qxc4 c6 e4 Nbd7 Rd1 Nb6 Qc5 Bg4 Bg5 Na4 Qa3 Nxc3 bxc3 Nxe4 Bxe7 Qb6 "
              "Bc4 Nxc3 Bc5 Rfe8+ Kf1",
     "solution": "Be6", "rating": 2200,
     "story": "Bobby Fischer was 13 when he played this against Donald Byrne in New York in 1956. He let his queen go to start a winning "
              "attack, and the game became known as the Game of the Century."},
    {"id": "marshall", "white": "Stepan Levitsky", "black": "Frank Marshall", "year": 1912, "event": "Breslau",
     "moves": "d4 e6 e4 d5 Nc3 c5 Nf3 Nc6 exd5 exd5 Be2 Nf6 O-O Be7 Bg5 O-O dxc5 Be6 Nd4 Bxc5 Nxe6 fxe6 Bg4 Qd6 Bh3 Rae8 Qd2 Bb4 "
              "Bxf6 Rxf6 Rad1 Qc5 Qe2 Bxc3 bxc3 Qxc3 Rxd5 Nd4 Qh5 Ref8 Re5 Rh6 Qg5 Rxh3 Rc5",
     "solution": "Qg3", "rating": 2000,
     "story": "Frank Marshall played this against Stepan Levitsky in Breslau in 1912. The story goes that the spectators were so "
              "excited that they showered the board with gold coins."},
]


def _from_moves(sans):
    b = chess.Board()
    for s in sans:
        b.push_san(s)
    return b


def famous_puzzles():
    out = []
    for f in FAMOUS:
        try:
            b = _from_moves(f["moves"].split())
            setup = b.pop()
            fen, setup_san = b.fen(), b.san(setup)
            b.push(setup)
            sol = []
            for s in f["solution"].split():
                m = b.parse_san(s)
                sol.append(m.uci())
                b.push(m)
        except ValueError:
            continue  # a bad line never reaches the page; `python puzzles.py` reports it
        out.append({"id": "fm:" + f["id"], "src": "famous", "fen": fen, "setup": setup.uci(), "setup_san": setup_san, "solution": sol,
                    "rating": f["rating"], "themes": [], "game": {"site": "famous", "white": {"name": f["white"]}, "black": {"name": f["black"]},
                                                                  "year": f["year"], "event": f["event"], "story": f["story"]}})
    return out


# ---------------------------------------------------------------- Lichess
def _player(p):
    return {"name": p.get("name"), "title": p.get("title"), "rating": p.get("rating")}


def from_lichess(d):
    g, p = d["game"], d["puzzle"]
    b = _from_moves(g["pgn"].split())
    setup = b.pop()
    side = {x.get("color"): x for x in g.get("players", [])}
    return {"id": "li:" + p["id"], "src": "lichess", "fen": b.fen(), "setup": setup.uci(), "setup_san": b.san(setup),
            "solution": list(p["solution"]), "rating": p["rating"], "themes": p.get("themes", []), "plays": p.get("plays"),
            "game": {"site": "lichess", "id": g["id"], "url": f"https://lichess.org/{g['id']}", "perf": (g.get("perf") or {}).get("name"),
                     "clock": g.get("clock"), "white": _player(side.get("white", {})), "black": _player(side.get("black", {}))}}


class Pool:
    def __init__(self):
        self.items = {}
        self.lock = threading.Lock()
        self.fetching = set()
        self.last = {}
        for path in dict.fromkeys([os.path.join(SEED, "lichess.jsonl"), POOL_FILE]):
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    for line in f:
                        try:
                            p = json.loads(line)
                            self.items[p["id"]] = p
                        except (ValueError, KeyError):
                            pass

    def fetch(self, difficulty, angle="mix", nb=50):
        url = f"https://lichess.org/api/puzzle/batch/{urllib.parse.quote(angle)}?nb={nb}&difficulty={difficulty}"
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=6) as r:   # never keep a puzzle waiting long on Lichess
            data = json.loads(r.read().decode("utf-8"))
        new = []
        for d in data.get("puzzles", []):
            try:
                p = from_lichess(d)
            except (KeyError, ValueError):
                continue
            if p["id"] not in self.items:
                new.append(p)
        os.makedirs(DIR, exist_ok=True)
        with self.lock:
            with open(POOL_FILE, "a", encoding="utf-8") as f:
                for p in new:
                    if p["id"] not in self.items:
                        self.items[p["id"]] = p
                        f.write(json.dumps(p) + "\n")
        return len(new)

    def near(self, rating, seen, width):
        with self.lock:
            return [p for p in self.items.values() if abs(p["rating"] - rating) <= width and p["id"] not in seen]

    def ensure(self, rating, seen, wait=False):
        """Fetch another batch around this rating when few unseen ones are left (in the background unless nothing is near)."""
        diff = next(d for top, d in DIFFICULTY if rating < top)
        if wait:
            for _ in range(15):       # a background fetch for this range may already be under way (wait at most 3 s)
                if diff not in self.fetching:
                    break
                time.sleep(0.2)
            if self.near(rating, seen, 300):
                return
        elif len(self.near(rating, seen, 150)) >= 25 or diff in self.fetching or time.time() - self.last.get(diff, 0) < 5:
            return

        def go():
            self.fetching.add(diff)
            try:
                self.fetch(diff, random.choice(RUSH_THEMES))   # a random theme: Lichess repeats its plain batch to anonymous visitors
            except Exception as e:  # offline or rate-limited: the cached pool still works
                print(f"Lichess puzzles: {type(e).__name__}: {e}", flush=True)
            finally:
                self.last[diff] = time.time()
                self.fetching.discard(diff)
        if wait:
            go()
        else:
            threading.Thread(target=go, daemon=True).start()


POOL = Pool()


# ---------------------------------------------------------------- your own mistakes
_MINE = {}   # user -> (reviews stamp, list): your mistakes, rebuilt only after a new review


def mine(user):
    """Your mistakes as puzzles, cached (this server's memory, then the shared storage) until you review another game:
    building them means reading every review, which took seconds."""
    if not user:
        return []
    import review
    import kv
    u = chesscom.clean_user(user)
    stamp = review.reviews_stamp(u)
    ver = f"{review.VERSION}.{review.LABEL_V}.{review.BRILL_V}"
    hit = _MINE.get(u)
    if stamp and hit and hit[0] == (stamp, ver):
        return hit[1]
    if stamp and kv.enabled():
        saved = kv.get_json(f"mistakes:{u}")
        if saved and saved.get("t") == stamp and saved.get("v") == ver:
            _MINE[u] = ((stamp, ver), saved["list"])
            return saved["list"]
    out = _mine_build(user)
    stamp = review.reviews_stamp(u) or stamp   # reading may have relabelled (and re-saved) old reviews
    if not stamp and kv.enabled():   # stored before the stamp existed: start one
        stamp = str(time.time())
        kv.cmd("SET", f"reviews_t:{u}", stamp)
    if stamp:
        _MINE[u] = ((stamp, ver), out)
        if kv.enabled():
            try:
                kv.set_json(f"mistakes:{u}", {"t": stamp, "v": ver, "list": out})
            except Exception:
                pass
    return out


def _mine_build(user):
    """Your mistakes, blunders and misses from your reviewed chess.com games, as puzzles: the opponent's move, then find the best one.
    Rated roughly: puzzle ratings run higher than game ratings, so it starts from your game rating plus 400."""
    if not user:
        return []
    import review
    out = []
    for r in review.reviewed(user):
        g, mv = r["game"], r["moves"]
        base = (g.get("you_elo") or 700) + 400
        for m in mv:
            if m["color"] != r["you"] or m["label"] not in ("mistake", "blunder", "miss") or m["ply"] < 1 or m["loss"] < 10:
                continue
            prev = mv[m["ply"] - 1]
            out.append({"id": f"me:{g['id']}:{m['ply']}", "src": "mine", "fen": prev["fen"], "setup": prev["uci"], "setup_san": prev["san"],
                        "solution": [m["best_uci"]], "line": m["best_line"], "best_san": m["best_san"],
                        "rating": int(base + (100 if m["label"] == "miss" else 0) + (100 if m.get("gap", 0) < 15 else 0)),
                        "themes": [], "played": m["uci"], "played_san": m["san"], "loss": m["loss"], "label": m["label"], "why": m.get("why") or [],
                        "clear": m.get("gap", 0) >= 10 or m["label"] == "blunder", "ply": m["ply"],
                        "game": {"site": "chess.com", "id": g["id"], "url": g.get("url"), "opp": g.get("opp"), "opp_elo": g.get("opp_elo"),
                                 "you_elo": g.get("you_elo"), "end": g.get("end"), "white": {"name": g.get("white")}, "black": {"name": g.get("black")},
                                 "time_class": g.get("time_class")}})
    return out


# ---------------------------------------------------------------- picking the next one
def next_puzzle(user, mode, rating, seen, done=None, rng=random):
    """mode "rated": Lichess puzzles near your rating, with your own mistakes (about 1 in 7) and famous games (1 in 12) mixed in.
    mode "mine": only your own mistakes, the unsolved ones first. mode "famous": the famous games."""
    seen = set(seen or [])
    done = set(done or [])
    rating = max(400, min(3000, int(rating or 1000)))
    if mode == "mine":
        ms = mine(user)
        if not ms:
            raise ValueError("No mistakes to practise yet. Enter your chess.com username on My Games and review some games first."
                             if not user else "No mistakes to practise yet: review some of your games first (My Games, Review my last 20).")
        fresh = [p for p in ms if p["id"] not in done and p["id"] not in seen]
        pool = fresh or [p for p in ms if p["id"] not in done] or ms
        pool.sort(key=lambda p: -p["loss"])
        return dict(rng.choice(pool[:8]), left=len(fresh))
    if mode == "famous":
        fs = famous_puzzles()
        fresh = [p for p in fs if p["id"] not in seen]
        return rng.choice(fresh or fs)
    import ccpuzzles
    import review
    cc = ccpuzzles.POOL
    hosted = bool(os.environ.get("VERCEL"))
    if mode == "chesscom":
        fresh = cc.unseen(seen)
        if len(fresh) < 12:   # mine more chess.com games (in the background, unless there is nothing left at all)
            cc.refill(user, background=bool(fresh) and not hosted, games=3, budget=40.0)
            fresh = cc.unseen(seen)
        if not fresh:
            raise ValueError("No chess.com puzzles yet: chess.com did not answer. Try again in a moment.")
        return min(rng.sample(fresh, min(6, len(fresh))), key=lambda p: abs(p["rating"] - rating))
    roll = rng.random()
    if roll < 0.16:
        c = cc.near(rating, seen, 250)
        if len(c) < 6 and not hosted and review.device() is None:
            cc.refill(user, games=3)
        if c:
            return rng.choice(c)
    elif roll < 0.30:
        ms = [p for p in mine(user) if p["clear"] and p["id"] not in seen and p["id"] not in done]
        if ms:
            return min(rng.sample(ms, min(4, len(ms))), key=lambda p: abs(p["rating"] - rating))
    elif roll < 0.38:
        fs = [p for p in famous_puzzles() if p["id"] not in seen and abs(p["rating"] - rating) <= 500]
        if fs:
            return rng.choice(fs)
    POOL.ensure(rating, seen)
    for width in (75, 150, 300, 600):
        c = POOL.near(rating, seen, width)
        if len(c) >= 3 or (c and width >= 300):
            return rng.choice(c)
    POOL.ensure(rating, seen, wait=True)
    c = POOL.near(rating, seen, 800) or list(POOL.items.values())
    if not c:
        raise ValueError("Couldn't load puzzles from Lichess (offline?). Try again in a moment.")
    return rng.choice(c)


RUSH_THEMES = ["fork", "pin", "skewer", "discoveredAttack", "doubleCheck", "hangingPiece", "trappedPiece", "deflection",
               "attraction", "sacrifice", "mateIn1", "mateIn2", "mateIn3", "backRankMate", "short", "crushing", "advantage",
               "kingsideAttack", "queensideAttack", "middlegame", "endgame", "opening", "defensiveMove", "quietMove", "xRayAttack",
               "intermezzo", "clearance", "interference", "capturingDefender", "exposedKing", "promotion", "advancedPawn", "mix"]
RUSH_BANDS = [(500, 900, "easiest"), (900, 1250, "easier"), (1250, 1650, "normal"), (1650, 1900, "harder"), (1900, 2600, "hardest")]


def rush_set(seen, n=70, rng=random):
    """Puzzle Rush: n Lichess puzzles of rising difficulty, starting easy (about 600) and climbing ~30 a puzzle, faster later.
    Short ones only (at most 3 of your moves), like a rush should be."""
    seen = set(seen or [])
    # Lichess gives anonymous visitors the same batch every time, so asking again adds nothing: a band short of puzzles you
    # haven't seen gets a batch of a random theme instead (each theme is a different set), all bands at once.
    def short_of(lo, hi):
        with POOL.lock:
            return sum(1 for p in POOL.items.values() if lo <= p["rating"] < hi and p["id"] not in seen and len(p["solution"]) <= 6) < 30

    def top_up(diff, angle):
        try:
            POOL.fetch(diff, angle)
        except Exception as e:
            print(f"Lichess puzzles ({angle}/{diff}): {type(e).__name__}: {e}", flush=True)
    for _ in range(1):
        need = [(diff, rng.choice(RUSH_THEMES)) for lo, hi, diff in RUSH_BANDS if short_of(lo, hi)]
        if not need:
            break
        ts = [threading.Thread(target=top_up, args=a, daemon=True) for a in need]
        for t in ts:
            t.start()
        for t in ts:
            t.join(7)
    with POOL.lock:
        pool = [p for p in POOL.items.values() if len(p["solution"]) <= 6]
    fresh = [p for p in pool if p["id"] not in seen] or pool
    if not fresh:
        raise ValueError("Couldn't load puzzles from Lichess (offline?). Try again in a moment.")
    out, used = [], set()
    for k in range(n):
        target = 600 + 30 * min(k, 20) + 50 * max(0, k - 20)
        cand = [p for p in fresh if p["id"] not in used and abs(p["rating"] - target) <= 80] or \
               sorted((p for p in fresh if p["id"] not in used), key=lambda p: abs(p["rating"] - target))[:5]
        if not cand:
            break
        p = rng.choice(cand)
        used.add(p["id"])
        out.append(p)
    return out


def find(user, pid):
    """A puzzle by id, for the explanation."""
    if pid.startswith("li:"):
        return POOL.items.get(pid)
    if pid.startswith("fm:"):
        return next((p for p in famous_puzzles() if p["id"] == pid), None)
    if pid.startswith("me:"):
        return next((p for p in mine(user) if p["id"] == pid), None)
    if pid.startswith("cc:"):
        import ccpuzzles
        return ccpuzzles.POOL.items.get(pid)
    return None


# ---------------------------------------------------------------- facts for Groq
THEMES = {
    "mateIn1": "mate in 1", "mateIn2": "mate in 2", "mateIn3": "mate in 3", "mateIn4": "mate in 4", "mateIn5": "mate in 5 or more",
    "fork": "a fork", "pin": "a pin", "skewer": "a skewer", "discoveredAttack": "a discovered attack", "doubleCheck": "a double check",
    "hangingPiece": "a piece left undefended", "trappedPiece": "a trapped piece", "sacrifice": "a sacrifice", "deflection": "deflection",
    "attraction": "attraction (luring a piece to a bad square)", "backRankMate": "a back-rank mate", "smotheredMate": "a smothered mate",
    "promotion": "pawn promotion", "advancedPawn": "an advanced pawn", "kingsideAttack": "a kingside attack", "queensideAttack": "a queenside attack",
    "clearance": "clearance (moving a piece out of the way)", "interference": "interference", "intermezzo": "an in-between move",
    "quietMove": "a quiet move", "defensiveMove": "a defensive move", "xRayAttack": "an x-ray attack", "zugzwang": "zugzwang",
    "capturingDefender": "capturing the defender", "exposedKing": "an exposed king", "crushing": "a crushing advantage",
    "advantage": "a clear advantage", "equality": "saving the game", "endgame": "endgame", "middlegame": "middlegame", "opening": "opening",
}


def line_story(b, moves, solver_color):
    import review
    return review.line_story(b, moves, solver_color)


def _sans(b, text):
    import review
    return review.moves_of(b, text)


def explain_facts(user, p, solved):
    from repertoire import board_facts
    b = chess.Board(p["fen"])
    setup = chess.Move.from_uci(p["setup"])
    b.push(setup)
    start = b.fen()
    solver = "White" if b.turn == chess.WHITE else "Black"
    first = chess.Move.from_uci(p["solution"][0])
    line = b.variation_san([chess.Move.from_uci(u) for u in p["solution"]])
    facts = [f"The player solves as {solver}. The opponent's last move was {p['setup_san']}.",
             f"The solution: {line}." + (" It ends in checkmate." if p["solution"] and _ends_in_mate(b, p["solution"]) else ""),
             "The player found it." if solved else "The player did not find it."]
    from repertoire import PIECE
    hit = [f"the {PIECE[b.piece_at(s).piece_type]} on {chess.square_name(s)}" for s in b.attacks(setup.to_square)
           if b.piece_at(s) and b.piece_at(s).color == b.turn and b.piece_at(s).piece_type != chess.KING]
    if hit:
        facts.append(f"The opponent's last move {p['setup_san']} attacks {', '.join(hit[:2])}.")
    facts += board_facts(b, first)
    longest = _sans(b, p["line"]) if p.get("line") else [chess.Move.from_uci(u) for u in p["solution"]]
    if len(longest) > 1:
        facts.append(f"Stockfish's line from here: {b.variation_san(longest)}.")
    facts += line_story(b, longest, b.turn)
    themes = [THEMES[t] for t in p.get("themes", []) if t in THEMES and t not in ("short", "long", "veryLong", "oneMove", "master", "masterVsMaster")]
    if themes:
        facts.append("Puzzle themes from Lichess: " + ", ".join(themes) + ".")
    g = p["game"]
    if p["src"] == "lichess":
        def who(x):
            return " ".join(filter(None, [x.get("title"), x.get("name")])) + (f" (rated {x['rating']})" if x.get("rating") else "")
        mover = "black" if solver == "White" else "white"
        facts.append(f"Fun-fact material: this comes from a real Lichess {g.get('perf') or ''} game, {who(g['white'])} (White) against "
                     f"{who(g['black'])} (Black). {who(g[mover])} had just played {p['setup_san']}, the mistake this puzzle punishes.")
    elif p["src"] == "chesscom":
        import ccpuzzles
        slipped = g["white"] if g["white"]["name"] == g.get("slipped") else g["black"]
        solver = g["black"] if slipped is g["white"] else g["white"]
        sname = solver.get("real") or solver["name"]
        facts.append(f"Fun-fact material: this comes from a real chess.com {g.get('time_class') or ''} game, {ccpuzzles.who(g['white'])} (White) "
                     f"against {ccpuzzles.who(g['black'])} (Black). {slipped.get('real') or slipped['name']} had just played {p['setup_san']}, "
                     f"the slip this puzzle punishes. In the game {sname} "
                     + ("found the right move." if p.get("found") else f"did not find it and played {p.get('played_san')} instead."))
    elif p["src"] == "famous":
        facts.append(f"Fun-fact material: {g['white']['name']} (White) against {g['black']['name']} (Black), {g['event']}, {g['year']}. {g['story']}")
    elif p["src"] == "mine":
        facts.append(f"Fun-fact material: this is from the player's OWN chess.com game against {g.get('opp')}. It was the player (\"you\"), "
                     f"not the opponent, who played {p['played_san']} here in that game: a {p['label']} that lost {p['loss']}% win chance. "
                     f"{g.get('opp')} only played {p['setup_san']}.")
        try:
            played = b.parse_san(p["played_san"])
            after_bad = b.copy(stack=False)
            after_bad.push(played)
            if after_bad.is_attacked_by(not b.turn, played.to_square) and not after_bad.is_attacked_by(b.turn, played.to_square):
                takers = [f"the {PIECE[after_bad.piece_at(s).piece_type]} on {chess.square_name(s)}"
                          for s in after_bad.attackers(not b.turn, played.to_square)]
                facts.append(f"After {p['played_san']}, the piece on {chess.square_name(played.to_square)} can be taken by "
                             f"{', '.join(takers[:2])} and nothing defends it.")
        except ValueError:
            pass
        facts += [f"Why {p['played_san']} was bad: {w}" for w in (p.get("why") or [])[:2]]
    after = b.copy(stack=False)
    after.push(first)
    return facts, [start, after.fen()]


def _ends_in_mate(b, ucis):
    t = b.copy(stack=False)
    for u in ucis:
        t.push_uci(u)
    return t.is_checkmate()


# ---------------------------------------------------------------- check the famous puzzles: python trainer/puzzles.py
if __name__ == "__main__":
    import review
    bad = 0
    for f in FAMOUS:
        try:
            b = _from_moves(f["moves"].split())
            sol = [b.parse_san(s) for s in []]
        except ValueError as e:
            print(f"{f['id']}: illegal game moves: {e}")
            bad += 1
            continue
        try:
            t = b.copy()
            ucis = []
            for s in f["solution"].split():
                m = t.parse_san(s)
                ucis.append(m)
                t.push(m)
        except ValueError as e:
            print(f"{f['id']}: illegal solution: {e}")
            bad += 1
            continue
        t = b.copy()
        for i, m in enumerate(ucis):
            if i % 2 == 0:
                lines = review.ENGINE.lines(t, 1_500_000, multipv=2)
                top, cp = lines[0][0], lines[0][1]
                second = lines[1][1] if len(lines) > 1 else None
                ok = m == top or t.is_checkmate()
                if m != top:
                    t2 = t.copy(stack=False)
                    t2.push(m)
                    ok = t2.is_checkmate() or (-review.ENGINE.lines(t2, 1_500_000, multipv=1)[0][1] >= min(cp, 9000) - 30)
                print(f"{f['id']} {t.san(m)}: top {t.san(top)} {cp} second {second} -> {'ok' if ok else 'NOT BEST'}")
                bad += not ok
            t.push(m)
    print("problems:", bad)
    os._exit(0)
