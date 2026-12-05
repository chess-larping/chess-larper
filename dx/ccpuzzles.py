"""Puzzles mined from real chess.com games: well-known players, titled players and (when you give your username)
the players you meet yourself. Stockfish finds the moments where one side slipped and the other had one clear way
to punish it, the same shape as a Lichess puzzle: the slip is played on the board first, then you find the rest.

Kept in data/puzzles/chesscom.jsonl. Fill it ahead of time with  python trainer/ccpuzzles.py --games 30
"""
import argparse
import io
import json
import os
import random
import threading
import time

import chess
import chess.pgn

import chesscom
import kv

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(kv.data_dir(HERE), "puzzles", "chesscom.jsonl")
SEED = os.path.join(HERE, "data", "puzzles", "chesscom.jsonl")

# chess.com usernames of well-known players, with the name a fun fact can use.
KNOWN = {
    "hikaru": ("GM", "Hikaru Nakamura"), "magnuscarlsen": ("GM", "Magnus Carlsen"), "fabianocaruana": ("GM", "Fabiano Caruana"),
    "danielnaroditsky": ("GM", "Daniel Naroditsky"), "firouzja2003": ("GM", "Alireza Firouzja"), "gmwso": ("GM", "Wesley So"),
    "lachesisq": ("GM", "Ian Nepomniachtchi"), "anishgiri": ("GM", "Anish Giri"), "gothamchess": ("IM", "Levy Rozman"),
}
TITLES = ["GM", "IM", "FM"]
SCAN_NODES = 60_000
CHECK_NODES = 400_000
SKIP_PLIES = 10                 # the opening is book, not puzzles


def _lines(b, nodes, multipv=1):
    import review
    return review.ENGINE.lines(b, nodes, multipv=multipv)


def _mate_n(cp):
    import review
    return review.MATE - cp if cp >= review.MATE - 100 else None


def _player(username, rating):
    k = (username or "").lower()
    title, real = KNOWN.get(k, (None, None))
    return {"name": username, "real": real, "title": title, "rating": rating}


def _rate(solution_len, quiet, mate1, sac):
    r = 1050 + 280 * (solution_len // 2) + (220 if quiet else 0) + (160 if sac else 0) - (200 if mate1 else 0)
    return int(max(650, min(2500, r)))


def _material(b, color):
    v = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
    return sum(len(b.pieces(t, color)) * x for t, x in v.items())


def _unique(b):
    """The best move if it is the only good one here: (move, cp, pv) or None."""
    ls = _lines(b, CHECK_NODES, multipv=2)
    if not ls:
        return None
    best = ls[0]
    second = ls[1][1] if len(ls) > 1 else -99999
    if best[1] < 200:
        return None
    if _mate_n(best[1]) is not None:
        return best if _mate_n(second) is None or second < best[1] - 2 else None
    return best if best[1] - second >= 180 or second < 60 else None


def mine_game(g, budget=40.0):
    """Puzzles from one chess.com game record (at most two, far apart)."""
    if g.get("rules") != "chess" or "pgn" not in g:
        return []
    game = chess.pgn.read_game(io.StringIO(g["pgn"]))
    if game is None:
        return []
    boards, moves = [], []
    b = game.board()
    for m in game.mainline_moves():
        boards.append(b.copy(stack=False))
        moves.append(m)
        b.push(m)
    t0, out, last = time.time(), [], -99
    evals = {}
    import review
    review.device_need(boards[SKIP_PLIES:], SCAN_NODES, 1)   # on a visitor's device: the whole game in one go

    def ev(i):
        if i not in evals:
            x = boards[i] if i < len(boards) else None
            evals[i] = None if x is None or x.is_game_over() else _lines(x, SCAN_NODES)[0][1]
        return evals[i]

    for k in range(SKIP_PLIES, len(moves) - 1):
        if time.time() - t0 > budget or len(out) >= 2:
            break
        before, after = ev(k), ev(k + 1)
        if before is None or after is None:
            continue
        # the solver's view before the slip is -before, after it is `after`
        if after < 250 or -before > 150 or after + before < 250 or k - last < 8:
            continue
        start = boards[k + 1]
        first = _unique(start)
        if not first:
            continue
        sol, t = [first[0]], start.copy(stack=False)
        t.push(first[0])
        reply_pv = list(first[2][1:])
        while len(sol) < 5 and reply_pv and not t.is_game_over():   # follow on while the next move is just as forced
            t.push(reply_pv[0])
            nxt = _unique(t) if not t.is_game_over() else None
            if not nxt:
                t.pop()
                break
            sol += [reply_pv[0], nxt[0]]
            t.push(nxt[0])
            reply_pv = list(nxt[2][1:])
        f = sol[0]
        mate1 = len(sol) == 1 and start.is_checkmate() is False and _gives_mate(start, f)
        quiet = not start.is_capture(f) and not start.gives_check(f)
        me = start.turn
        tt = start.copy(stack=False)
        tt.push(f)
        sac = _material(tt, me) < _material(start, me) or (start.is_capture(f) and tt.is_attacked_by(not me, f.to_square)
                                                           and start.piece_type_at(f.from_square) in (chess.QUEEN, chess.ROOK))
        gid = g["url"].rstrip("/").split("/")[-1]
        white, black = g["white"], g["black"]
        mover = black if start.turn == chess.WHITE else white          # who slipped
        solver = white if start.turn == chess.WHITE else black
        played = moves[k + 1]
        out.append({"id": f"cc:{gid}:{k}", "src": "chesscom", "fen": boards[k].fen(), "setup": moves[k].uci(), "setup_san": boards[k].san(moves[k]),
                    "solution": [m.uci() for m in sol], "rating": _rate(len(sol), quiet, mate1, sac), "themes": (["mateIn1"] if mate1 else []),
                    "found": played == f, "played_san": start.san(played),
                    "game": {"site": "chess.com", "id": gid, "url": g["url"], "time_class": g.get("time_class"), "end": g.get("end_time"),
                             "white": _player(white["username"], white.get("rating")), "black": _player(black["username"], black.get("rating")),
                             "slipped": mover["username"], "solver": solver["username"]}})
        last = k
    return out


def _gives_mate(b, m):
    t = b.copy(stack=False)
    t.push(m)
    return t.is_checkmate()


# ---------------------------------------------------------------- the pool
class Pool:
    def __init__(self):
        self.items = {}
        self.lock = threading.Lock()
        self.busy = False
        self.tried = set()
        for path in dict.fromkeys([SEED, FILE]):
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    for line in f:
                        try:
                            p = json.loads(line)
                            self.items[p["id"]] = p
                        except (ValueError, KeyError):
                            pass

    def add(self, ps):
        new = [p for p in ps if p["id"] not in self.items]
        if not new:
            return 0
        os.makedirs(os.path.dirname(FILE), exist_ok=True)
        with self.lock:
            with open(FILE, "a", encoding="utf-8") as f:
                for p in new:
                    self.items[p["id"]] = p
                    f.write(json.dumps(p) + "\n")
        return len(new)

    def near(self, rating, seen, width):
        with self.lock:
            return [p for p in self.items.values() if abs(p["rating"] - rating) <= width and p["id"] not in seen]

    def unseen(self, seen):
        with self.lock:
            return [p for p in self.items.values() if p["id"] not in seen]

    def mine_some(self, players, games=4, budget=45.0, rng=random):
        """Mine a few recent games of these players. Returns how many puzzles were added."""
        import review
        dev = review.device()
        if dev is not None:
            return self._mine_on_device(dev, players, rng)
        if self.busy:
            return 0
        self.busy = True
        t0, added = time.time(), 0
        try:
            for name in rng.sample(players, len(players)):
                if time.time() - t0 > budget or games <= 0:
                    break
                try:
                    arch = chesscom.fetch(f"{chesscom.API}/{name}/games/archives").get("archives", [])
                    if not arch:
                        continue
                    gs = [g for g in chesscom.fetch(arch[-1]).get("games", []) if g.get("rules") == "chess" and g.get("url") not in self.tried]
                except chesscom.ChessComError:
                    continue
                for g in rng.sample(gs, min(2, len(gs))):
                    self.tried.add(g.get("url"))
                    added += self.add(mine_game(g, budget=max(5.0, budget - (time.time() - t0))))
                    games -= 1
        finally:
            self.busy = False
        return added

    def _mine_on_device(self, dev, players, rng):
        """Games worked out by the visitor's engine over a few round trips. The game is pinned (sent back with the
        positions and returned by the page), so every round trip mines the same game; one with no puzzle is swapped."""
        pin = dev["pin"] or {}
        done, g = list(pin.get("cc_done") or [])[-10:], pin.get("cc_game")
        for _ in range(3):
            if not g:
                for name in rng.sample(players, len(players)):
                    try:
                        arch = chesscom.fetch(f"{chesscom.API}/{name}/games/archives").get("archives", [])
                        gs = [x for x in chesscom.fetch(arch[-1]).get("games", []) if x.get("rules") == "chess"
                              and x.get("url") not in self.tried and x.get("url") not in done] if arch else []
                    except chesscom.ChessComError:
                        continue
                    if gs:
                        g = rng.choice(gs)
                        break
                if not g:
                    return 0
            dev["pin_out"].update(cc_game=g, cc_done=done)
            self.tried.add(g.get("url"))
            n = self.add(mine_game(g, budget=1e9))
            if n:
                return n
            done.append(g.get("url"))
            g = None
        return 0

    def refill(self, user=None, background=True, **kw):
        """Mine a few more games (whose players are looked up in the same job, so a request never waits for chess.com)."""
        import review
        if review.device() is not None:   # the visitor's engine does it, in this request (never a server thread)
            self._safe(user, **kw)
            return
        if self.busy:
            return
        if background:
            threading.Thread(target=lambda: self._safe(user, **kw), daemon=True).start()
        else:
            self._safe(user, **kw)

    def _safe(self, user, **kw):
        try:
            import review
            dev = review.device()
            pinned = dev is not None and (dev["pin"] or {}).get("cc_game")
            self.mine_some([] if pinned else players(user), **kw)
        except Exception as e:  # offline, chess.com busy: the pool still works (NeedEval is not an Exception: it goes up)
            print(f"chess.com puzzles: {type(e).__name__}: {e}", flush=True)


POOL = Pool()
_titled = {}


def players(user=None, rng=random):
    """Who to mine: the well-known players, some titled ones, and the opponents from your own games."""
    out = list(KNOWN)
    for t in TITLES:
        if t not in _titled:
            try:
                _titled[t] = chesscom.fetch(f"https://api.chess.com/pub/titled/{t}").get("players", [])
            except chesscom.ChessComError:
                _titled[t] = []
        out += rng.sample(_titled[t], min(3, len(_titled[t])))
    if user:
        try:
            out += list({g["opp"].lower() for g in chesscom.recent(user, 30)})[:8]
        except chesscom.ChessComError:
            pass
    return out


def who(p):
    """'GM Hikaru Nakamura (Hikaru)' or 'someuser (1530)'."""
    name = p.get("real") or p.get("name") or "?"
    s = " ".join(filter(None, [p.get("title"), name]))
    if p.get("real") and p.get("name"):
        s += f" (chess.com: {p['name']})"
    return s + (f", rated {p['rating']}" if p.get("rating") else "")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=20)
    ap.add_argument("--user", default=None, help="also mine your own opponents' games")
    a = ap.parse_args()
    n = POOL.mine_some(players(a.user), games=a.games, budget=1e9)
    print(f"added {n} puzzles, {len(POOL.items)} in {FILE}")
    os._exit(0)
