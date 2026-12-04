"""Mine chess training puzzles with Stockfish.

Weak Stockfish instances play each other. A full-strength search watches every
position and records three kinds of puzzle, each re-verified with a deeper search:

  brilliant  A sacrifice: the only strong move, it loses material to a capture
             sequence, a safe alternative existed, and the line pays off in
             checkmate or in material within a few moves.
  blunder    A move that throws away the evaluation and can be punished at once
             by a capture or a forced mate.
  good       A sound move in a balanced position, stored with an evaluation of
             every legal reply so that any good continuation can be accepted.

Usage: python trainer/mine.py --minutes 25 --workers 8
Results are appended to trainer/data/raw_<worker>.jsonl, so runs can be repeated.
"""
import argparse
import json
import multiprocessing as mp
import os
import random
import sys
import time

import chess
import chess.engine

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
ENGINE = os.path.join(HERE, "..", "stockfish", "stockfish-windows-x86-64-universal.exe")
if os.environ.get("STOCKFISH_PATH"):          # a server: set STOCKFISH_PATH, or install stockfish on the PATH
    ENGINE = os.environ["STOCKFISH_PATH"]
elif not os.path.exists(ENGINE):
    import shutil
    ENGINE = shutil.which("stockfish") or ENGINE

VAL = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}
MATE = 10000
SCAN_NODES = 15_000
VERIFY_NODES = 1_000_000   # brilliancies
CHECK_NODES = 300_000      # blunders and good moves
STEP_NODES = 400_000
MAX_USER_STEPS = 3         # the idea must pay off within this many solver moves
WORKER_CAP = {"blunder": 22, "good": 15}  # keep most of the time for the rare brilliancies


# ---------- material ----------
def engine_path():
    """Stockfish's path. On a host without it (Vercel) it is fetched once into /tmp (see sfbin.py)."""
    global ENGINE
    if not os.path.exists(ENGINE):
        import sfbin
        ENGINE = sfbin.ensure()
    return os.path.abspath(ENGINE)

def balance(b, color):
    s = 0
    for p in b.piece_map().values():
        s += VAL[p.piece_type] * (1 if p.color == color else -1)
    return s


def qsearch(b, alpha, beta, depth):
    """Best material balance for the side to move, playing captures only (all moves in check)."""
    in_check = b.is_check()
    stand = balance(b, b.turn)
    if in_check:
        if not any(b.legal_moves):
            return -99
        best = -99
    else:
        if stand >= beta:
            return stand
        alpha = max(alpha, stand)
        best = stand
    if depth == 0:
        return stand
    moves = list(b.legal_moves) if in_check else [m for m in b.legal_moves if b.is_capture(m) or m.promotion]

    def order(m):
        t = b.piece_at(m.to_square)
        return -(VAL[t.piece_type] if t else 0)

    for m in sorted(moves, key=order):
        b.push(m)
        s = -qsearch(b, -beta, -alpha, depth - 1)
        b.pop()
        best = max(best, s)
        alpha = max(alpha, s)
        if alpha >= beta:
            break
    return best


def settled_after(b, move, color):
    """Material for `color` after `move` once the capture sequence has played out."""
    b.push(move)
    s = qsearch(b, -100, 100, 8)
    if b.turn != color:
        s = -s
    b.pop()
    return s


# ---------- engine ----------
def open_engine():
    e = chess.engine.SimpleEngine.popen_uci(os.path.abspath(ENGINE), timeout=120)
    e.configure({"Threads": 1, "Hash": 32})
    return e


def analyse(engine, b, nodes, multipv=1):
    infos = engine.analyse(b, chess.engine.Limit(nodes=nodes), multipv=multipv, options={"Skill Level": 20})
    if isinstance(infos, dict):
        infos = [infos]
    out = []
    for i in infos:
        if "pv" not in i or not i["pv"]:
            continue
        out.append((i["pv"][0], i["score"].pov(b.turn).score(mate_score=MATE), i["pv"]))
    return out


def mate_in(cp):
    return MATE - cp if cp > MATE - 500 else None


def accepted(lines):
    """Moves as good as the best one: another fast mate, or within a small margin."""
    best = lines[0][1]
    res = []
    for m, cp, _ in lines[1:]:
        if mate_in(best) is not None:
            if mate_in(cp) is not None and mate_in(cp) <= mate_in(best) + 2:
                res.append(m)
        elif cp >= best - (150 if best >= 1000 else 60):
            res.append(m)
    return res


# ---------- notes and arrows ----------
GREEN, BLUE, RED, GOLD = "g", "b", "r", "y"
SIDE = {chess.WHITE: "White", chess.BLACK: "Black"}


def pname(p):
    return chess.piece_name(p.piece_type)


def join_names(names):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def describe_move(b, m):
    """Plain facts about a move, with arrows showing what it attacks. b is the position before it."""
    color = b.turn
    piece = b.piece_at(m.from_square)
    bits, arrows = [], [[chess.square_name(m.from_square), chess.square_name(m.to_square), GREEN]]
    victim = b.piece_at(m.to_square)
    if victim:
        bits.append("takes the " + pname(victim))
    elif b.is_en_passant(m):
        bits.append("takes the pawn en passant")
    if m.promotion:
        bits.append("promotes to a " + chess.piece_name(m.promotion))
    was_pinned = {s for s, _ in b.piece_map().items() if b.color_at(s) != color and b.is_pinned(not color, s)}
    a = b.copy(stack=False)
    a.push(m)
    if a.is_checkmate():
        bits.append("checkmate")
        k = a.king(not color)
        for c in a.checkers():
            arrows.append([chess.square_name(c), chess.square_name(k), RED])
        return bits, arrows
    if a.is_check():
        cs = list(a.checkers())
        k = a.king(not color)
        for c in cs:
            arrows.append([chess.square_name(c), chess.square_name(k), RED])
        if len(cs) > 1:
            bits.append("double check")
        elif cs[0] != m.to_square:
            bits.append("discovered check")
        else:
            bits.append("check")
    # Fork: the moved piece attacks two targets it can profit from.
    moved = a.piece_at(m.to_square)
    targets = []
    for s in a.attacks(m.to_square):
        t = a.piece_at(s)
        if not t or t.color == color:
            continue
        undefended = not a.is_attacked_by(not color, s)
        if t.piece_type == chess.KING or VAL[t.piece_type] > VAL[moved.piece_type] or (undefended and VAL[t.piece_type] >= 3):
            targets.append((s, t))
    if len(targets) >= 2:
        bits.append("forks the " + join_names([pname(t) for _, t in targets]))
        for s, _ in targets:
            if a.king(not color) != s or not a.is_check():
                arrows.append([chess.square_name(m.to_square), chess.square_name(s), RED])
    # Pin: an enemy piece newly pinned to its king along the moved piece's line.
    for s, t in a.piece_map().items():
        if t.color == color or s in was_pinned or t.piece_type == chess.KING:
            continue
        if a.is_pinned(not color, s) and s in a.attacks(m.to_square):
            bits.append("pins the " + pname(t) + " to the king")
            arrows.append([chess.square_name(m.to_square), chess.square_name(s), BLUE])
    return bits, arrows


CHECK_TAGS = {"check": "with check", "double check": "with double check", "discovered check": "with a discovered check"}


def phrase(bits):
    """Verbs for what the move does, then how it attacks the king. Empty when it only gives check."""
    verbs = [b for b in bits if b not in CHECK_TAGS and b != "checkmate"]
    text = join_names(verbs) if verbs else ""
    for b in bits:
        if b in CHECK_TAGS and verbs:
            text += ", " + CHECK_TAGS[b]
    return text


def sentence(side, bits, fallback):
    if not bits:
        return fallback
    text = phrase(bits)
    mate = "checkmate" in bits
    if text:
        return side + " " + text + "." + (" Checkmate." if mate else "")
    if mate:
        return "Checkmate."
    return bits[0].capitalize() + "."


def describe_reply(b, m, sac_square):
    side = SIDE[b.turn]
    bits, arrows = describe_move(b, m)
    legal = b.legal_moves.count()
    if legal == 1:
        lead = "Forced: it is " + side + "'s only legal move."
    elif sac_square is not None and m.to_square == sac_square:
        lead = side + " takes the sacrificed piece."
    elif sac_square is not None:
        lead = side + " declines the sacrifice."
    elif b.is_capture(m) and phrase(bits):
        lead = "Best defence: " + side + " " + phrase(bits) + "."
    else:
        lead = "Best defence."
    return lead, arrows


def walk(engine, start, color, reference, need_gain, first_is_sac=False, sac_square=None):
    """Follow best play from `start` until `color` has mated or has banked `need_gain` over reference.
    `color` is the solver. Returns (moves, payoff) or None when no clear payoff arrives in time."""
    b = start.copy(stack=False)
    moves = []
    user_steps = 0
    while user_steps < MAX_USER_STEPS:
        if b.turn == color:
            lines = analyse(engine, b, STEP_NODES, multipv=4)
            if not lines:
                return None
            m, cp, _ = lines[0]
            if cp < 100:
                return None
            if len(lines) > 1 and not (mate_in(cp) is not None and mate_in(lines[1][1]) is not None):
                # a solver step must be a real solution, except when several moves all win outright
                if cp - lines[1][1] < 50 and lines[1][1] < 300:
                    return None
            alts = accepted(lines)
            san = b.san(m)
            bits, arrows = describe_move(b, m)
            note = sentence(SIDE[color], bits, SIDE[color] + " keeps the attack going with " + san + ".")
            mate = mate_in(cp)
            if mate is not None and mate > 1:
                note += " It is now mate in " + str(mate - 1) + "."
            entry = {
                "u": m.uci(), "s": san, "n": note, "a": arrows,
                "alts": [x.uci() for x in alts],
                "top": [[x.uci(), b.san(x), c] for x, c, _ in lines],
                "cp": cp,
            }
            gain = settled_after(b, m, color)
            b.push(m)
            moves.append(entry)
            user_steps += 1
            if b.is_checkmate():
                return moves, {"mate": True, "steps": user_steps}
            if gain >= reference + need_gain:
                return moves, {"mate": False, "gain": gain - reference, "steps": user_steps}
        else:
            lines = analyse(engine, b, STEP_NODES // 2)
            if not lines:
                return None
            m = lines[0][0]
            note, arrows = describe_reply(b, m, sac_square)
            sac_square = None
            moves.append({"u": m.uci(), "s": b.san(m), "n": note, "a": arrows})
            b.push(m)
            if b.is_game_over():
                return None
    return None


def payoff_text(side, pay, base=""):
    if pay["mate"]:
        return base + side + " delivers checkmate."
    g = pay["gain"]
    return base + side + " comes out " + str(g) + (" point" if g == 1 else " points") + " of material ahead."


# ---------- puzzle builders ----------
def is_sacrifice(b, m):
    """True when m loses at least two points to captures although a safer move exists."""
    color = b.turn
    before = balance(b, color)
    after = settled_after(b, m, color)
    if after > before - 2:
        return None
    for alt in b.legal_moves:
        if alt != m and settled_after(b, alt, color) >= after + 2:
            return before, after
    return None


def verify_brilliant(engine, b):
    lines = analyse(engine, b, VERIFY_NODES, multipv=4)
    if len(lines) < 2:
        return None
    m, best, _ = lines[0]
    second = lines[1][1]
    # Not already winning, and nothing else comes close: the sacrifice is what makes the position good.
    if best < 200 or second > 150 or best - second < 200:
        return None
    moved_type = b.piece_type_at(m.from_square)
    if moved_type == chess.KING:
        return None
    if sum(1 for p in b.piece_map().values() if p.piece_type not in (chess.PAWN, chess.KING)) < 4:
        return None  # technical endgames have tactics, but rarely a real sacrifice
    sac = is_sacrifice(b, m)
    if not sac:
        return None
    before, after = sac
    if moved_type == chess.PAWN and before - after < 3:
        return None  # a pawn push that merely drops the exchange elsewhere is not an offer
    color = b.turn
    side = SIDE[color]
    san = b.san(m)
    moved = b.piece_at(m.from_square)
    gave = before - after
    a = b.copy(stack=False)
    a.push(m)
    if a.is_game_over():
        return None
    res = walk(engine, a, color, before, 2, sac_square=m.to_square)
    if not res:
        return None
    line, pay = res
    if len(line) < 2:
        return None
    _, arrows = describe_move(b, m)
    first = {
        "u": m.uci(), "s": san, "a": arrows,
        "n": san + "!! " + side + " offers the " + pname(moved) + ": capture sequences leave " + side + " " + str(gave) + " points down.",
        "alts": [], "top": [[x.uci(), b.san(x), c] for x, c, _ in lines], "cp": best,
    }
    moves = [first] + line
    take = None
    reply = chess.Move.from_uci(line[0]["u"])
    victim = a.piece_at(reply.to_square)
    after_reply = a.copy(stack=False)
    after_reply.push(reply)
    took_it = victim is not None and balance(after_reply, color) <= before - 2
    if took_it:
        # The offer may be a different piece from the one that moved (an unguarded piece left behind).
        if not line[0]["n"].startswith("Forced"):
            line[0]["n"] = SIDE[not color] + " takes the " + pname(victim) + "."
    else:
        captures = [x for x in a.legal_moves if x.to_square == m.to_square]
        if captures:
            refused = []
            for x in captures:
                t = a.copy(stack=False)
                t.push(x)
                r = analyse(engine, t, STEP_NODES // 2)
                if r:
                    refused.append((x, r[0][1], r[0][0], a.san(x), t.san(r[0][0])))
            if refused:
                x, cp, answer, s1, s2 = max(refused, key=lambda z: -z[1])
                mate = mate_in(cp)
                result = "mate in " + str(mate) if mate else "an evaluation of " + format_cp(cp) + " for " + side
                # A sacrifice nobody takes only counts when taking it is plainly fatal.
                if mate or cp >= 500:
                    take = "If " + SIDE[not color] + " captures with " + s1 + ", then " + s2 + " leads to " + result + "."
        # A declined offer only teaches something when we can show why taking fails.
        if take is None:
            return None
    summary = payoff_text(side, pay, "Giving up " + str(gave) + " points works because of the follow-up: ")
    if second <= 0:
        quiet = "Without it, the best alternative " + b.san(lines[1][0]) + " only gets " + format_cp(second) + "."
    else:
        quiet = "The best alternative, " + b.san(lines[1][0]) + ", is worth only " + format_cp(second) + "."
    return {
        "k": "brilliant", "fen": b.fen(), "moves": moves, "gave": gave, "pay": pay,
        "best": best, "second": second, "secondS": b.san(lines[1][0]),
        "sum": summary, "alt": quiet, "take": take, "piece": moved.symbol().upper(), "taken": took_it,
    }


def format_cp(cp):
    m = mate_in(cp)
    if m is not None:
        return "mate in " + str(m)
    m = mate_in(-cp)
    if m is not None:
        return "getting mated in " + str(m)
    return ("+" if cp >= 0 else "−") + format(abs(cp) / 100, ".1f")


def verify_blunder(engine, b, m):
    color = b.turn
    lines = analyse(engine, b, CHECK_NODES, multipv=2)
    if not lines or lines[0][0] == m:
        return None
    before = lines[0][1]
    a = b.copy(stack=False)
    san = a.san(m)
    a.push(m)
    if a.is_game_over():
        return None
    reply = analyse(engine, a, CHECK_NODES, multipv=2)
    if not reply:
        return None
    after = -reply[0][1]
    if before < -150 or after > -150 or before - after < 250:
        return None
    first = reply[0][0]
    solver = not color
    # The punishment has to be a capture or a forced mate.
    if not (a.is_capture(first) or mate_in(reply[0][1]) is not None):
        return None
    res = walk(engine, a, solver, balance(a, solver), 2)
    if not res:
        return None
    line, pay = res
    if user_steps(line) > 3:
        return None
    return {
        "k": "blunder", "fen": b.fen(), "last": {"u": m.uci(), "s": san},
        "before": before, "after": after,
        "better": {"u": lines[0][0].uci(), "s": b.san(lines[0][0])},
        "moves": line, "pay": pay,
        "sum": payoff_text(SIDE[solver], pay, "With best play "),
    }


def user_steps(line):
    return (len(line) + 1) // 2


def verify_good(engine, b, m):
    color = b.turn
    lines = analyse(engine, b, CHECK_NODES, multipv=3)
    if not lines:
        return None
    best = lines[0][1]
    a = b.copy(stack=False)
    san = a.san(m)
    a.push(m)
    if a.is_game_over() or a.legal_moves.count() < 8:
        return None
    # A good move is close to the engine's top choice and gives up no material.
    if settled_after(b, m, color) < balance(b, color) - 1:
        return None
    replies = analyse(engine, a, CHECK_NODES * 2, multipv=a.legal_moves.count())
    if len(replies) < 8:
        return None
    after = -replies[0][1]
    if best - after > 15 or abs(after) > 220:
        return None
    return {
        "k": "good", "fen": b.fen(), "last": {"u": m.uci(), "s": san},
        "before": best, "after": after,
        "replies": [[x.uci(), a.san(x), c] for x, c, _ in replies],
    }


# ---------- self-play ----------
def play_game(engine, rng, deadline, counts, out, game_id):
    b = chess.Board()
    # A varied opening: choose among the engine's top moves.
    for _ in range(rng.randint(4, 12)):
        lines = analyse(engine, b, 15_000, multipv=4)
        lines = [l for l in lines if l[1] >= lines[0][1] - 60]
        if not lines:
            return
        b.push(rng.choice(lines)[0])
    skills = {chess.WHITE: rng.randint(0, 10), chess.BLACK: rng.randint(0, 10)}
    prev = None  # (board before move, best cp for mover, move played)
    lopsided = 0
    while not b.is_game_over(claim_draw=True) and b.ply() < 140 and time.time() < deadline:
        lines = analyse(engine, b, SCAN_NODES, multipv=2)
        if not lines:
            return
        best = lines[0][1]
        # A natural-looking mistake: fine at a very shallow search, losing at a real one.
        if -100 <= best <= 200 and counts["blunder"] < WORKER_CAP["blunder"] and rng.random() < 0.08:
            shallow = analyse(engine, b, 400, multipv=6)
            if len(shallow) > 1:
                emit(out, verify_blunder(engine, b, rng.choice(shallow[1:])[0]), counts, game_id)
        if prev:
            pb, pbest, pmove = prev
            after = -best
            if pbest >= -150 and after <= -150 and pbest - after >= 200 and counts["blunder"] < WORKER_CAP["blunder"]:
                emit(out, verify_blunder(engine, pb, pmove), counts, game_id)
            elif pbest - after <= 15 and abs(after) <= 200 and counts["good"] < WORKER_CAP["good"] and rng.random() < 0.02:
                emit(out, verify_good(engine, pb, pmove), counts, game_id)
        if len(lines) >= 2 and best >= 150 and lines[1][1] <= 400 and best - lines[0 + 1][1] >= 120:
            if is_sacrifice(b, lines[0][0]):
                emit(out, verify_brilliant(engine, b), counts, game_id)
        # Once a game is decided nothing brilliant can happen, so start another one.
        lopsided = lopsided + 1 if abs(best) > 500 else 0
        if lopsided >= 3:
            return
        r = engine.play(b, chess.engine.Limit(nodes=3_000), options={"Skill Level": skills[b.turn]})
        if r.move is None:
            return
        prev = (b.copy(stack=False), best, r.move)
        b.push(r.move)


def emit(out, puzzle, counts, game_id):
    if not puzzle:
        return
    puzzle["game"] = game_id
    counts[puzzle["k"]] = counts.get(puzzle["k"], 0) + 1
    out.write(json.dumps(puzzle) + "\n")
    out.flush()


def worker(index, minutes, seed):
    rng = random.Random(seed)
    deadline = time.time() + minutes * 60
    os.makedirs(DATA, exist_ok=True)
    counts = {"brilliant": 0, "blunder": 0, "good": 0}
    games = 0
    engine = open_engine()
    with open(os.path.join(DATA, f"raw_{seed}_{index}.jsonl"), "a", encoding="utf-8") as out:
        while time.time() < deadline:
            try:
                play_game(engine, rng, deadline, counts, out, f"{seed}-{index}-{games}")
            except chess.engine.EngineError as e:
                print("engine error, restarting:", e, flush=True)
                try:
                    engine.quit()
                except Exception:
                    pass
                engine = open_engine()
            games += 1
    engine.quit()
    print(f"worker {index}: {games} games, {counts}", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=15)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--seed", type=int, default=None)
    args = ap.parse_args()
    seed = args.seed if args.seed is not None else int(time.time())
    ps = [mp.Process(target=worker, args=(i, args.minutes, seed)) for i in range(args.workers)]
    for p in ps:
        p.start()
    for p in ps:
        p.join()
    print("done", flush=True)
