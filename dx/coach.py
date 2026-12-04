"""The trained transformer as a chess coach.

Everything judged here comes from the model: its policy (instinct), its value and its MCTS search.
The sentences are built from facts checked with the rules of chess, so an explanation can only be as
wrong as the model's opinion, never wrong about what is on the board.

How intent is read: after a move, give the same player a second move in a row ("null move") and ask
the model what it would play. That follow-up is the best guess at what the move was preparing.
"""
import json
import os
import sys

import chess

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

try:  # the trained model's code; a hosted copy without the model only uses the rule-based helpers below
    import numpy as np
    from config import Config  # noqa: E402
    from encoding import encode_batch  # noqa: E402
    from mcts import Search, run_step  # noqa: E402
    CFG = Config()
except ImportError:
    np = CFG = None
from mine import VAL, balance, describe_move, join_names, settled_after  # noqa: E402

GREEN, BLUE, RED, GOLD, TEAL = "g", "b", "r", "y", "u"
# Levels you can play against. Team mode needs the whole training app, so it is not offered here.
LEVELS = {0: 0, 1: 100, 2: 400, 3: 1200}


def best_checkpoint():
    """The highest rated checkpoint that still has its file. The ladder is only read, never written."""
    with open(os.path.join(ROOT, "checkpoints", "ladder.json"), encoding="utf-8") as f:
        ladder = json.load(f)
    rated = [e for e in ladder["entries"] if e.get("file") and os.path.exists(e["file"])]
    if not rated:
        return os.path.join(ROOT, "checkpoints", "latest.pt"), None, None
    top = max(rated, key=lambda e: e["elo"])
    return top["file"], top["step"], top["elo"]


class Model:
    def __init__(self, path=None, buckets=(1, 8, 64)):
        import threading
        import torch
        from engine import InferenceEngine, DEV
        if path is None:
            path, self.step, self.elo = best_checkpoint()
        else:
            self.step, self.elo = None, None
        ck = torch.load(path, map_location="cpu", weights_only=False)
        self.step = self.step or ck.get("step")
        self.device = DEV
        self.engine = InferenceEngine(ck["arch"], buckets=buckets)
        self.engine.load_state_dict(ck["model"])
        self.lock = threading.RLock()

    def evaluate(self, items):
        """items: [(board, legal moves)] -> priors [B,L], values [B] for the side to move."""
        return self.engine(*encode_batch(items))

    def instinct(self, board):
        moves = list(board.legal_moves)
        pri, val = self.evaluate([(board, moves)])
        return moves, pri[0][:len(moves)], float(val[0])

    def search(self, board, sims):
        s = Search(board)
        while s.sims < sims:
            run_step([s], self.evaluate, CFG.c_puct, CFG.fpu, contempt=CFG.search_contempt, scale=CFG.material_scale)
            if s.root.terminal is not None:
                break
        return s


# ---------- reading a search ----------
def root_table(s):
    """Every searched move, most visited first: (move, visits, q for the side to move, prior)."""
    r = s.root
    if r.moves is None:
        return []
    rows = []
    for i, m in enumerate(r.moves):
        n = float(r.N[i])
        rows.append((m, n, float(r.W[i] / n) if n else None, float(r.P[i])))
    rows.sort(key=lambda x: -x[1])
    return rows


def principal_line(s, board, limit=8):
    node, b, line = s.root, board.copy(stack=False), []
    while node is not None and node.moves is not None and len(line) < limit and node.N.sum() > 0:
        a = int(np.argmax(node.N))
        m = node.moves[a]
        line.append((m, b.san(m)))
        b.push(m)
        node = node.children[a]
    return line


def win_pct(q):
    """A model value in [-1, 1] as an expected score in percent."""
    return round(50 * (float(q) + 1), 1)


# ---------- facts about a position ----------
def passed(board):
    """The same position with the other side to move, or None when that would be illegal."""
    if board.is_check():
        return None
    b = board.copy(stack=False)
    b.push(chess.Move.null())
    return None if b.was_into_check() else b


def exchange(board, m):
    """Material won by capture m when both sides recapture on that one square, cheapest piece first.
    Either side may stop recapturing when continuing would lose material."""
    if board.is_en_passant(m):
        won = 1
    else:
        victim = board.piece_type_at(m.to_square)
        won = VAL[victim] if victim else 0
    if m.promotion:
        won += VAL[m.promotion] - 1
    b = board.copy(stack=False)
    b.push(m)
    answers = [r for r in b.legal_moves if r.to_square == m.to_square]
    if not answers:
        return won
    cheapest = min(answers, key=lambda r: VAL[b.piece_type_at(r.from_square)])
    return won - max(0, exchange(b, cheapest))


def threats(board, color):
    """What `color` could win if it were their move: [(move, gain, is_mate)] best first."""
    b = board if board.turn == color else passed(board)
    if b is None:
        return []
    out = []
    for m in b.legal_moves:
        a = b.copy(stack=False)
        a.push(m)
        if a.is_checkmate():
            out.append((m, 99, True))
        elif b.is_capture(m):
            gain = exchange(b, m)
            if gain >= 1:
                out.append((m, gain, False))
    out.sort(key=lambda t: -t[1])
    return out


def name(board, sq):
    p = board.piece_at(sq)
    return chess.piece_name(p.piece_type) if p else "piece"


def sq(s):
    return chess.square_name(s)


def plan_notes(board, m, who):
    """Positional reasons, each (sentence, arrows). `board` is the position before move m."""
    out = []
    color, p = board.turn, board.piece_at(m.from_square)
    a = board.copy(stack=False)
    a.push(m)
    back = chess.BB_RANK_1 if color else chess.BB_RANK_8
    to, frm = m.to_square, m.from_square
    if a.is_checkmate():
        return out

    if board.is_castling(m):
        rook_to = chess.parse_square(("f" if chess.square_file(to) == 6 else "d") + ("1" if color else "8"))
        out.append((f"{who} tuck the king away and bring the rook toward the centre.", [[sq(rook_to), sq(rook_to), BLUE]]))
        return out

    if p.piece_type in (chess.KNIGHT, chess.BISHOP) and chess.BB_SQUARES[frm] & back:
        out.append((f"{who} develop the {chess.piece_name(p.piece_type)} off the back rank.", []))

    centre = chess.BB_D4 | chess.BB_D5 | chess.BB_E4 | chess.BB_E5
    hits = [s for s in a.attacks(to) if chess.BB_SQUARES[s] & centre]
    if p.piece_type == chess.PAWN and chess.BB_SQUARES[to] & centre:
        out.append((f"{who} claim a central square with the pawn.", [[sq(to), sq(s), BLUE] for s in hits]))
    elif hits and board.fullmove_number <= 15 and p.piece_type in (chess.KNIGHT, chess.BISHOP) and not a.is_check() and not board.is_capture(m):
        out.append((f"{who} add control of {join_names([sq(s) for s in hits])}.", [[sq(to), sq(s), BLUE] for s in hits]))

    if p.piece_type == chess.PAWN and not board.is_capture(m):
        contact = [s for s in a.attacks(to) if a.piece_type_at(s) == chess.PAWN and a.color_at(s) != color]
        if contact:
            out.append((f"{who} challenge the {sq(contact[0])} pawn, a pawn break that opens lines.", [[sq(to), sq(contact[0]), RED]]))

    if p.piece_type == chess.ROOK:
        file_mask = chess.BB_FILES[chess.square_file(to)]
        own = a.pawns & a.occupied_co[color] & file_mask
        theirs = a.pawns & a.occupied_co[not color] & file_mask
        if not own and chess.square_file(to) != chess.square_file(frm):
            kind = "open" if not theirs else "half-open"
            out.append((f"{who} put the rook on the {kind} {chess.FILE_NAMES[chess.square_file(to)]}-file.", []))

    # Pieces aimed at the enemy king's neighbourhood.
    k = a.king(not color)
    if k is not None and p.piece_type not in (chess.KING, chess.PAWN):
        ring = [s for s in chess.SQUARES if chess.square_distance(s, k) == 1]
        aimed = [s for s in ring if s in a.attacks(to)]
        if len(aimed) >= 2 and not a.is_check():
            out.append((f"{who} aim the {chess.piece_name(p.piece_type)} at the squares around the enemy king.",
                        [[sq(to), sq(s), RED] for s in aimed[:2]]))

    # Offering a trade: an equal enemy piece can capture, and it would be recaptured.
    if p.piece_type != chess.PAWN and p.piece_type != chess.KING:
        attackers = [s for s in a.attackers(not color, to) if a.piece_type_at(s) == p.piece_type]
        if attackers and a.is_attacked_by(color, to):
            out.append((f"{who} offer to trade the {chess.piece_name(p.piece_type)}s.", [[sq(attackers[0]), sq(to), GOLD]]))

    # A knight or bishop on a square no enemy pawn can ever chase it from.
    if p.piece_type in (chess.KNIGHT, chess.BISHOP) and 2 <= chess.square_rank(to) <= 5:
        f = chess.square_file(to)
        ahead = chess.SquareSet(chess.BB_RANKS[chess.square_rank(to) + 1 if color else chess.square_rank(to) - 1])
        chasers = False
        for adj in (f - 1, f + 1):
            if 0 <= adj <= 7:
                for s in chess.SquareSet(a.pawns & a.occupied_co[not color] & chess.BB_FILES[adj]):
                    if (chess.square_rank(s) > chess.square_rank(to)) == bool(color):
                        chasers = True
        if not chasers and a.is_attacked_by(color, to) and (chess.square_rank(to) >= 3 if color else chess.square_rank(to) <= 4):
            out.append((f"{who} plant the {chess.piece_name(p.piece_type)} on an outpost: no enemy pawn can chase it from {sq(to)}.", []))
        del ahead

    if p.piece_type == chess.PAWN and chess.square_file(to) in (0, 1, 6, 7) and not board.is_capture(m):
        k_own = a.king(color)
        if k_own is not None and chess.square_distance(k_own, to) <= 2:
            out.append((f"{who} give the king some breathing room.", []))
    return out


def conjugate(bit, who):
    """describe_move says "takes the knight"; after I or You that must read "take the knight"."""
    if who in ("I", "You"):
        first, _, rest = bit.partition(" ")
        if first.endswith("s") and first not in ("pass",):
            return first[:-1] + " " + rest
    return bit


def tactical_notes(board, m, who):
    """Forcing facts: captures, checks, forks, pins, new threats, answered threats, loose material."""
    color = board.turn
    notes, arrows = [], []
    bits, drawn = describe_move(board, m)
    arrows += drawn[1:]  # the first arrow is the move itself; callers draw that
    a = board.copy(stack=False)
    a.push(m)

    verbs = [conjugate(b, who) for b in bits if b not in ("check", "double check", "discovered check", "checkmate")]
    if "checkmate" in bits:
        notes.append(f"{who} {join_names(verbs)}. Checkmate." if verbs else "Checkmate.")
    else:
        tag = next((b for b in bits if b in ("check", "double check", "discovered check")), None)
        if verbs:
            notes.append(f"{who} {join_names(verbs)}" + (f", with {'a ' if tag == 'discovered check' else ''}{tag}." if tag else "."))
        elif tag:
            notes.append(f"{tag.capitalize()}: the reply is forced to deal with it.")

    if a.is_game_over():
        return notes, arrows

    # Threats this move answers: what the opponent could have won had we passed.
    before = threats(board, not color)
    now = {(t[0].from_square, t[0].to_square) for t in threats(a, not color)}
    answered = [t for t in before if (t[0].from_square, t[0].to_square) not in now and t[0].to_square != m.to_square or
                (t[0].to_square == m.from_square and (t[0].from_square, t[0].to_square) not in now)]
    answered = [t for t in answered if t[0].from_square != m.to_square]
    if answered:
        t = answered[0]
        what = "threatening checkmate" if t[2] else "attacking the " + name(board, t[0].to_square) + " on " + sq(t[0].to_square)
        notes.append(f"This answers a threat: the {name(board, t[0].from_square)} on {sq(t[0].from_square)} was {what}.")
        arrows.append([sq(t[0].from_square), sq(t[0].to_square), BLUE])

    # New threats this move creates.
    had = {(t[0].from_square, t[0].to_square) for t in threats(board, color)} if board.turn == color else set()
    made = [t for t in threats(a, color) if (t[0].from_square, t[0].to_square) not in had][:2]
    b_pass = passed(a)
    for t in made:
        arrows.append([sq(t[0].from_square), sq(t[0].to_square), RED])
        if t[2]:
            notes.append(f"Now {b_pass.san(t[0])} would be checkmate, so that has to be stopped.")
        else:
            notes.append(f"It threatens {b_pass.san(t[0])}, winning the {name(a, t[0].to_square)}.")

    # Does this move simply lose material to captures?
    start, after = balance(board, color), settled_after(board, m, color)
    if after <= start - 2:
        refute = threats(a, not color)
        if refute:
            arrows.append([sq(refute[0][0].from_square), sq(refute[0][0].to_square), RED])
        notes.append(f"Careful: captures alone cost {start - after} points of material here.")
    return notes, arrows


def explain(board, m, who):
    """Sentences and arrows for a move in `board`, the position before it."""
    tactics, arrows = tactical_notes(board, m, who)
    notes = list(tactics)
    for text, drawn in plan_notes(board, m, who):
        notes.append(text)
        arrows += drawn
    return notes, [a for a in arrows if a[0] != a[1]]


def unique_arrows(arrows, limit=6):
    seen, out = set(), []
    for a in arrows:
        key = frozenset((a[0], a[1]))
        if key not in seen and a[0] != a[1]:
            seen.add(key)
            out.append(a)
    return out[:limit]


# ---------- what the coach says ----------
def board_from(moves, fen=None):
    b = chess.Board(fen) if fen else chess.Board()
    for u in moves:
        b.push_uci(u)
    return b


def game_state(b):
    if b.is_checkmate():
        return "checkmate"
    if b.is_stalemate():
        return "stalemate"
    if b.is_insufficient_material():
        return "insufficient"
    if b.can_claim_threefold_repetition():
        return "repetition"
    if b.can_claim_fifty_moves():
        return "fifty"
    return None


def white_pct(pct, white_to_move):
    return pct if white_to_move else round(100 - pct, 1)


def model_move(model, moves, level, vary=False, among=None, hint=False, secret=False, fen=None):
    """The model moves and says why. vary: sample its good moves. among: choose only from these (book) moves.
    hint: phrase it as advice. secret: leave out the reply it expects, because that is the best move for the
    player to find. fen: start from this position instead of the initial one."""
    board = board_from(moves, fen)
    if not any(board.legal_moves):
        raise ValueError("the game is over")
    sims = LEVELS.get(level, 400)
    if vary or among or hint:
        sims = max(sims, 200)
    with model.lock:
        if sims == 0:
            ms, pri, val = model.instinct(board)
            order = np.argsort(-pri)
            pick = ms[int(order[0])]
            rows = [(ms[int(i)], float(pri[i]), None, float(pri[i])) for i in order[:4]]
            q, line = val, [(pick, board.san(pick))]
        else:
            s = model.search(board, sims)
            rows = root_table(s)
            pick = rows[0][0]
            pool = None
            if among:
                pool = [r for r in rows if r[0].uci() in among]
            elif vary:
                best_q = rows[0][2] or 0.0
                pool = [r for r in rows if r[3] >= 0.05 and (r[2] is None or r[2] >= best_q - 0.1)] or rows[:1]
            if pool:
                w = np.array([max(r[3], 0.01) for r in pool], np.float64)
                pick = pool[int(np.random.choice(len(pool), p=w / w.sum()))][0]
            q = next((r[2] for r in rows if r[0] == pick), None)
            q = rows[0][2] if q is None else q
            line = principal_line(s, board)
            if line and line[0][0] != pick:
                line = [(pick, board.san(pick))]

    san = board.san(pick)
    who = "You" if hint else "I"
    notes, arrows = explain(board, pick, who)
    color = board.turn
    after = board.copy()
    after.push(pick)
    # The rest of the search's line: my next move is the plan, the reply is what I expect from you.
    if len(line) >= 2 and not secret:
        notes.append(f"Expect {line[1][1]} in reply." if hint else f"I expect {line[1][1]} from you.")
        arrows.append([sq(line[1][0].from_square), sq(line[1][0].to_square), BLUE])
    if len(line) >= 3:
        notes.append(f"Then your plan is {line[2][1]}." if hint else (f"My plan is {line[2][1]} next." if secret else f"Then my plan is {line[2][1]}."))
        arrows.append([sq(line[2][0].from_square), sq(line[2][0].to_square), GOLD])
    if not notes:
        notes.append("A quiet move: my search simply rates it above the alternatives.")
    prior = next((r[3] for r in rows if r[0] == pick), 0.0)
    return {
        "uci": pick.uci(), "san": san, "notes": notes,
        "arrows": [[sq(pick.from_square), sq(pick.to_square), GREEN]] + unique_arrows(arrows),
        "white": white_pct(win_pct(q), color), "pv": [] if secret else [x[1] for x in line],
        "prior": round(prior * 100, 1), "sims": sims,
        "others": [{"san": board.san(r[0]), "pct": win_pct(r[2]), "visits": int(r[1])} for r in rows[:4] if r[0] != pick and r[2] is not None][:3],
        "state": game_state(after),
    }


VERDICTS = [(0.015, "best", "Best move"), (0.04, "excellent", "Excellent"), (0.08, "good", "Good"),
            (0.14, "inaccuracy", "Inaccuracy"), (0.25, "mistake", "Mistake"), (9.0, "blunder", "Blunder")]


def read_intent(model, board, m, after):
    """Give the player a second move in a row: what the model plays there is the likely idea."""
    color = board.turn
    p = passed(after)
    if p is None:
        return None
    s = model.search(p, 64)
    rows = root_table(s)
    if not rows:
        return None
    top = rows[0][0]
    total = sum(r[1] for r in rows) or 1
    a = p.copy(stack=False)
    a.push(top)
    gain = exchange(p, top) if p.is_capture(top) else 0
    uses_moved = top.from_square == m.to_square
    return {"move": top, "san": p.san(top), "gain": gain, "mate": a.is_checkmate(),
            "uses_moved": uses_moved, "conf": round(100 * rows[0][1] / total), "captured": name(p, top.to_square) if p.is_capture(top) else None}


def points(n):
    return "a pawn" if n == 1 else f"{n} points"


def forced_part(after, line):
    """The expected line up to your first quiet move. Your quiet moves are left out: one of them could be
    the move you should find next."""
    shown, b = [], after.copy(stack=False)
    for i, (mv, _) in enumerate(line[:5]):
        if i % 2 and not (b.is_capture(mv) or b.gives_check(mv)):
            break
        shown.append(mv)
        b.push(mv)
    return shown


def play_line(board, m, shown):
    """The position at the end of the line, whether pieces were traded on the way, and its arrows."""
    drawn, trade, b = [], False, board.copy(stack=False)
    seq = [m] + shown
    for i, mv in enumerate(seq):
        if i:
            drawn.append([sq(mv.from_square), sq(mv.to_square), RED if i % 2 else BLUE])
        if b.is_capture(mv) and i + 1 < len(seq) and seq[i + 1].to_square == mv.to_square:
            trade = True
        b.push(mv)
    return b, trade, drawn


def mobility(b, color):
    """Moves `color` would have if it were their turn: a rough count of how active their pieces are."""
    a = b.copy(stack=False)
    a.turn = color
    return sum(1 for _ in a.generate_pseudo_legal_moves())


def king_pressure(b, color):
    """Squares next to `color`'s king that the other side attacks."""
    k = b.king(color)
    return 0 if k is None else sum(1 for s in chess.SquareSet(chess.BB_KING_ATTACKS[k]) if b.is_attacked_by(not color, s))


def threat_changes(board, after):
    """Opponent threats your move left standing, and new ones it allowed: [(move, gain, mate)] each."""
    color = board.turn
    key = lambda t: (t[0].from_square, t[0].to_square)
    before = {key(t) for t in threats(board, not color)}
    now = threats(after, not color)
    return [t for t in now if key(t) in before], [t for t in now if key(t) not in before], before - {key(t) for t in now}


def threat_text(b, t, verb):
    if t[2]:
        return f"{verb} {b.san(t[0])}, which is checkmate."
    return f"{verb} {b.san(t[0])}, which wins the {name(b, t[0].to_square)} on {sq(t[0].to_square)}."


def why_bad(board, m, after, line, yours, best_q, best_m, arrows):
    """Why a move went wrong, as sentences checked against the board, plus arrows put first in `arrows`
    (red for the opponent, blue for you). Never names or draws the better move."""
    color = board.turn
    out, concrete = [], False
    left, allowed, _ = threat_changes(board, after)
    if left:
        out.append(threat_text(after, left[0], "It doesn't deal with the threat"))
    if allowed:
        out.append(threat_text(after, allowed[0], "It allows"))
    for t in (left[:1] + allowed[:1]):
        arrows.append([sq(t[0].from_square), sq(t[0].to_square), RED])
    concrete = bool(left or allowed)

    shown = forced_part(after, line)
    end, trade, drawn = play_line(board, m, shown)
    arrows[:0] = drawn[:4]
    if shown:
        out.append(f"After {board.san(m)} the model expects {after.variation_san(shown)}.")
    before, now = balance(board, color), balance(end, color)
    if before - now >= 1:
        out.append(f"That line costs you {points(before - now)} of material.")
        concrete = True
    elif trade and before < 0:
        out.append(f"You are already {points(-before)} down, and trading pieces helps the side with more material.")
        concrete = True

    # Positional facts, compared with the position after the better move (which is not named).
    top = board.copy(stack=False)
    top.push(best_m)
    mine, theirs = mobility(after, color), mobility(top, color)
    if theirs - mine >= 4:
        out.append(f"It leaves your pieces less active: {mine} possible moves afterwards, against {theirs} after a better move.")
        concrete = True
    kp, kp_best = king_pressure(after, color), king_pressure(top, color)
    if kp - kp_best >= 2:
        out.append(f"It weakens your king: {kp} squares next to it are attacked, against {kp_best} after a better move.")
        concrete = True
    if not concrete:
        out.append("Nothing is lost right away. The difference is positional, in the model's judgement.")
    out.append(f"The model gives you {win_pct(yours)}% after it, where a better move keeps about {win_pct(best_q)}%.")
    return out


def why_best(board, m, after, line, yours, rows, arrows):
    """Why the best move is best: what it achieves, and how the alternatives compare."""
    color = board.turn
    out = []
    if after.is_checkmate():
        return ["It is checkmate."]
    _, _, answered = threat_changes(board, after)
    if answered:
        f, t = next(iter(answered))
        out.append(f"It deals with the threat on {sq(t)}: the {name(board, f)} on {sq(f)} was attacking your {name(board, t)}.")
    shown = forced_part(after, line)
    end, trade, drawn = play_line(board, m, shown)
    arrows[:0] = drawn[:2]
    gain = balance(end, color) - balance(board, color)
    if shown and gain >= 1:
        out.append(f"The model expects {after.variation_san(shown)}, which wins you {points(gain)}.")
    elif shown and (after.is_check() or board.is_capture(m)):
        out.append(f"It forces matters: the model expects {after.variation_san(shown)}.")
    if king_pressure(after, not color) - king_pressure(board, not color) >= 2:
        out.append("It puts pressure on the squares around the enemy king.")

    # Compare within the same search, so the numbers agree with each other.
    own = next((r for r in rows if r[0] == m and r[2] is not None), None)
    others = [r for r in rows if r[0] != m and r[2] is not None and r[1] >= 3]
    if own and others:
        nxt, mine = others[0], win_pct(own[2])
        gap = mine - win_pct(nxt[2])
        if gap >= 8:
            out.append(f"It is the only move that does this: the next best, {board.san(nxt[0])}, scores {win_pct(nxt[2])}% against {mine}%.")
        elif gap >= 2:
            out.append(f"The next best, {board.san(nxt[0])}, scores {win_pct(nxt[2])}% against {mine}%.")
        else:
            out.append(f"{board.san(nxt[0])} ({win_pct(nxt[2])}%) is about as good as yours ({mine}%), so either move is fine.")
    if not out:
        out.append("The model's search rates it above every alternative.")
    return out


def review(model, moves, sims=300, base=None):
    """Judge the last move in `moves`: how good it is and what it seems to be trying to do.
    base: the position before that move, when it did not come from the starting position."""
    if not moves:
        raise ValueError("no move to review")
    board = base.copy() if base is not None else board_from(moves[:-1])
    m = chess.Move.from_uci(moves[-1])
    if m not in board.legal_moves:
        raise ValueError("illegal move")
    color = board.turn
    san = board.san(m)
    after = board.copy()
    after.push(m)
    state = game_state(after)

    with model.lock:
        s = model.search(board, sims)
        rows = root_table(s)
        best_m, _, best_q, _ = rows[0]
        best_q = best_q if best_q is not None else 0.0
        prior = next((r[3] for r in rows if r[0] == m), 0.0)
        best_line = principal_line(s, board)
        if state == "checkmate":
            yours, reply_line = 1.0, []
        elif state:
            yours, reply_line = 0.0, []
        else:
            s2 = model.search(after, max(100, sims // 2))
            yours = -s2.root.q
            reply_line = principal_line(s2, after, 5)
        if m == best_m:
            yours = best_q  # one number for the best move, the same one its alternatives are compared with
        intent = None if state else read_intent(model, board, m, after)

    loss = max(0.0, (best_q - yours) / 2)  # expected score lost, 0..1
    tag, label = next((t, l) for cut, t, l in VERDICTS if loss < cut)
    if tag == "best" and m != best_m:
        tag, label = "excellent", "Excellent"
    if m == best_m or (yours > 0.97 and best_q > 0.97):
        tag, label = "best", "Best move"
    # When the game is already decided, small differences say nothing about the move.
    if tag != "blunder" and best_q < -0.9:
        tag, label = "decided", "Lost either way"
    elif tag not in ("best", "blunder") and yours > 0.8:
        tag, label = "decided", "Still winning"

    # A miss: the move may be fine in itself, but something much stronger was there to be found.
    missed = None
    if m != best_m and state != "checkmate":
        top = board.copy(stack=False)
        top.push(best_m)
        wins = exchange(board, best_m) if board.is_capture(best_m) else 0
        if top.is_checkmate():
            missed = "There is a checkmate in this position."
        elif tag in ("excellent", "good", "inaccuracy", "mistake") and loss >= 0.04:
            if wins >= 2:
                missed = "You can win material in this position."
            elif best_q >= 0.4 and yours < 0.2:
                missed = "You had a much stronger move here, and this one lets the advantage slip."
    if missed:
        tag, label = "miss", "Miss"
    bad = tag in ("inaccuracy", "mistake", "blunder", "miss")

    notes, arrows = explain(board, m, "You")
    head = [[sq(m.from_square), sq(m.to_square), GOLD if bad else GREEN]]
    read = []
    # The move goes back after a bad move, so the follow-up it prepares could be the very move to find.
    if bad and (missed or (intent and intent["move"] == best_m)):
        intent = None
    if bad:
        best_san = board.san(best_m)
        notes = [n for n in notes if best_san not in n and not n.startswith("Careful:")]  # "why" covers the material
        arrows = [a for a in arrows if (a[0], a[1]) != (sq(best_m.from_square), sq(best_m.to_square))]
        arrows = [a for a in arrows if a[0] != sq(m.to_square)]  # the piece is back on its old square
    if intent:
        t = intent["move"]
        if not bad:  # after a bad move the piece has gone back, so this arrow would start from an empty square
            arrows.append([sq(t.from_square), sq(t.to_square), GOLD])
        if intent["mate"]:
            read.append(f"You seem to be going for {intent['san']}, which would be checkmate.")
        elif intent["gain"] >= 1 and intent["captured"]:
            read.append(f"You seem to want {intent['san']} next, winning the {intent['captured']}.")
        elif intent["uses_moved"]:
            read.append(f"You seem to be rerouting this piece: its next stop looks like {intent['san']}.")
        else:
            read.append(f"Your idea looks like following up with {intent['san']}.")
    if not read and after.is_check() and not after.is_checkmate():
        read.append("You are forcing matters with the check.")

    better = None
    if bad and m != best_m:
        why, _ = explain(board, best_m, "You")
        better = {"san": board.san(best_m), "uci": best_m.uci(), "pct": win_pct(best_q), "why": why[0] if why else None,
                  "line": [x[1] for x in best_line[:5]]}
    why = []
    if bad:
        why = ([missed] if missed else []) + why_bad(board, m, after, reply_line, yours, best_q, best_m, arrows)
    elif tag == "best":
        why = why_best(board, m, after, reply_line, yours, rows, arrows)
    warn = why if bad else []

    white = (1.0 if color else 0.0) * 100 if state == "checkmate" else white_pct(win_pct(yours), color)
    return {
        "san": san, "uci": m.uci(), "tag": tag, "label": label, "notes": notes, "intent": read,
        "arrows": head + unique_arrows(arrows), "better": better, "white": white, "warn": " ".join(warn), "why": why,
        "best": {"san": board.san(best_m), "pct": win_pct(best_q)}, "yours": win_pct(yours),
        "prior": round(prior * 100, 1), "reply": [x[1] for x in reply_line[:3]], "state": state,
    }
