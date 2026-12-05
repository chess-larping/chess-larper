"""Deep game review with Stockfish, a report across your games, a target-rating plan, and drills made
from your own mistakes.

Numbers used (all standard, none secret):
  win %      = 50 + 50 * (2 / (1 + exp(-0.00368208 * cp)) - 1)       (Lichess's curve)
  accuracy   = 103.1668 * exp(-0.04354 * win% lost) - 3.1669         (Lichess's curve)
  game rating = 5560 - 2680 * ln(average win % lost per move, each move capped at 30), between 100 and 3200          (a rough fit, labelled as such)
                counting only your non-book moves while the game was still open (best move's win chance 10-90%):
                in a won or lost position every move is easy or hopeless, and that would make a weak opponent's
                blunders inflate your number. Only the moves count, never anyone's rating. Needs 6 such moves.
Move labels by win % lost: Excellent <= 2, Good <= 5, Inaccuracy <= 10, Mistake <= 20, Blunder > 20.
"""
import contextvars
import json
import math
import os
import re
import threading
import time
from collections import Counter, defaultdict

import chess
import chess.engine

import chesscom
import mine
from coach import balance, king_pressure, mobility, name, play_line, sq, threat_changes, threat_text

HERE = os.path.dirname(os.path.abspath(__file__))
import kv  # noqa: E402
CACHE = os.path.join(kv.data_dir(HERE), "reviews")
VERSION = 6                       # bump to re-analyse cached games after changing the rules
NODES = {"quick": int(os.environ.get("REVIEW_NODES") or 300_000), "deep": 1_500_000}
CHECK_NODES = 400_000
SAC_NODES = int(os.environ.get("SAC_NODES") or 1_200_000)   # second look at a sacrifice the quick search doubted
MATE = mine.MATE
K_ACPL = 0.0125                    # steepness of the ACPL -> rating curve
CLIP = 1000                        # centipawn loss is counted with evals clipped to +-10 pawns

LABELS = ["brilliant", "great", "best", "excellent", "good", "book", "inaccuracy", "mistake", "miss", "blunder"]
BAD = {"inaccuracy", "mistake", "miss", "blunder"}


# ---------- the curves ----------
def win_pct(cp):
    cp = max(-2000, min(2000, cp))
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)


def move_accuracy(loss):
    return max(0.0, min(100.0, 103.1668 * math.exp(-0.04354 * loss) - 3.1669))


def accuracy(values):
    """Mean of the arithmetic and harmonic means, so one disaster counts but does not wipe out a game."""
    if not values:
        return None
    mean = sum(values) / len(values)
    harm = len(values) / sum(1 / max(v, 1) for v in values)
    return round((mean + harm) / 2, 1)


def move_weights(moves):
    """Lichess's volatility weights: each move counts by how much the win chance was swinging around it (the standard
    deviation over a small window, 0.5 to 12). Quiet stretches, such as the forced moves of a player being mated, count
    little; the moments where the game was decided count most."""
    if not moves:
        return []
    wps = [50.0] + [win_pct(m["white_cp"]) if m.get("white_cp") is not None else 50.0 for m in moves]
    size = max(2, min(8, len(moves) // 10))
    wins = [wps[:size]] * (size - 2) + [wps[i:i + size] for i in range(len(wps) - size + 1)]
    out = []
    for w in wins[:len(moves)]:
        mu = sum(w) / len(w)
        out.append(max(0.5, min(12.0, math.sqrt(sum((x - mu) ** 2 for x in w) / len(w)))))
    return out + [0.5] * (len(moves) - len(out))


def side_accuracy(moves, color, keep=None):
    """A side's accuracy: the mean of its moves' accuracies averaged with their harmonic mean (so one disaster counts but
    does not wipe out a game). keep: only moves for which it is true."""
    # Every move counts the same (the volatility weights in move_weights were tried and read ~5 points below chess.com
    # for the player, so they are not used). Like chess.com, accuracy is how close your CHOICES were to the engine's:
    # a forced move (the only legal one) is no choice, so it doesn't count.
    return accuracy([m["acc"] for m in moves if m["color"] == color and (keep is None or keep(m)) and m.get("acc") is not None
                     and not _forced(m)])


def _forced(m):
    """The move was the only legal one (worked out once from the position and kept with the move)."""
    if "forced" not in m:
        try:
            m["forced"] = chess.Board(m["fen"]).legal_moves.count() == 1
        except Exception:
            m["forced"] = False
    return m["forced"]


def est_rating(acpl):
    if acpl is None:
        return None
    return int(max(100, min(3200, 3100 * math.exp(-K_ACPL * acpl))) / 10) * 10


# The rating estimate comes from the same accuracy you see (so two sides with the same accuracy get about the same
# number), mapped onto ratings along these points: chess.com-style accuracy of real games, ~550 players around 75%,
# club players in the 80s, 2000-2400 around 90-93%, the very best 96%+.
ACC_TO_RATING = [(30, 100), (50, 250), (65, 450), (75, 650), (82, 950), (87, 1350), (90, 1700), (93, 2150), (96, 2650), (98, 3000), (100, 3200)]
RATING_PRIOR, RATING_K = 800, 15   # one game is a small sample: with n moves the estimate moves n/(n+15) of the way from the prior


def acc_rating(acc):
    if acc is None:
        return None
    pts = ACC_TO_RATING
    if acc <= pts[0][0]:
        return pts[0][1]
    for (a0, r0), (a1, r1) in zip(pts, pts[1:]):
        if acc <= a1:
            return r0 + (r1 - r0) * (acc - a0) / (a1 - a0)
    return pts[-1][1]


def _counted(moves):
    return [m for m in moves if m["label"] != "book" and m.get("acc") is not None and not _forced(m)]


def play_rating(moves, least=6, prior=None):
    """A rating estimate from how well these moves were played (their accuracy), pulled toward `prior` (default: a
    typical player) the fewer moves there are, so one short game can't swing it by a thousand points."""
    sel = _counted(moves)
    if len(sel) < least:
        return None
    raw = acc_rating(accuracy([m["acc"] for m in sel]))
    p = RATING_PRIOR if prior is None else prior
    est = p + (raw - p) * len(sel) / (len(sel) + RATING_K)
    return int(max(100, min(3200, est)) / 10) * 10


def game_ratings(moves, you, least=6):
    """Both sides' estimates in one game. They are pulled toward the level of the game itself (both sides' play, again
    shrunk toward a typical player), not toward anyone's rating, so two equally bad sides get about the same number."""
    sides = {c: _counted([m for m in moves if m["color"] == c]) for c in ("w", "b")}
    allm = sides["w"] + sides["b"]
    if not allm:
        return {"w": None, "b": None}
    level = acc_rating(accuracy([m["acc"] for m in allm]))
    level = RATING_PRIOR + (level - RATING_PRIOR) * len(allm) / (len(allm) + 2 * RATING_K)
    return {c: play_rating(sides[c], least, prior=level) for c in ("w", "b")}


_OPENINGS = None


def opening_names(moves):
    """The opening's name after each move, from Lichess's open list of named lines (openings.json, CC0): position -> name.
    A move that reaches no named position keeps the last name (None until the first one)."""
    global _OPENINGS
    if _OPENINGS is None:
        try:
            with open(os.path.join(HERE, "openings.json"), encoding="utf-8") as f:
                _OPENINGS = json.load(f)
        except (OSError, ValueError):
            _OPENINGS = {}
    out, name, miss = [], None, 0
    for m in moves:
        try:
            b = chess.Board(m["fen"])
            b.push_uci(m["uci"])
            hit = _OPENINGS.get(" ".join(b.fen().split()[:4]))
        except ValueError:
            hit = None
        miss = 0 if hit else miss + 1
        name = hit or name
        out.append(name)
        if miss > 12:   # long past the opening: stop looking
            out += [name] * (len(moves) - len(out))
            break
    return out


def refresh_ratings(r):
    """Ratings (and opening names per move) of a stored review from its moves, so older reviews get them too."""
    if not r or not r.get("stats"):
        return r
    if r.get("moves") and "opening" not in r["moves"][0]:
        for m, nm in zip(r["moves"], opening_names(r["moves"])):
            m["opening"] = nm
    gr = game_ratings(r["moves"], r["you"])
    for side, col in (("you", r["you"]), ("opp", "b" if r["you"] == "w" else "w")):
        st = r["stats"].get(side)
        if not st:
            continue
        mine_ = [m for m in r["moves"] if m["color"] == col]
        st["rating"] = gr[col]
        st["accuracy"] = side_accuracy(r["moves"], col)
        for ph, v in (st.get("phases") or {}).items():   # a phase is a few moves: pulled toward the whole game's estimate
            v["rating"] = play_rating([m for m in mine_ if m["phase"] == ph], least=4, prior=gr[col])
            v["accuracy"] = side_accuracy(r["moves"], col, lambda m, ph=ph: m["phase"] == ph)
    return r


def clip(cp):
    return max(-CLIP, min(CLIP, cp))


# ---------- the engine ----------
# Stockfish on the visitor's device. A request from a page that can run it sets DEVICE; then instead of using the
# server's engine, every position the request needs is sent back to the page (NeedEval -> {"need": [...]}). The page
# works them out and asks again with the answers in `cache`, until the request has everything. The host's CPU then
# only does the cheap part (labels, facts), which keeps a small hosting plan within its limits.
DEVICE = contextvars.ContextVar("device_engine", default=None)   # {"cache": {key: lines}, "pin": {...}, "pin_out": {...}}


class NeedEval(BaseException):
    """Positions the page's engine must work out first. A BaseException, so code that catches Exception lets it through."""
    def __init__(self, items):
        super().__init__(f"{len(items)} positions")
        self.items = items


def device():
    return DEVICE.get()


def device_key(fen, nodes, multipv, elo=None):
    return f"{fen}|{int(nodes)}|{int(multipv)}|{elo or ''}"


def _device_item(b, nodes, multipv, elo=None):
    return {"key": device_key(b.fen(), nodes, multipv, elo), "fen": b.fen(), "nodes": int(nodes), "multipv": int(multipv),
            **({"elo": int(elo)} if elo else {})}


def _device_lines(b, ev):
    """The page's answer for one position, checked: legal moves only, scores clamped, lines cut where they stop being legal."""
    out = []
    for m, cp, pv in (ev or [])[:6]:
        m = chess.Move.from_uci(str(m))
        if m not in b.legal_moves:
            raise ValueError("the device's engine sent an illegal move")
        walk, line = b.copy(stack=False), []
        for x in [m.uci()] + [str(u) for u in (pv or [])[1:30]]:
            x = chess.Move.from_uci(x)
            if x not in walk.legal_moves:
                break
            line.append(x)
            walk.push(x)
        out.append((m, max(-MATE, min(MATE, int(cp))), line))
    if not out:
        raise ValueError("the device's engine sent nothing")
    return out


def device_need(boards, nodes, multipv=1):
    """Ask for many positions in one go (a whole game), instead of one round trip per position."""
    dev = DEVICE.get()
    if dev is None:
        return
    want, seen = [], set()
    for b in boards:
        if b is None or b.is_game_over():
            continue
        it = _device_item(b, nodes, multipv)
        if it["key"] not in dev["cache"] and it["key"] not in seen:
            seen.add(it["key"])
            want.append(it)
    if want:
        raise NeedEval(want)


def device_play(b, elo):
    """Stockfish's own strength limit, on the device: a move for the side to move at about `elo`."""
    dev = DEVICE.get()
    it = _device_item(b, 0, 1, elo)
    got = dev["cache"].get(it["key"])
    if not got:
        raise NeedEval([it])
    m = chess.Move.from_uci(str(got[0][0]))
    if m not in b.legal_moves:
        raise ValueError("the device's engine sent an illegal move")
    return m


class Engine:
    """One Stockfish process shared by the review queue and the drill checker, one request at a time."""

    def __init__(self, threads=6, hash_mb=256):
        self.lock = threading.Lock()
        self.threads, self.hash = threads, hash_mb
        self.e = None

    def _open(self):
        if self.e is None:
            self.e = chess.engine.SimpleEngine.popen_uci(mine.engine_path(), timeout=120)
            threads = int(os.environ.get("SF_THREADS") or min(self.threads, os.cpu_count() or 1))
            self.e.configure({"Threads": threads, "Hash": int(os.environ.get("SF_HASH") or self.hash)})

    def lines(self, b, nodes, multipv=2):
        """[(move, cp for the side to move, pv)] best first."""
        dev = DEVICE.get()
        if dev is not None:   # the page's own engine does it (see DEVICE)
            it = _device_item(b, nodes, multipv)
            got = dev["cache"].get(it["key"])
            if got is None:
                raise NeedEval([it])
            return _device_lines(b, got)
        with self.lock:
            self._open()
            try:
                infos = self.e.analyse(b, chess.engine.Limit(nodes=nodes), multipv=multipv)
            except chess.engine.EngineTerminatedError:
                self.e = None
                raise
        if isinstance(infos, dict):
            infos = [infos]
        out = []
        for i in infos:
            if i.get("pv"):
                out.append((i["pv"][0], i["score"].pov(b.turn).score(mate_score=MATE), i["pv"]))
        return out

    def close(self):
        with self.lock:
            if self.e:
                self.e.quit()
                self.e = None


ENGINE = Engine()


# ---------- reading the PGN ----------
def parse_tc(tc):
    """'600' -> (600, 0); '180+2' -> (180, 2); daily games -> (None, 0)."""
    if not tc or "/" in tc:
        return None, 0
    base, _, inc = tc.partition("+")
    try:
        return int(base), int(inc or 0)
    except ValueError:
        return None, 0


def plies_of(pgn):
    game = chesscom.read_pgn(pgn)
    b = game.board()
    out = []
    for node in game.mainline():
        out.append({"board": b.copy(stack=False), "move": node.move, "clock": node.clock()})
        b.push(node.move)
    return out, b


def phase_of(b, ply, was_endgame):
    if was_endgame:
        return "endgame"
    heavy = sum(mine.VAL[p.piece_type] for p in b.piece_map().values() if p.piece_type not in (chess.PAWN, chess.KING))
    queens = len(b.pieces(chess.QUEEN, chess.WHITE)) + len(b.pieces(chess.QUEEN, chess.BLACK))
    if heavy <= 13 or (queens == 0 and heavy <= 20):
        return "endgame"
    return "opening" if ply < 20 else "middlegame"


# ---------- one game ----------
BEST_CP = 0         # Best: nothing lost (chess.com: 0.00), so only Stockfish's move or one exactly as good


def quality(is_best, loss, cp_best, cp_after):
    """Best/Excellent/Good/Inaccuracy/Mistake/Blunder by the win chance the move lost, with chess.com's cut-offs
    (support.chess.com "How are moves classified?"): Best = nothing lost (Stockfish's move, or one within 0.1 pawn of it),
    Excellent up to 2%, Good 2-5%, Inaccuracy 5-10%, Mistake 10-20%, Blunder over 20%. (Chess.com also weighs in the
    players' ratings; this site goes by the moves alone.)"""
    if loss > 20:
        return "blunder"
    if loss > 10:
        return "mistake"
    if loss > 5:
        return "inaccuracy"
    if is_best or max(0, cp_best - cp_after) <= BEST_CP:
        return "best"
    if loss <= 2:
        return "excellent"
    return "good"


BRILL_V = 9   # version of the brilliant rule; stored reviews are relabelled once when it changes


def is_brilliant(p):
    """Like chess.com: a sound sacrifice (see is_sac) that is the best move or close to it (at most 2% win chance below),
    after which you are not worse off (40%+). In a won position it also counts (chess.com gives it there too, e.g. an
    exchange sacrifice that keeps the win), as long as the position stays won (still 90%+ after it); there a cleaner
    win may exist (+15 instead of +9 costs ~2-5%), so up to 5% below the best is fine."""
    if not p.get("sac") or p["wp_after"] < 40 or p["loss"] > (5 if p["wp_after"] >= 90 else 2):
        return False
    # chess.com: "you should not be completely winning even if you hadn't found the move". Read by the engine score
    # this would rule out Rxf6 in GothamChess-souhardo (Bxf6 was +15.7), which chess.com calls brilliant; read by
    # material (already a rook or more up, see is_sac) it matches chess.com on every game checked.
    return p["wp_best"] < WON or p["wp_after"] >= WON


def is_sac(b, m):
    """Material given up on purpose: after the captures settle you have less than before (1+ point) AND at least
    2 points less than your best-holding alternative. So an exchange sacrifice counts (rook for knight: -2 against
    the safe move), and so does leaving a piece to be taken; not taking a free piece does not (you lose nothing)."""
    if b.piece_type_at(m.from_square) == chess.KING:
        return False
    color = b.turn
    before = mine.balance(b, color)
    if before >= 5:
        return False   # already a rook or more up: "completely winning even without the move" (chess.com), so no brilliant
    after = mine.settled_after(b, m, color)
    if after > before - 1 or not offers_piece(b, m):
        return False
    return any(alt != m and mine.settled_after(b, alt, color) >= after + 2 for alt in b.legal_moves)


def _hanging(b, sq, color):
    """The piece of `color` on sq can be won: attacked, and either undefended or attacked by something cheaper."""
    if not b.is_attacked_by(not color, sq):
        return False
    if not b.is_attacked_by(color, sq):
        return True
    v = _VAL.get(b.piece_type_at(sq), 0)
    return any(_VAL.get(b.piece_type_at(a), 99) < v for a in b.attackers(not color, sq))


def offers_piece(b, m):
    """The move offers a PIECE (knight or more), as chess.com's brilliant needs, not just a pawn:
    the moved piece goes where it can be taken and is worth 2+ more than what it took (rook takes knight: the exchange),
    or another piece of yours is left hanging that wasn't before."""
    color = b.turn
    a = b.copy(stack=False)
    a.push(m)
    moved = _VAL.get(b.piece_type_at(m.from_square), 0)
    took = _VAL.get(b.piece_type_at(m.to_square), 0) or (1 if b.is_en_passant(m) else 0)
    if moved >= 3 and a.is_attacked_by(not color, m.to_square) and moved - took >= 2:
        return True
    for sq in a.pieces(chess.KNIGHT, color) | a.pieces(chess.BISHOP, color) | a.pieces(chess.ROOK, color) | a.pieces(chess.QUEEN, color):
        if sq != m.to_square and _hanging(a, sq, color) and not _hanging(b, sq, color):
            return True
    return False


LABEL_V = 3   # version of the label rules; stored reviews are relabelled once when it changes


def relabel_all(r):
    """Apply the current label rules to a stored review from what it stored (sacrifices from the board, no engine)."""
    moves = r["moves"]
    for k, m in enumerate(moves):
        if m["label"] == "book":
            continue
        b = chess.Board(m["fen"])
        mv = chess.Move.from_uci(m["uci"])
        p = dict(m)
        p.setdefault("gap", 0)
        p.setdefault("recapture", False)
        if p["loss"] <= 5 and p["wp_after"] >= 40 and b.piece_type_at(mv.from_square) != chess.KING:
            p["sac"] = is_sac(b, mv)
        p["after_brilliant"] = any(o["label"] == "brilliant" for o in moves[max(0, k - 8):k] if o["color"] == m["color"])
        prev = moves[k - 1] if k and moves[k - 1]["color"] != m["color"] else None
        m["label"] = classify(1, p, prev, 0, b.legal_moves.count())
    for side, col in (("you", r["you"]), ("opp", "b" if r["you"] == "w" else "w")):
        c = Counter(m["label"] for m in moves if m["color"] == col)
        r["stats"][side]["counts"] = {k: c.get(k, 0) for k in LABELS}
    r["stats"]["moments"] = key_moments([m for m in moves if m["color"] == r["you"]])
    r["labels"], r["brill"] = LABEL_V, BRILL_V


def relabel_brilliants(r):
    """Apply the current brilliant rule to a stored review (sacrifices are found from the board alone, no engine)."""
    changed = False
    for k, m in enumerate(r["moves"]):
        if m["label"] == "brilliant" and any(o["label"] == "brilliant" for o in r["moves"][max(0, k - 8):k] if o["color"] == m["color"]):
            m["label"], changed = quality(m["is_best"], m["loss"], m["cp_best"], m["cp_after"]), True
            continue
        if any(o["label"] == "brilliant" for o in r["moves"][max(0, k - 8):k] if o["color"] == m["color"]):
            continue
        if m["label"] in ("book", "miss") or not is_brilliant({**m, "sac": True}):
            if m["label"] == "brilliant":
                m["label"], changed = quality(m["is_best"], m["loss"], m["cp_best"], m["cp_after"]), True
            continue
        b = chess.Board(m["fen"])
        mv = chess.Move.from_uci(m["uci"])
        sac = is_sac(b, mv)
        if sac and m["label"] != "brilliant":
            m["label"], changed = "brilliant", True
        elif not sac and m["label"] == "brilliant":
            m["label"], changed = quality(m["is_best"], m["loss"], m["cp_best"], m["cp_after"]), True
    if changed:
        for side, col in (("you", r["you"]), ("opp", "b" if r["you"] == "w" else "w")):
            mine_ = [m for m in r["moves"] if m["color"] == col]
            c = Counter(m["label"] for m in mine_)
            r["stats"][side]["counts"] = {k: c.get(k, 0) for k in LABELS}
        r["stats"]["moments"] = key_moments([m for m in r["moves"] if m["color"] == r["you"]])
    r["brill"] = BRILL_V
    return changed


WINNING, LOSING, WON = 75, 25, 90   # win chance: a winning / losing position, and "completely winning"


def _outlook(wp):
    return 0 if wp < LOSING else 2 if wp > WINNING else 1


def classify(i, p, prev, book_plies, legal):
    """Chess.com's rules (support.chess.com "How are moves classified?"). p is this ply's record; prev is the
    opponent's previous ply (or None)."""
    if i < book_plies:
        return "book"
    loss = p["loss"]
    # Miss: failing to capitalize on the opponent's mistake: right after it, you give back 10%+ of the chance it gave
    # you (a move that leaves you clearly lost is still a blunder). Chess.com's "winning" cut-off depends on the
    # ratings; tried with a fixed one, this simpler rule matched chess.com's counts better.
    if prev is not None and prev["loss"] >= 10 and prev["label"] in ("mistake", "blunder", "miss") and loss >= 10             and not (loss > 20 and p["wp_after"] < 30):
        return "miss"
    q = quality(p["is_best"], loss, p["cp_best"], p["cp_after"])
    if is_brilliant(p) and not p.get("after_brilliant"):
        return "brilliant"
    # Great: critical to the outcome: the only good move, or the move that turns losing into equal / equal into
    # winning (every other move would leave you a class worse off)
    if q == "best" and p["is_best"] and legal > 1 and not p["recapture"]:
        second = p["wp_best"] - p["gap"]
        if (p["gap"] >= 15 and p["wp_best"] < 92) or _outlook(p["wp_best"]) > _outlook(second):
            return "great"
    return q


def explain(board, m, after, refutation, best_m, best_line):
    """Why a move went wrong, from the board and Stockfish's lines. Names the better move: this is a review."""
    color = board.turn
    out, arrows = [], []
    left, allowed, _ = threat_changes(board, after)
    if left:
        out.append(threat_text(after, left[0], "It doesn't deal with the threat"))
    if allowed:
        out.append(threat_text(after, allowed[0], "It allows"))
    for t in left[:1] + allowed[:1]:
        arrows.append([sq(t[0].from_square), sq(t[0].to_square), "r"])
    shown = list(refutation[:4])  # a review may show the whole line: you are not solving this position now
    end, trade, drawn = play_line(board, m, shown)
    material = balance(board, color) - balance(end, color)
    if shown:
        out.append(f"Stockfish's answer: {after.variation_san(shown)}" + (f", which costs you {material} point{'s' if material != 1 else ''} of material." if material >= 1 else "."))
    if best_m is not None and best_m != m:
        top = board.copy(stack=False)
        top.push(best_m)
        if mobility(top, color) - mobility(after, color) >= 6:
            out.append("It leaves your pieces less active than the better move does.")
        if king_pressure(after, color) - king_pressure(top, color) >= 2:
            out.append("It weakens the squares around your king.")
        arrows.append([sq(best_m.from_square), sq(best_m.to_square), "g"])
    if not out:
        out.append("The difference is positional.")
    arrows[:0] = drawn[:3]
    return out, arrows, material


class Unfinished(Exception):
    """Out of time in this request; `evals` holds the positions done so far (see save_partial), `cps` their evaluations
    from White's side (for the graph the page draws while it waits)."""
    def __init__(self, evals, total, cps=None):
        super().__init__(f"{len(evals)}/{total} positions")
        self.evals, self.total, self.cps = evals, total, cps or []


def _white_cp(b, ev):
    """One position's evaluation from White's side: Stockfish's best line, or the result when the game is over there."""
    if not ev:
        return (-MATE if b.turn == chess.WHITE else MATE) if b.is_checkmate() else 0
    return ev[0][1] if b.turn == chess.WHITE else -ev[0][1]


def _ev_out(ev):
    return None if ev is None else [[m.uci(), cp, [x.uci() for x in pv]] for m, cp, pv in ev]


def _ev_in(ev):
    return None if ev is None else [(chess.Move.from_uci(m), cp, [chess.Move.from_uci(x) for x in pv]) for m, cp, pv in ev]


def take_evals(summary, evals):
    """Evaluations the page's own Stockfish worked out (in the browser), kept as far as they fit the game: each one has
    to be a legal line from that position. The server works out whatever is missing or doesn't fit."""
    plies, final = plies_of(summary["pgn"])
    boards = [p["board"] for p in plies] + [final]
    out = []
    for b, ev in zip(boards, evals if isinstance(evals, list) else []):
        if b.is_game_over():
            out.append(None)
            continue
        lines = []
        try:
            for m, cp, pv in (ev or [])[:2]:
                m = chess.Move.from_uci(m)
                if m not in b.legal_moves:
                    raise ValueError
                walk, line = b.copy(stack=False), []
                for x in [m.uci()] + list(pv or [])[1:30]:
                    x = chess.Move.from_uci(x)
                    if x not in walk.legal_moves:
                        break
                    line.append(x)
                    walk.push(x)
                lines.append((m, max(-MATE, min(MATE, int(cp))), line))
        except (ValueError, TypeError):
            break
        if not lines:
            break
        out.append(lines)
    return out


def _partial_key(user, gid, depth):
    return f"partial:{chesscom.clean_user(user)}:{gid}:{depth}"


def load_partial(user, gid, depth):
    k = _partial_key(user, gid, depth)
    if kv.enabled():
        return kv.get_json(k)
    p = os.path.join(CACHE, "_partial", k.replace(":", "_") + ".json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def save_partial(user, gid, depth, evals):
    k = _partial_key(user, gid, depth)
    data = [_ev_out(e) for e in evals]
    if kv.enabled():
        kv.set_json(k, data)
        return
    p = os.path.join(CACHE, "_partial", k.replace(":", "_") + ".json")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    chesscom.write_json(p, data)


def drop_partial(user, gid, depth):
    k = _partial_key(user, gid, depth)
    if kv.enabled():
        kv.delete(k)
        return
    try:
        os.remove(os.path.join(CACHE, "_partial", k.replace(":", "_") + ".json"))
    except OSError:
        pass


def analyse_game(summary, depth="quick", progress=None, deadline=None, done=None):
    """deadline: stop with Unfinished when time.time() passes it. done: evals from an earlier, unfinished request."""
    nodes = NODES[depth]
    plies, final = plies_of(summary["pgn"])
    n = len(plies)
    evals = [_ev_in(e) for e in (done or [])][:n + 1]   # for every position, (lines) from the mover's view
    board_at = lambda i: plies[i]["board"] if i < n else final
    device_need([board_at(i) for i in range(len(evals), n + 1)], nodes, 2)
    for i in range(len(evals), n + 1):
        if deadline and time.time() > deadline:
            raise Unfinished(evals, n + 1, [_white_cp(board_at(k), e) for k, e in enumerate(evals)])
        b = board_at(i)
        if b.is_game_over():
            evals.append(None)
        else:
            evals.append(ENGINE.lines(b, nodes, multipv=2))
        if progress:
            progress(i + 1, n + 1, _white_cp(b, evals[i]))

    base, inc = parse_tc(summary.get("time_control"))
    you = chess.WHITE if summary["you_white"] else chess.BLACK
    book = summary.get("book_plies", 0)
    out, prev_by_color, last_clock = [], {}, {chess.WHITE: base, chess.BLACK: base}
    endgame = False
    deep_checks = 0
    for i, p in enumerate(plies):
        b, m = p["board"], p["move"]
        lines = evals[i] or []
        best_m, best_cp, best_pv = lines[0] if lines else (m, 0, [m])
        own = next((l for l in lines if l[0] == m), None)
        nxt = evals[i + 1]
        if own is not None:
            after_cp = own[1]
            refutation = list(own[2][1:])
        elif nxt is None:
            a = b.copy(stack=False)
            a.push(m)
            after_cp = MATE if a.is_checkmate() else 0
            refutation = []
        else:
            after_cp = -nxt[0][1]
            refutation = list(nxt[0][2])
        if m == best_m:
            after_cp = max(after_cp, best_cp)
        second = lines[1][1] if len(lines) > 1 else None
        wp_best, wp_after = win_pct(best_cp), win_pct(after_cp)
        a = b.copy(stack=False)
        a.push(m)
        phase = phase_of(b, i, endgame)
        endgame = phase == "endgame"
        prev = out[i - 1] if i else None
        rec = {
            "ply": i, "san": b.san(m), "uci": m.uci(), "color": "w" if b.turn else "b", "fen": b.fen(),
            "best_uci": best_m.uci(), "best_san": b.san(best_m), "best_line": b.variation_san(best_pv[:6]) if best_pv else "",
            "cp_best": best_cp, "cp_after": after_cp, "white_cp": after_cp if b.turn else -after_cp,
            "wp_best": round(wp_best, 1), "wp_after": round(wp_after, 1),
            "loss": round(max(0.0, wp_best - wp_after), 1), "cpl": max(0, clip(best_cp) - clip(after_cp)),
            "gap": round(wp_best - win_pct(second), 1) if second is not None else 0,
            "is_best": m == best_m, "phase": phase,
            "recapture": bool(prev and b.is_capture(m) and plies[i - 1]["board"].is_capture(plies[i - 1]["move"]) and plies[i - 1]["move"].to_square == m.to_square),
        }
        if m == best_m:
            rec["loss"], rec["cpl"] = 0.0, 0
        if rec["loss"] <= 15 and rec["wp_after"] >= 30 and b.piece_type_at(m.from_square) != chess.KING and i >= book:
            rec["sac"] = is_sac(b, m)
            if rec["sac"] and not is_brilliant(rec) and rec["loss"] <= 15 and deep_checks < 3:
                # A sacrifice needs depth to see: the quick search often thinks it a little worse than it is.
                # Look again ~4x deeper (a few per game at most) before calling it a slip.
                deep_checks += 1
                try:
                    bc = ENGINE.lines(b, SAC_NODES, multipv=1)[0][1]
                    ac = MATE if a.is_checkmate() else (0 if a.is_game_over() else -ENGINE.lines(a, SAC_NODES, multipv=1)[0][1])
                    l2 = round(max(0.0, win_pct(bc) - win_pct(ac)), 1)
                    if l2 < rec["loss"]:
                        rec.update(cp_best=bc, cp_after=ac, white_cp=ac if b.turn else -ac, wp_best=round(win_pct(bc), 1),
                                   wp_after=round(win_pct(ac), 1), loss=l2, cpl=max(0, clip(bc) - clip(ac)))
                except Exception:
                    pass
        legal = b.legal_moves.count()
        # one brilliant per combination: the follow-up moves of a sacrifice that already got it are great or best
        rec["after_brilliant"] = any(o["label"] == "brilliant" for o in out[-8:] if o["color"] == rec["color"])
        rec["label"] = classify(i, rec, prev, book, legal)
        rec.pop("after_brilliant", None)
        rec.pop("sac", None)
        rec["acc"] = round(100.0 if rec["label"] == "book" else move_accuracy(rec["loss"]), 1)
        # clocks
        if p["clock"] is not None and base:
            spent = (last_clock[b.turn] or base) - p["clock"] + inc
            rec["clock"], rec["spent"] = round(p["clock"], 1), round(max(0.0, spent), 1)
            last_clock[b.turn] = p["clock"]
        if rec["label"] in BAD and rec["label"] != "inaccuracy":
            why, arrows, material = explain(b, m, a, refutation, best_m, best_pv)
            rec["why"], rec["arrows"], rec["material"] = why, arrows, material
        out.append(rec)

    return {"version": VERSION, "labels": LABEL_V, "brill": BRILL_V, "depth": depth, "nodes": nodes, "game": {k: v for k, v in summary.items() if k != "pgn"},
            "pgn": summary["pgn"], "moves": out, "you": "w" if you else "b", "stats": game_stats(out, summary, base, inc)}


def side_stats(moves, color):
    mine_ = [m for m in moves if m["color"] == color]
    played = [m for m in mine_ if m["label"] != "book"]
    acpl = round(sum(m["cpl"] for m in played) / len(played)) if played else None
    counts = Counter(m["label"] for m in mine_)
    phases = {}
    for ph in ("opening", "middlegame", "endgame"):
        pm = [m for m in mine_ if m["phase"] == ph]
        pp = [m for m in pm if m["label"] != "book"]
        if pm:
            pa = round(sum(m["cpl"] for m in pp) / len(pp)) if pp else 0
            phases[ph] = {"moves": len(pm), "accuracy": side_accuracy(moves, color, lambda m, ph=ph: m["phase"] == ph), "acpl": pa,
                          "rating": play_rating(pm, least=4)}
    return {"accuracy": side_accuracy(moves, color), "acpl": acpl, "rating": play_rating(mine_),
            "counts": {k: counts.get(k, 0) for k in LABELS}, "phases": phases}


def habits(moves, color):
    """Rule-of-thumb checks for your play, each {key, title, ok, text}."""
    plies, final = None, None
    mine_ = [m for m in moves if m["color"] == color]
    out = []
    boards = [chess.Board(m["fen"]) for m in mine_]
    white = color == "w"
    home_minor = [chess.B1, chess.G1, chess.C1, chess.F1] if white else [chess.B8, chess.G8, chess.C8, chess.F8]
    castled_at = next((k + 1 for k, m in enumerate(mine_) if m["san"].startswith("O-O")), None)
    if len(mine_) >= 12:
        out.append({"key": "castle", "title": "Castle early", "ok": bool(castled_at and castled_at <= 12),
                    "text": f"Castled on move {castled_at}." if castled_at else "You never castled."})
    if len(mine_) >= 10:
        b = boards[9]
        undeveloped = [sq(s) for s in home_minor if (p := b.piece_at(s)) and p.color == (color == "w") and p.piece_type in (chess.KNIGHT, chess.BISHOP)]
        out.append({"key": "develop", "title": "Develop knights and bishops", "ok": len(undeveloped) <= 1,
                    "text": "By move 10 your minor pieces were out." if len(undeveloped) <= 1 else f"On move 10 pieces were still at home on {', '.join(undeveloped)}."})
    if len(mine_) >= 6:
        b = boards[5]
        cent = [s for s in (chess.D4, chess.E4, chess.D5, chess.E5, chess.C4, chess.C5)
                if (p := b.piece_at(s)) and p.piece_type == chess.PAWN and p.color == white]
        out.append({"key": "centre", "title": "Claim the centre", "ok": bool(cent),
                    "text": "You put a pawn in the centre early." if cent else "No pawn of yours reached the centre in the first 6 moves."})
    early_q = [k + 1 for k, m in enumerate(mine_[:6]) if m["san"].startswith("Q") and "x" not in m["san"]]
    out.append({"key": "queen", "title": "Don't bring the queen out early", "ok": not early_q,
                "text": f"Queen moved on move {early_q[0]} before the other pieces were out." if early_q else "Your queen stayed back in the opening."})
    loose = [m for m in mine_ if m.get("material", 0) >= 2]
    out.append({"key": "loose", "title": "Keep pieces protected", "ok": not loose,
                "text": f"{len(loose)} move{'s' if len(loose) != 1 else ''} lost material to a simple line." if loose else "You never dropped material to a simple line."})
    return out


def game_stats(moves, summary, base, inc):
    color = "w" if summary["you_white"] else "b"
    you, opp = side_stats(moves, color), side_stats(moves, "b" if color == "w" else "w")
    mine_ = [m for m in moves if m["color"] == color]
    t_fast = max(1.5, min(10.0, (base or 600) / 120))
    trouble = max(10.0, (base or 600) * 0.1)
    fast = [m["ply"] for m in mine_ if m["label"] in ("mistake", "blunder", "miss") and m.get("spent") is not None
            and m["spent"] < t_fast and m.get("clock", 0) > trouble]
    in_trouble = [m["ply"] for m in mine_ if m.get("clock") is not None and m["clock"] < trouble]
    trouble_errors = [m["ply"] for m in mine_ if m.get("clock") is not None and m["clock"] < trouble and m["label"] in ("mistake", "blunder", "miss")]
    spent = [m["spent"] for m in mine_ if m.get("spent") is not None]
    # converting: the first time you stood clearly better, and whether it held
    peak = next((m for m in mine_ if m["wp_best"] >= 80), None)
    thrown = None
    if peak and summary["outcome"] != "win":
        thrown = next((m for m in mine_ if m["ply"] >= peak["ply"] and m["loss"] >= 10), None)
    book_exit = summary.get("book_plies", 0)
    return {"you": you, "opp": opp, "fast_errors": fast, "time_trouble": in_trouble[:1], "trouble_errors": trouble_errors,
            "avg_spent": round(sum(spent) / len(spent), 1) if spent else None, "fast_threshold": t_fast,
            "had_win": bool(peak), "threw_win": thrown["ply"] if thrown else None, "book_exit": book_exit,
            "habits": habits(moves, color), "moments": key_moments(mine_)}


def key_moments(mine_):
    bad = [m for m in mine_ if m["label"] in BAD]
    bad.sort(key=lambda m: -m["loss"])
    good = [m for m in mine_ if m["label"] in ("brilliant", "great")]
    return {"worst": [m["ply"] for m in bad[:5]], "best": [m["ply"] for m in good[:3]]}


# ---------- cache and queue ----------
def path_for(user, gid):
    return os.path.join(CACHE, chesscom.clean_user(user), f"{gid}.json")


def _upgrade(user, gid, r):
    """Bring a stored review up to the current rules that need no engine (once; saved back)."""
    if (r.get("labels") != LABEL_V or r.get("brill") != BRILL_V) and r.get("moves") and r.get("stats"):
        relabel_all(r)
        try:
            store(user, gid, r)
        except Exception:
            pass
    return refresh_ratings(r)


def load(user, gid):
    if kv.enabled():
        r = kv.get_json(f"review:{chesscom.clean_user(user)}:{gid}")
        return _upgrade(user, gid, r) if r and r.get("version") == VERSION else None
    p = path_for(user, gid)
    for attempt in range(3):
        if not os.path.exists(p):
            return None
        try:
            with open(p, encoding="utf-8") as f:
                r = json.load(f)
        except (OSError, ValueError):   # caught mid-save on Windows: try again in a moment
            time.sleep(0.1)
            continue
        return _upgrade(user, gid, r) if r.get("version") == VERSION else None
    return None


def store(user, gid, r):
    if kv.enabled():
        u = chesscom.clean_user(user)
        kv.set_json(f"review:{u}:{gid}", r)
        kv.add(f"reviews:{u}", gid)
        if not str(gid).startswith(("play-", "pgn-")):   # only games the report counts make it out of date
            kv.cmd("SET", f"reviews_t:{u}", str(time.time()))
        return
    p = path_for(user, gid)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if not chesscom.write_json(p, r):
        raise OSError("could not save the review (the file is in use); try again")


class Queue:
    def __init__(self):
        self.lock = threading.Lock()
        self.jobs = []                     # [(user, summary, depth)]
        self.current = None                # {"id", "done", "total"}
        self.errors = {}
        self.thread = None
        self.inline = False                # serverless: no thread, the request does the work (inline_run)

    def inline_run(self, user, summaries, depth="quick", budget=None):
        # budget: seconds this request may spend (a short one hands back the graph sooner, for the live review page)
        """Review the first game that needs it within this request; the rest come back as `queued` for the page to resend."""
        import time as _t
        budget = budget or float(os.environ.get("REVIEW_BUDGET") or 40)
        t0, todo = _t.time(), []
        for s in summaries:
            r = load(user, s["id"])
            if not (r and (r["depth"] == depth or r["depth"] == "deep")):
                todo.append(s)
        done, current = 0, None
        while todo and _t.time() - t0 < budget * 0.8:
            s = todo[0]
            try:
                r = analyse_game(s, depth, deadline=t0 + budget, done=load_partial(user, s["id"], depth))
            except Unfinished as u:   # carry on in the next request, from where this one stopped
                save_partial(user, s["id"], depth, u.evals)
                current = {"id": s["id"], "done": len(u.evals), "total": u.total, "depth": depth, "cps": u.cps}
                break
            except Exception as e:
                self.errors[s["id"]] = f"{type(e).__name__}: {e}"
            else:
                store(user, s["id"], r)
                drop_partial(user, s["id"], depth)
            todo.pop(0)
            done += 1
        return {"added": done, "current": current, "queued": [s["id"] for s in todo], "errors": dict(self.errors), "inline": True}

    def add(self, user, summaries, depth="quick", first=False):
        """first: put these ahead of the waiting games (a game you just played, waiting for its coach review)."""
        user = chesscom.clean_user(user)
        added = 0
        with self.lock:
            queued = {(u, s["id"]) for u, s, _ in self.jobs}
            for s in summaries:
                r = load(user, s["id"])
                if (user, s["id"]) in queued or (r and (r["depth"] == depth or r["depth"] == "deep")):
                    continue
                if first:
                    self.jobs.insert(added, (user, s, depth))
                else:
                    self.jobs.append((user, s, depth))
                added += 1
            if not self.inline and (self.thread is None or not self.thread.is_alive()):
                self.thread = threading.Thread(target=self.run, daemon=True)
                self.thread.start()
        return added

    def run(self):
        while True:
            with self.lock:
                if not self.jobs:
                    self.current = None
                    return
                user, s, depth = self.jobs.pop(0)
                self.current = {"id": s["id"], "done": 0, "total": 1, "depth": depth, "cps": []}

            def prog(done, total, cp=None):
                self.current.update(done=done, total=total)
                self.current["cps"].append(cp)
            try:
                store(user, s["id"], analyse_game(s, depth, prog, done=load_partial(user, s["id"], depth)))
                drop_partial(user, s["id"], depth)
            except Exception as e:  # keep the queue going; the game shows the error
                self.errors[s["id"]] = f"{type(e).__name__}: {e}"

    def status(self):
        with self.lock:
            return {"current": dict(self.current, cps=list(self.current.get("cps") or [])) if self.current else None,
                    "queued": [s["id"] for _, s, _ in self.jobs], "errors": dict(self.errors)}


QUEUE = Queue()


def reviewed(user, play=False):
    """Your reviewed chess.com games. Games played here against Stockfish ("play-" ids) only with play=True,
    so they don't mix into the rating report."""
    folder = os.path.join(CACHE, chesscom.clean_user(user))
    out = []
    if kv.enabled():   # all of them in a few round trips, not one per game
        u = chesscom.clean_user(user)
        gids = [g for g in kv.members(f"reviews:{u}") if play or not g.startswith(("play-", "pgn-"))]
        for gid, r in zip(gids, kv.get_many_json([f"review:{u}:{g}" for g in gids])):
            if r and r.get("version") == VERSION:
                out.append(_upgrade(user, gid, r))
    elif os.path.isdir(folder):
        for f in os.listdir(folder):
            if f.endswith(".json") and (play or not f.startswith(("play-", "pgn-"))):
                r = load(user, f[:-5])
                if r:
                    out.append(r)
    out.sort(key=lambda r: -r["game"]["end"])
    return out


def reviews_stamp(user):
    """Changes whenever a game that counts (not play-/pgn-) is reviewed or relabelled: for caches built from reviewed()."""
    u = chesscom.clean_user(user)
    if kv.enabled():
        return kv.cmd("GET", f"reviews_t:{u}")
    folder = os.path.join(CACHE, u)
    try:
        return str(max((e.stat().st_mtime for e in os.scandir(folder) if e.name.endswith(".json")), default=0))
    except OSError:
        return None


def light(r):
    """What the games list needs about a reviewed game."""
    s = r["stats"]
    return {"accuracy": s["you"]["accuracy"], "opp_accuracy": s["opp"]["accuracy"], "rating": s["you"]["rating"],
            "counts": s["you"]["counts"], "depth": r["depth"], "threw_win": s["threw_win"] is not None,
            "fast_errors": len(s["fast_errors"])}


# ---------- report across games ----------
AREAS = [
    ("blunders", "Blunders", "Big one-move errors: mistakes and blunders that hand over the game."),
    ("time", "Time use", "Errors made too fast, or in time trouble."),
    ("tactics", "Tactics", "Finding the one good move when there is only one, and punishing your opponent's errors."),
    ("converting", "Converting", "Turning a winning position into a win."),
    ("openings", "Openings", "Your first ten moves: how much you lose before the middlegame starts."),
]


def area_moves(r):
    """For each area, the plies of your moves that belong to it (as a set), for one reviewed game."""
    you = r["you"]
    mine_ = [m for m in r["moves"] if m["color"] == you]
    s = r["stats"]
    fast = set(s["fast_errors"]) | set(s["trouble_errors"])
    peak = next((m["ply"] for m in mine_ if m["wp_best"] >= 80), None)
    return {
        "blunders": {m["ply"] for m in mine_ if m["label"] in ("mistake", "blunder")},
        "time": fast,
        "tactics": {m["ply"] for m in mine_ if (m["gap"] >= 15 or m["label"] == "miss") and m["loss"] > 5},
        "converting": {m["ply"] for m in mine_ if peak is not None and m["ply"] >= peak and m["wp_best"] >= 70 and m["loss"] > 5},
        "openings": {m["ply"] for m in mine_ if m["ply"] < 20 and m["label"] != "book" and m["loss"] > 5},
    }


REPORT_VERSION = 4   # bump when the report's rules change, so saved reports are rebuilt


def _reviews_stamp(user):
    """Changes whenever a review is added or redone: (number of reviews, time of the latest one)."""
    u = chesscom.clean_user(user)
    if kv.enabled():
        return [len([g for g in kv.members(f"reviews:{u}") if not g.startswith(("play-", "pgn-"))]), kv.cmd("GET", f"reviews_t:{u}") or ""]
    folder = os.path.join(CACHE, u)
    if not os.path.isdir(folder):
        return [0, 0]
    files = [os.path.join(folder, f) for f in os.listdir(folder) if f.endswith(".json") and not f.startswith(("play-", "pgn-"))]
    return [len(files), max((os.path.getmtime(f) for f in files), default=0)]


def saved_report(user, games=None, target=None, current=None):
    """The report, rebuilt only when your reviews, goal or rating changed; otherwise the saved copy (it loads every
    review to build, so this saves a lot of work, and the database's request quota on the website)."""
    u = chesscom.clean_user(user)
    sig = json.dumps([REPORT_VERSION, VERSION, sorted(games or []), target, current, _reviews_stamp(u)])
    key = f"report:{u}"
    path = os.path.join(CACHE, "_reports", f"{u}.json")
    try:
        old = kv.get_json(key) if kv.enabled() else json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        old = None
    if old and old.get("sig") == sig:
        return dict(old["report"], saved=True)
    rep = report(u, games, target, current)
    try:
        if kv.enabled():
            kv.set_json(key, {"sig": sig, "report": rep})
        else:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            chesscom.write_json(path, {"sig": sig, "report": rep})
    except Exception:   # saving is only a shortcut
        pass
    return rep


def report(user, games=None, target=None, current=None):
    rs = reviewed(user)
    if games:
        keep = {g for g in games}
        rs = [r for r in rs if r["game"]["id"] in keep]
    if not rs:
        return {"games": 0}
    you_moves = []
    per_area = defaultdict(set)
    for r in rs:
        ym = [m for m in r["moves"] if m["color"] == r["you"] and m["label"] != "book"]
        you_moves += [(r["game"]["id"], m) for m in ym]
        for k, plies in area_moves(r).items():
            per_area[k] |= {(r["game"]["id"], p) for p in plies}
    n = len(you_moves)
    total_cpl = sum(m["cpl"] for _, m in you_moves)
    acpl = total_cpl / n if n else 0
    # across games: your accuracy game by game (weighted by moves, as the report shows it), mapped to a rating. Running the
    # per-game formula over hundreds of moves at once would let a handful of blunders drag the harmonic mean down.
    wacc = [(len([m for m in r["moves"] if m["color"] == r["you"] and m["label"] != "book"]), r["stats"]["you"].get("accuracy"))
            for r in rs]
    wacc = [(k, a) for k, a in wacc if k and a is not None]
    est = (int(acc_rating(sum(k * a for k, a in wacc) / sum(k for k, _ in wacc)) / 10) * 10 if wacc else None) or est_rating(acpl)
    normal = sorted(m["cpl"] for _, m in you_moves)
    typical = normal[len(normal) // 2] if normal else 0

    outcome = Counter(r["game"]["outcome"] for r in rs)
    counts = Counter()
    for r in rs:
        counts.update(r["stats"]["you"]["counts"])
    games_n = len(rs)

    def cost(keys):
        """Rating points these moves cost: ACPL if each had been an ordinary move for you, through the curve."""
        saved = sum(max(0, m["cpl"] - typical) for gid, m in you_moves if (gid, m["ply"]) in keys)
        new = (total_cpl - saved) / n if n else 0
        return math.exp(K_ACPL * (acpl - new))   # multiplier on rating

    base = current or est
    areas = []
    for key, title, about in AREAS:
        keys = per_area[key]
        mult = cost(keys)
        gain = int(round(base * (mult - 1)))
        areas.append({"key": key, "title": title, "about": about, "count": len(keys), "per_game": round(len(keys) / games_n, 2),
                      "points": gain, "score": area_score(key, rs)})
    areas.sort(key=lambda a: -a["points"])

    phases = defaultdict(list)
    for r in rs:
        for ph, v in r["stats"]["you"]["phases"].items():
            if v["acpl"] is not None and v["rating"]:
                phases[ph].append((v["moves"], v["acpl"], v["accuracy"] or 0))
    phase_out = {}
    for ph, vals in phases.items():
        mv = sum(v[0] for v in vals)
        pa = sum(v[0] * v[1] for v in vals) / mv
        pacc = sum(v[0] * v[2] for v in vals) / mv
        phase_out[ph] = {"acpl": round(pa), "rating": int(acc_rating(pacc) / 10) * 10, "accuracy": round(pacc, 1)}

    openings = defaultdict(lambda: {"games": 0, "score": 0.0, "acc": [], "book": [], "white": 0})
    for r in rs:
        g = r["game"]
        o = openings[(g["opening"] or "Unknown", "w" if g["you_white"] else "b")]
        o["games"] += 1
        o["score"] += {"win": 1, "draw": 0.5}.get(g["outcome"], 0)
        o["acc"].append(r["stats"]["you"]["phases"].get("opening", {}).get("accuracy") or 0)
        o["book"].append(g.get("book_plies", 0))
    open_out = [{"name": k[0], "color": k[1], "games": v["games"], "score": round(100 * v["score"] / v["games"]),
                 "accuracy": round(sum(v["acc"]) / len(v["acc"]), 1), "book": round(sum(v["book"]) / len(v["book"]) / 2, 1)}
                for k, v in openings.items()]
    open_out.sort(key=lambda o: (-o["games"], o["name"]))

    trend = [{"end": r["game"]["end"], "elo": r["game"]["you_elo"], "acc": r["stats"]["you"]["accuracy"],
              "rating": r["stats"]["you"]["rating"], "outcome": r["game"]["outcome"]} for r in reversed(rs)]

    out = {
        "games": games_n, "moves": n, "acpl": round(acpl), "est_rating": est, "current": current,
        "accuracy": accuracy([m["acc"] for _, m in you_moves if not _forced(m)]),
        "record": {"win": outcome["win"], "draw": outcome["draw"], "loss": outcome["loss"]},
        "counts": {k: counts.get(k, 0) for k in LABELS}, "per_game": {k: round(counts.get(k, 0) / games_n, 2) for k in LABELS},
        "areas": areas, "phases": phase_out, "openings": open_out[:12], "trend": trend,
        "brief": brief(areas, phase_out, counts, games_n, rs),
    }
    if target:
        every = set().union(*per_area.values())  # areas share moves, so their points cannot simply be added
        out["plan"] = plan(areas, base, int(target), rs, int(round(base * (cost(every) - 1))))
    return out


def area_score(key, rs):
    """0-100 for each area, from your own numbers."""
    yours = [(r, [m for m in r["moves"] if m["color"] == r["you"] and m["label"] != "book"]) for r in rs]
    if key == "blunders":
        moves = sum(len(ms) for _, ms in yours) or 1
        bad = sum(1 for _, ms in yours for m in ms if m["label"] in ("mistake", "blunder"))
        return int(max(0, 100 - 100 * bad / moves * 4))
    if key == "time":
        errs = sum(1 for _, ms in yours for m in ms if m["label"] in ("mistake", "blunder", "miss")) or 1
        fast = sum(len(r["stats"]["fast_errors"]) + len(r["stats"]["trouble_errors"]) for r, _ in yours)
        return int(max(0, 100 - 100 * fast / errs))
    if key == "tactics":
        chances = [m for _, ms in yours for m in ms if m["gap"] >= 15]
        found = sum(1 for m in chances if m["loss"] <= 5)
        return int(100 * found / len(chances)) if chances else 100
    if key == "converting":
        had = [r for r, _ in yours if r["stats"]["had_win"]]
        won = sum(1 for r in had if r["game"]["outcome"] == "win")
        return int(100 * won / len(had)) if had else 100
    if key == "openings":
        acc = [r["stats"]["you"]["phases"].get("opening", {}).get("accuracy") for r, _ in yours]
        acc = [a for a in acc if a is not None]
        return int(sum(acc) / len(acc)) if acc else 100
    return 0


def brief(areas, phases, counts, n, rs):
    """A few plain sentences, all from the numbers above."""
    out = []
    top = areas[0]
    if top["points"] > 0:
        out.append(f"Your biggest leak is {top['title'].lower()}: about {top['points']} rating points by this estimate ({top['count']} moves in {n} games).")
    worst_phase = min(phases.items(), key=lambda kv: kv[1]["rating"] or 0)[0] if phases else None
    best_phase = max(phases.items(), key=lambda kv: kv[1]["rating"] or 0)[0] if phases else None
    if worst_phase and best_phase and worst_phase != best_phase:
        out.append(f"You play the {best_phase} best and the {worst_phase} worst.")
    bl = counts.get("blunder", 0) / n
    out.append(f"You make {bl:.1f} blunders and {counts.get('mistake', 0) / n:.1f} mistakes per game.")
    thrown = sum(1 for r in rs if r["stats"]["threw_win"] is not None)
    if thrown:
        out.append(f"{thrown} of {n} games were winning for you at some point and not won.")
    return out


DRILLS = {
    "blunders": ("Fix your blunders", "fix", "Replay the positions where you blundered and find a move that holds."),
    "time": ("Spot the trap", "trap", "Two moves, one of them is the one you played. Pick the safe one, slowly."),
    "tactics": ("Missed chances", "chances", "Positions where only one move worked, or your opponent had just erred."),
    "converting": ("Finish it", "finish", "Start from a winning position you did not win, and win it against the model."),
    "openings": ("Opening repair", "openings", "Your openings, from where you left the book, plus the matching lesson."),
}


def plan(areas, current, target, rs, total):
    gap = target - current
    steps = []
    for a in areas:
        title, kind, text = DRILLS[a["key"]]
        n = sum(1 for d in drills_from(rs) if d["kind"] == kind) if kind != "openings" else None
        steps.append({"area": a["key"], "title": title, "kind": kind, "text": text, "points": a["points"], "available": n})
    daily = [s for s in steps if s["points"] > 0][:3] or steps[:2]
    for i, s in enumerate(daily):
        s["minutes"] = [15, 10, 10][i]
    return {"target": target, "current": current, "gap": gap, "reachable": total,
            "verdict": ("Fixing the leaks below would be worth about the gap, by this estimate." if total >= gap > 0
                        else "You are already there, by this estimate." if gap <= 0
                        else "The leaks found so far cover part of the gap; the rest is general strength."),
            "daily": daily, "all": steps}


# ---------- drills ----------
def drills_from(rs):
    out = []
    for r in rs:
        g = r["game"]
        mine_ = [m for m in r["moves"] if m["color"] == r["you"]]
        for m in mine_:
            base = {"game": g["id"], "fen": m["fen"], "played": m["uci"], "played_san": m["san"], "best": m["best_uci"],
                    "best_san": m["best_san"], "line": m["best_line"], "loss": m["loss"], "ply": m["ply"], "end": g["end"],
                    "opp": g["opp"], "why": m.get("why", []), "label": m["label"], "phase": m["phase"]}
            if m["label"] in ("mistake", "blunder"):
                out.append(dict(base, kind="fix"))
                if m["loss"] >= 15:
                    out.append(dict(base, kind="trap"))
            if m["label"] == "miss" or (m["gap"] >= 15 and m["loss"] > 5):
                out.append(dict(base, kind="chances"))
        thrown = r["stats"]["threw_win"]
        if thrown is not None:
            m = r["moves"][thrown]
            out.append({"game": g["id"], "fen": m["fen"], "kind": "finish", "wp": m["wp_best"], "ply": thrown,
                        "end": g["end"], "opp": g["opp"], "label": m["label"], "played_san": m["san"]})
    return out


def drills(user):
    rs = reviewed(user)
    ds = drills_from(rs)
    ds.sort(key=lambda d: (-d.get("loss", 0), -d["end"]))
    return ds


# ---------- "what if": play on from a review position against Stockfish at a chosen rating ----------
PLAY_ENGINE = Engine(threads=1, hash_mb=32)
SF_MIN_ELO = 1320  # Stockfish's own UCI_Elo cannot go lower


def bot_move(fen, moves, elo, rng=None):
    """A move for the side to move at roughly `elo`. From 1320 up, Stockfish's own strength limit does it.
    Below that, a weak search picks among its top lines with a softmax whose temperature grows as the rating
    falls, so it makes the kind of errors weaker players make. Both are approximations."""
    import random
    rng = rng or random.Random()
    b = chess.Board(fen)
    for u in moves or []:
        b.push_uci(u)
    if b.is_game_over():
        raise ValueError("the game is over")
    elo = max(100, min(3000, int(elo or 1500)))
    e = PLAY_ENGINE
    if DEVICE.get() is not None:
        if elo >= SF_MIN_ELO:
            m = device_play(b, elo)
        else:
            cand = [(mv, cp) for mv, cp, _ in ENGINE.lines(b, 20_000, multipv=min(6, b.legal_moves.count()))]
            temp = 40 + (SF_MIN_ELO - elo) * 0.3
            top = cand[0][1]
            w = [math.exp(max(-50.0, (cp - top) / temp)) for _, cp in cand]
            m = rng.choices([c[0] for c in cand], weights=w)[0]
        e = None
    if e is not None:
        with e.lock:
            e._open()
            if elo >= SF_MIN_ELO:
                e.e.configure({"UCI_LimitStrength": True, "UCI_Elo": elo, "Skill Level": 20})
                res = e.e.play(b, chess.engine.Limit(time=0.25))
                m = res.move
            else:
                e.e.configure({"UCI_LimitStrength": False, "Skill Level": 0})
                infos = e.e.analyse(b, chess.engine.Limit(nodes=20_000), multipv=min(6, b.legal_moves.count()))
                if isinstance(infos, dict):
                    infos = [infos]
                cand = [(i["pv"][0], i["score"].pov(b.turn).score(mate_score=MATE)) for i in infos if i.get("pv")]
                temp = 40 + (SF_MIN_ELO - elo) * 0.3          # centipawns: about 270 at 550
                top = cand[0][1]
                w = [math.exp(max(-50.0, (cp - top) / temp)) for _, cp in cand]
                m = rng.choices([c[0] for c in cand], weights=w)[0]
    san = b.san(m)
    b.push(m)
    ev = None
    if not b.is_game_over():
        ev = ENGINE.lines(b, 150_000, multipv=1)[0][1]
        ev = ev if b.turn == chess.WHITE else -ev
    state = "checkmate" if b.is_checkmate() else "draw" if b.is_game_over(claim_draw=True) else None
    return {"uci": m.uci(), "san": san, "white_cp": ev, "state": state, "strength": "stockfish-limit" if elo >= SF_MIN_ELO else "softmax"}


def eval_position(fen, moves):
    b = chess.Board(fen)
    for u in moves or []:
        b.push_uci(u)
    if b.is_checkmate():
        return {"white_cp": (-MATE if b.turn == chess.WHITE else MATE), "state": "checkmate"}
    if b.is_game_over(claim_draw=True):
        return {"white_cp": 0, "state": "draw"}
    cp = ENGINE.lines(b, 150_000, multipv=1)[0][1]
    return {"white_cp": cp if b.turn == chess.WHITE else -cp, "state": None}


ANALYSIS_ENGINE = Engine(threads=4, hash_mb=128)
ANALYSIS_NODES = {"fast": 400_000, "deep": 3_000_000}
ANALYSIS_TIME = {"fast": 1.5, "deep": float(os.environ.get("DEEP_SECONDS") or 6)}   # whichever comes first, nodes or seconds
_latest = {}   # browser tab -> its newest request, so positions you've already stepped past are skipped


def analysis(fen, multipv=3, depth="fast", tab=None):
    """The analysis board: Stockfish's top lines for any position, evals from White's side (mate as +-(10000 - n)).
    tab: the browser tab asking; while it waits its turn, a newer request from the same tab makes this one return stale."""
    b = chess.Board(fen)
    if not b.is_valid():
        raise ValueError("That position is not legal.")
    if b.is_checkmate():
        return {"white_cp": -MATE if b.turn == chess.WHITE else MATE, "state": "checkmate", "lines": []}
    if b.is_game_over(claim_draw=False):
        return {"white_cp": 0, "state": "stalemate" if b.is_stalemate() else "draw", "lines": []}
    multipv = max(1, min(5, int(multipv or 3), b.legal_moves.count()))
    depth = depth if depth in ANALYSIS_NODES else "fast"
    if DEVICE.get() is not None:   # the page's engine (it caps the time a search may take)
        lines = []
        for m, cp, pv in ENGINE.lines(b, ANALYSIS_NODES[depth], multipv=multipv):
            wcp = cp if b.turn == chess.WHITE else -cp
            x, sans = b.copy(stack=False), []
            for mv in pv[:14]:
                sans.append(x.san(mv))
                x.push(mv)
            mate = (MATE - abs(wcp)) * (1 if wcp > 0 else -1) if abs(wcp) >= MATE - 500 else None
            lines.append({"uci": [mv.uci() for mv in pv[:14]], "san": sans, "white_cp": wcp, "mate": mate})
        return {"white_cp": lines[0]["white_cp"] if lines else 0, "state": None, "lines": lines, "depth": 0}
    me = object()
    if tab:
        _latest[str(tab)[:40]] = me
        if len(_latest) > 2000:
            _latest.clear()
            _latest[str(tab)[:40]] = me
    e = ANALYSIS_ENGINE
    with e.lock:
        if tab and _latest.get(str(tab)[:40]) is not me:
            return {"stale": True}
        e._open()
        try:
            limit = chess.engine.Limit(nodes=ANALYSIS_NODES[depth], time=ANALYSIS_TIME[depth])
            with e.e.analysis(b, limit, multipv=multipv) as an:
                for _ in an:   # an update per depth: give up as soon as the same tab asks about another position
                    if tab and _latest.get(str(tab)[:40]) is not me:
                        an.stop()
                        break
                an.wait()
                infos = [dict(x) for x in an.multipv]
            if tab and _latest.get(str(tab)[:40]) is not me:
                return {"stale": True}
        except chess.engine.EngineTerminatedError:
            e.e = None
            raise
    if isinstance(infos, dict):
        infos = [infos]
    lines = []
    for i in infos:
        pv = i.get("pv") or []
        if not pv:
            continue
        if "score" not in i:
            continue
        s = i["score"].white()
        if s.is_mate():
            n = s.mate()
            cp = MATE - abs(n) if n > 0 or (n == 0 and b.turn == chess.BLACK) else -(MATE - abs(n))
        else:
            cp = s.score()
        x, sans = b.copy(stack=False), []
        for m in pv[:14]:
            if m not in x.legal_moves:
                break
            sans.append(x.san(m))
            x.push(m)
        pv = pv[:len(sans)]
        if not pv:
            continue
        lines.append({"uci": [m.uci() for m in pv[:14]], "san": sans, "white_cp": cp, "mate": s.mate() if s.is_mate() else None})
    return {"white_cp": lines[0]["white_cp"] if lines else 0, "state": None, "lines": lines,
            "depth": max((i.get("depth") or 0) for i in infos) if infos else 0}


def check_move(fen, uci):
    """Judge a drill answer: how much it gives up against the best move."""
    b = chess.Board(fen)
    m = chess.Move.from_uci(uci)
    if m not in b.legal_moves:
        raise ValueError("illegal move")
    lines = ENGINE.lines(b, CHECK_NODES, multipv=1)
    best_m, best_cp, pv = lines[0]
    a = b.copy(stack=False)
    a.push(m)
    if a.is_checkmate():
        after = MATE
    elif a.is_game_over():
        after = 0
    elif m == best_m:
        after = best_cp
    else:
        nxt = ENGINE.lines(a, CHECK_NODES, multipv=1)[0]
        after, reply = -nxt[1], list(nxt[2])
    if m == best_m:
        reply = list(pv[1:])
    elif a.is_game_over():
        reply = []
    loss = round(max(0.0, win_pct(best_cp) - win_pct(after)), 1) if m != best_m else 0.0
    label = quality(m == best_m, loss, best_cp, after)
    out = {"san": b.san(m), "loss": loss, "label": label, "ok": loss <= 5, "best_san": b.san(best_m), "best": best_m.uci(),
           "white_cp": after if b.turn == chess.WHITE else -after,
           "line": b.variation_san(pv[:6]), "wp": round(win_pct(after), 1),
           "reply": a.variation_san(reply[:6]) if reply else ""}   # how the other side answers it (the punishment, for a bad move)
    if loss > 5:
        try:
            out["why"] = explain(b, m, a, reply, best_m, pv)[0]
        except Exception:   # the reasons are extra: never lose the verdict over them
            pass
    return out


# ---------- what a line of moves actually does, for the Groq coach ----------
_VAL = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
_NAME = {chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop", chess.ROOK: "rook", chess.QUEEN: "queen", chess.KING: "king"}


def material(b, color):
    return sum(_VAL.get(pc.piece_type, 0) * (1 if pc.color == color else -1) for pc in b.piece_map().values())


def moves_of(b, text):
    """Moves of a written line like '24...Nh6 25. gxh5 Rxh8' (stops at the first one that doesn't fit the board)."""
    t, out = b.copy(stack=False), []
    for tok in str(text or "").replace("…", "...").split():
        tok = tok.split(".")[-1].strip(",;")
        if not tok:
            continue
        try:
            m = t.parse_san(tok)
        except ValueError:
            break
        out.append(m)
        t.push(m)
    return out


def line_story(b, moves, player):
    """Captures along a line, who makes them, and the material at the end, from `player`'s side. [] if nothing is taken."""
    t, caps = b.copy(stack=False), []
    for m in moves:
        if m not in t.legal_moves:
            break
        cap = t.piece_at(m.to_square) or (chess.Piece(chess.PAWN, not t.turn) if t.is_en_passant(m) else None)
        if cap:
            who = "the player" if t.turn == player else "the opponent"
            caps.append(f"{t.san(m)} ({who} takes the {_NAME[cap.piece_type]} on {chess.square_name(m.to_square)})")
        t.push(m)
    if not caps and not t.is_checkmate():
        return []
    d = material(t, player) - material(b, player)
    end = ("it ends in checkmate" if t.is_checkmate() else "material ends level" if d == 0 else
           f"the player ends {abs(d)} point{'s' if abs(d) != 1 else ''} of material {'up' if d > 0 else 'down'} compared with before the line")
    return [f"Captures in that line: {', '.join(caps) or 'none'}; {end}."]


def line_walk(b, moves, player, most=6):
    """What each move of a line does, in words, from `player`'s side: who moves what where, what it takes, whether the
    piece is given up (left where it can be won), checks, threats on bigger pieces, castling, promotion and mate.
    So the coach can tell the idea ("gives up the rook on f6, the pawn takes, then the queen checks on h2") without guessing."""
    t, out = b.copy(stack=False), []
    for m in moves[:most]:
        if m not in t.legal_moves:
            break
        who = "the player" if t.turn == player else "the opponent"
        me, pt = t.turn, t.piece_type_at(m.from_square)
        cap = t.piece_at(m.to_square) or (chess.Piece(chess.PAWN, not t.turn) if t.is_en_passant(m) else None)
        san = t.san(m)
        if t.is_castling(m):
            bits = [f"{who} castles"]
        else:
            bits = [f"{who}'s {_NAME[pt]} {'takes the ' + _NAME[cap.piece_type] + ' on' if cap else 'goes to'} {chess.square_name(m.to_square)}"]
        t.push(m)
        if m.promotion:
            bits.append(f"and becomes a {_NAME[m.promotion]}")
        if t.is_checkmate():
            bits.append("checkmate")
        else:
            if t.is_check():
                bits.append("with check")
            moved = t.piece_type_at(m.to_square)
            if moved and moved != chess.KING and _VAL.get(moved, 0) >= 3 and _hanging(t, m.to_square, me)                     and _VAL.get(moved, 0) > (_VAL.get(cap.piece_type, 0) if cap else 0):
                bits.append(f"offering the {_NAME[moved]} (it can be taken there)")
            hit = [s for s in t.attacks(m.to_square) if t.color_at(s) == (not me) and t.piece_type_at(s) != chess.KING
                   and _VAL.get(t.piece_type_at(s), 0) > _VAL.get(moved, 0) and moved != chess.KING]
            if hit:
                bits.append("attacking the " + " and the ".join(f"{_NAME[t.piece_type_at(s)]} on {chess.square_name(s)}" for s in hit[:2]))
        out.append(f"{san} ({', '.join(bits)})")
    return [f"Move by move, that line goes: {'; then '.join(out)}."] if len(out) >= 2 else []


def line_facts(items):
    """[{fen, line, player: 'w'|'b', name}] -> exact capture facts per line (so the coach can't invent who wins what)."""
    out = []
    for it in (items or [])[:3]:
        try:
            b = chess.Board(str(it.get("fen")))
            ms = moves_of(b, it.get("line"))
            for f in line_walk(b, ms, it.get("player") != "b") + line_story(b, ms, it.get("player") != "b"):
                out.append(f.replace("that line", str(it.get("name") or "that line")[:60]))
        except Exception:
            continue
    return out


# ---------- Play & Coach: you against Stockfish, Stockfish as the coach ----------
COACH_NODES = 300_000


def coach_check(fen, uci):
    """Your move judged by Stockfish, for the guided coach. It says why a bad move is bad (the threat it misses or
    allows, Stockfish's answer and what it costs) but never names the better move: in a game you find your own."""
    b = chess.Board(fen)
    m = chess.Move.from_uci(uci)
    if m not in b.legal_moves:
        raise ValueError("illegal move")
    best_m, best_cp, _ = ENGINE.lines(b, COACH_NODES, multipv=1)[0]
    a = b.copy(stack=False)
    a.push(m)
    refutation = []
    if a.is_checkmate():
        after = MATE
    elif a.is_game_over():
        after = 0
    else:
        nxt = ENGINE.lines(a, COACH_NODES, multipv=1)[0]
        after, refutation = -nxt[1], list(nxt[2])
        if m == best_m:
            after = max(after, best_cp)
    loss = round(max(0.0, win_pct(best_cp) - win_pct(after)), 1) if m != best_m else 0.0
    label = quality(m == best_m, loss, best_cp, after)
    out = {"san": b.san(m), "uci": uci, "loss": loss, "label": label, "white_cp": after if b.turn == chess.WHITE else -after,
           "wp": round(win_pct(after), 1)}
    if label in BAD:
        why, arrows, material = explain(b, m, a, refutation, None, None)   # no best move: the guided coach never shows it
        out.update(why=why, arrows=arrows, material=material)
    return out


def play_summary(user, moves, you_white, elo, outcome, how, mode):
    """A game you played here, in the same shape as a chess.com game summary, so the full review can run on it."""
    import time
    import chess.pgn
    b = chess.Board()
    for u in moves:
        b.push_uci(u)
    g = chess.pgn.Game.from_board(b)
    me, bot = user, f"Stockfish {elo}"
    g.headers.update(Event="Play & Coach", White=me if you_white else bot, Black=bot if you_white else me,
                     Result={"win": "1-0" if you_white else "0-1", "loss": "0-1" if you_white else "1-0"}.get(outcome, "1/2-1/2"))
    now = int(time.time())
    try:
        import repertoire
        book = _book_plies(moves)
    except Exception:
        book = 0
    return {"id": f"play-{now}", "pgn": str(g), "you_white": bool(you_white), "white": g.headers["White"], "black": g.headers["Black"],
            "white_elo": None if you_white else elo, "black_elo": elo if you_white else None, "you_elo": None, "opp_elo": elo,
            "opp": bot, "outcome": outcome, "how": how, "end": now, "time_control": None, "time_class": "play", "rated": False,
            "opening": None, "book_plies": book, "url": None, "mode": mode, "moves": len(moves)}


def pgn_summary(pgn, user=None, side=None):
    """An imported PGN as a game summary, so the full review can run on it. side: "w"/"b" for the colour you played,
    otherwise it is read from the players' names (your chess.com name), else White."""
    import hashlib
    import io
    import chess.pgn
    pgn = str(pgn or "").strip()
    if not pgn:
        raise ValueError("Paste a PGN first.")
    if len(pgn) > 200_000:
        raise ValueError("That PGN is too long: paste one game.")
    if not pgn.lstrip().startswith("["):   # bare moves are fine too
        pgn = '[Event "Imported"]' + chr(10) * 2 + pgn
    game = chess.pgn.read_game(io.StringIO(pgn))
    if game is None:
        raise ValueError("Couldn't read that PGN.")
    if game.errors:
        m = re.search(r"(?:illegal|ambiguous|invalid) san: '([^']+)'", str(game.errors[0]))
        raise ValueError(f"The PGN has a move that isn't legal there: {m.group(1)}." if m else f"The PGN has a problem: {game.errors[0]}")
    moves = [m.uci() for m in game.mainline_moves()]
    if len(moves) < 2:
        raise ValueError("No moves found in that PGN.")
    h = game.headers
    white, black = h.get("White", "?"), h.get("Black", "?")
    if side in ("w", "b"):
        you_white = side == "w"
    elif user and black.lower() == str(user).lower():
        you_white = False
    else:
        you_white = True
    def elo(x):
        try:
            return int(x)
        except (TypeError, ValueError):
            return None
    res = h.get("Result", "*")
    won = {"1-0": "white", "0-1": "black"}.get(res)
    outcome = "draw" if res == "1/2-1/2" or won is None else ("win" if (won == "white") == you_white else "loss")
    tc = h.get("TimeControl")
    base, inc = parse_tc(tc)
    tclass = "import" if base is None else "bullet" if base + 40 * inc < 180 else "blitz" if base + 40 * inc < 600         else "rapid" if base + 40 * inc < 1800 else "classical"
    name, book = chesscom.opening(h.get("ECOUrl"), len(moves)) if h.get("ECOUrl") else (h.get("Opening"), 0)
    if not book and "FEN" not in h:
        try:
            book = _book_plies(moves)
        except Exception:
            book = 0
    link = h.get("Link") or h.get("Site") or ""
    gid = "pgn-" + hashlib.sha1(pgn.encode("utf-8")).hexdigest()[:12]
    we, be = elo(h.get("WhiteElo")), elo(h.get("BlackElo"))
    return {"id": gid, "pgn": pgn, "you_white": you_white, "white": white, "black": black, "white_elo": we, "black_elo": be,
            "you_elo": we if you_white else be, "opp_elo": be if you_white else we, "opp": black if you_white else white,
            "outcome": outcome, "how": h.get("Termination", "")[:40], "end": int(time.time()), "time_control": tc,
            "time_class": tclass, "rated": False, "opening": name, "book_plies": book,
            "url": link if link.startswith("http") else None, "moves": (len(moves) + 1) // 2}


def _book_plies(moves):
    """How long the game followed a line from the opening lessons (repertoire courses and the Openings page)."""
    import repertoire
    lines = []
    for c in repertoire.COURSES:
        for ch in c["chapters"]:
            b, ucis = chess.Board(), []
            for san in [x[0] for x in ch["moves"]]:
                mv = b.parse_san(san)
                ucis.append(mv.uci())
                b.push(mv)
            lines.append(ucis)
    best = 0
    for ln in lines:
        n = 0
        while n < min(len(ln), len(moves)) and ln[n] == moves[n]:
            n += 1
        best = max(best, n)
    return best


def punish(fen):
    """How to make the opponent pay for their last move: Stockfish's best move here, its line, and what it wins."""
    b = chess.Board(fen)
    best_m, cp, pv = ENGINE.lines(b, COACH_NODES, multipv=1)[0]
    pv = list(pv) or [best_m]
    end, _, _ = play_line(b, best_m, pv[1:6])
    gain = balance(end, b.turn) - balance(b, b.turn)
    arrows, t = [], b.copy(stack=False)
    for i, mv in enumerate(pv[:4]):
        arrows.append([sq(mv.from_square), sq(mv.to_square), "g" if i == 0 else "r" if i % 2 else "b"])
        t.push(mv)
    mate = cp >= MATE - 200
    piece = b.piece_at(best_m.from_square)
    return {"best_san": b.san(best_m), "best_uci": best_m.uci(), "line": b.variation_san(pv[:6]), "gain": gain, "mate": mate,
            "white_cp": cp if b.turn == chess.WHITE else -cp, "arrows": arrows,
            "piece": chess.piece_name(piece.piece_type) if piece else None, "check": b.gives_check(best_m),
            "capture": b.is_capture(best_m)}


def opp_check(fen, uci):
    """The bot's move judged from its side, and if it was a slip, how you can punish it."""
    r = coach_check(fen, uci)
    r.pop("why", None)
    r.pop("arrows", None)
    if r["label"] in BAD:
        a = chess.Board(fen)
        a.push_uci(uci)
        if not a.is_game_over():
            r["punish"] = punish(a.fen())
            m = punish(fen)        # what Stockfish should have played: often it just missed winning something of yours
            r["missed"] = {"san": m["best_san"], "gain": m["gain"], "mate": m["mate"]}
    return r
