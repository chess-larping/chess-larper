"""Answer questions about the position on the board.

Language models misread chess positions, so the language model does no chess here. This file reads the question
(the moves, squares and pieces it mentions, and what it asks about), asks the trained model and the rules of chess,
and gathers numbered facts. Groq only turns those facts into sentences. An answer that mentions a move, square or
percentage that is not in the facts is sent back for a rewrite once. If it fails again, the user gets the facts
themselves. Arrows come from the facts the answer cites, never from the language model.

The key stays on this machine, in trainer/.groq_key (or the GROQ_API_KEY environment variable). It is sent only to
Groq, in the Authorization header, and is never returned to the page."""
import json
import os
import re
import urllib.error
import urllib.request

import chess

import coach

HERE = os.path.dirname(os.path.abspath(__file__))
KEY_FILE = os.path.join(HERE, ".groq_key")
BASE = os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
PREFERRED = ("openai/gpt-oss-120b", "llama-3.3-70b-versatile", "openai/gpt-oss-20b", "llama-3.1-8b-instant")
NOT_CHAT = ("whisper", "tts", "orpheus", "guard", "compound")
MAX_ARROWS = 8
SEARCH_SIMS = 400
MAX_MENTIONS = 3


class GroqError(ValueError):
    """A problem worth showing to the user as it is. Never contains the key."""

    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


# ---------- the key ----------
def load_key():
    try:
        with open(KEY_FILE, encoding="utf-8") as f:
            key = f.read().strip()
        if key:
            return key
    except OSError:
        pass
    return os.environ.get("GROQ_API_KEY", "").strip() or None


def clean_key(key):
    key = (key or "").strip()
    if not re.fullmatch(r"[\x21-\x7e]{20,300}", key):
        raise GroqError("That does not look like an API key. Copy the whole key from console.groq.com/keys.")
    return key


def save_key(key):
    with open(KEY_FILE, "w", encoding="utf-8") as f:
        f.write(key)


def forget_key():
    if os.path.exists(KEY_FILE):
        os.remove(KEY_FILE)


# ---------- talking to Groq ----------
def call(path, key, body=None):
    req = urllib.request.Request(
        BASE + path,
        data=None if body is None else json.dumps(body).encode("utf-8"),
        # Groq's firewall refuses Python's default User-Agent.
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "double-exclam-trainer"},
    )
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            err = json.load(e).get("error", {})
        except ValueError:
            err = {}
        if e.code == 401:
            raise GroqError("Groq rejected this API key. Check it at console.groq.com/keys.", "invalid_key")
        if e.code == 429:
            wait = e.headers.get("Retry-After")
            raise GroqError("Groq's rate limit was reached." + (f" Try again in {wait} seconds." if wait else " Try again shortly, or pick another model."), "rate_limit")
        raise GroqError(f"Groq: {err.get('message') or f'HTTP {e.code}'}", err.get("code"))
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise GroqError(f"Could not reach Groq ({getattr(e, 'reason', e)}).", "network")


def list_models(key):
    ids = [m["id"] for m in call("/models", key).get("data", []) if m.get("active", True)]
    ids = [i for i in ids if not any(word in i.lower() for word in NOT_CHAT)]
    rank = {name: n for n, name in enumerate(PREFERRED)}
    return sorted(ids, key=lambda i: (rank.get(i, len(rank)), i))


def complete_any(key, llm, messages):
    """complete(), but if this model is rate-limited, the next preferred model words it instead (for the coach's short lines)."""
    try:
        return complete(key, llm, messages)
    except GroqError as e:
        if e.code != "rate_limit":
            raise
        last = e
    for other in PREFERRED:
        if other == llm:
            continue
        try:
            return complete(key, other, messages)
        except GroqError as e:
            last = e
    raise last


def complete(key, llm, messages):
    body = {"model": llm, "messages": messages, "temperature": 0.2, "max_completion_tokens": 1200}
    if "gpt-oss" in llm:
        body["reasoning_effort"] = "low"   # otherwise its thinking can use up the whole budget and the answer comes back empty
    msg = call("/chat/completions", key, body)["choices"][0]["message"]
    return re.sub(r"<think>.*?</think>", "", msg.get("content") or "", flags=re.S).strip()


# ---------- reading the question ----------
PIECE_WORDS = {"knight": chess.KNIGHT, "bishop": chess.BISHOP, "rook": chess.ROOK, "queen": chess.QUEEN, "king": chess.KING, "pawn": chess.PAWN}
SAN_LIKE = re.compile(r"(?<![\w-])([KQRBNkqrbn]?[a-h]?[1-8]?x?[a-h][1-8](?:=?[QRBNqrbn])?|[O0]-[O0](?:-[O0])?)[+#!?]*(?![\w-])")
SQUARE_AFTER = re.compile(r"\b(?:on|at|square|from)\s+([a-h][1-8])\b", re.I)
PIECE_MOVE = re.compile(r"\b(knight|bishop|rook|queen|king|pawn)\s+(?:to|takes|captures|x|on to|onto)\s+([a-h][1-8])\b", re.I)
WANTS_ANSWER = re.compile(r"\b(answer|solution|reveal|give up|just tell me|tell me the (?:best )?move|what(?:'s| is) the best move|best move)\b", re.I)
ABOUT_LAST = re.compile(r"\b(my move|last move|that move|this move|the move|why (?:is|was) (?:it|this|that)|mistake|blunder|inaccuracy|miss|taken back|bad|good)\b", re.I)


def parse_move(board, tok):
    tok = tok.replace("0", "O") if tok[0] == "0" else tok
    tries = [tok]
    if tok[0] in "nbrqk":
        tries.append(tok[0].upper() + tok[1:])
    for t in tries:
        try:
            return board.parse_san(t)
        except ValueError:
            continue
    return None


def read_question(board, text):
    """What the question points at: moves in the position, a line of moves, squares, and moves that are not legal."""
    squares = {m.group(1).lower() for m in SQUARE_AFTER.finditer(text)}
    for m in re.finditer(r"\bthe\s+(?:white |black )?(?:knight|bishop|rook|queen|king|pawn)\s+(?:on|at)\s+([a-h][1-8])\b", text, re.I):
        squares.add(m.group(1).lower())
    tokens = []
    for m in SAN_LIKE.finditer(text):
        tok = m.group(1)
        if len(tok) == 2 and tok.lower() in squares:
            continue  # "the knight on e4": a square, not the pawn move e4
        tokens.append(tok)
    for m in PIECE_MOVE.finditer(text):
        kind, to = PIECE_WORDS[m.group(1).lower()], chess.parse_square(m.group(2).lower())
        for mv in board.legal_moves:
            if mv.to_square == to and board.piece_type_at(mv.from_square) == kind:
                tokens.append(board.san(mv))

    # A line: the tokens play one after another from this position.
    line, b = [], board.copy()
    for tok in tokens:
        mv = parse_move(b, tok)
        if mv is None:
            break
        line.append(mv)
        b.push(mv)
    if len(line) < 2:
        line = []

    moves, illegal = [], []
    for tok in tokens[len(line):] if line else tokens:
        mv = parse_move(board, tok)
        if mv is not None:
            if mv not in moves:
                moves.append(mv)
        elif not (len(tok) == 2 and tok[0] in "abcdefgh"):
            illegal.append(tok)
    if line and line[0] not in moves:
        moves.insert(0, line[0])  # a what-if line also gets its first move judged
    return {"moves": moves[:MAX_MENTIONS], "line": line, "squares": sorted(squares), "illegal": illegal[:2]}


# ---------- facts ----------
def side(color):
    return "White" if color else "Black"


def outlook(white):
    """A White expected score in words, so the wording never has to interpret the number."""
    lead = "White" if white >= 50 else "Black"
    gap = abs(white - 50)
    if gap < 3:
        return "about equal"
    if gap < 10:
        return f"{lead} is slightly better"
    if gap < 25:
        return f"{lead} is clearly better"
    return f"{lead} is winning"


def piece_at(board, s):
    p = board.piece_at(s)
    return f"the {side(p.color).lower()} {chess.piece_name(p.piece_type)} on {chess.square_name(s)}" if p else chess.square_name(s)


class Facts:
    def __init__(self):
        self.items = []

    def add(self, text, arrows=()):
        self.items.append({"id": f"F{len(self.items) + 1}", "text": text, "arrows": [list(a) for a in arrows][:4]})

    def text(self):
        return "\n".join(f"{f['id']}: {f['text']}" for f in self.items)


def sf_pct(white_cp):
    import review
    return round(review.win_pct(white_cp), 1)


def sf_review_facts(facts, board, m, who, hide):
    """Stockfish's verdict on one move, with the rule-based reasons (the hosted copy has no model)."""
    import review
    r = review.check_move(board.fen(), m.uci())
    mover = side(board.turn)
    w = sf_pct(r["white_cp"])
    cost = f", it gives up {r['loss']}% win chance" if r["loss"] >= 1 else ""
    facts.add(f"{who} {r['san']}{' (played from the current position)' if who == 'The move' else ''}: Stockfish rates it \"{r['label']}\"{cost}. "
              f"After it White's expected score is {w}%, so {outlook(w)}.",
              [[coach.sq(m.from_square), coach.sq(m.to_square), coach.GREEN if r["loss"] < 5 else coach.RED]])
    notes, _ = coach.explain(board, m, "You")
    for n in notes[:3]:
        facts.add(f"About {r['san']}, right after it is played (in this note \"you\" means {mover}, whoever the user is): {n}")
    if not hide and r["best"] != m.uci():
        b = chess.Move.from_uci(r["best"])
        facts.add(f"Instead of {r['san']}, Stockfish prefers {r['best_san']}. Its line: {r['line']}.",
                  [[coach.sq(b.from_square), coach.sq(b.to_square), coach.TEAL]])


def sf_position_facts(facts, board, hide):
    import review
    turn = board.turn
    a = review.analysis(board.fen(), 3)
    lines = a["lines"]
    if not lines:
        return
    w = sf_pct(lines[0]["white_cp"])
    facts.add(f"Right now Stockfish gives White an expected score of {w}% (50% is equal), so {outlook(w)}.")
    best = chess.Move.from_uci(lines[0]["uci"][0])
    if hide:
        kind = "a check" if board.gives_check(best) else "a capture" if board.is_capture(best) else "a quiet move"
        facts.add(f"Hint: Stockfish's best move for {side(turn)} is {kind} with the {coach.name(board, best.from_square)}. (The move itself is hidden.)")
    else:
        top = ", ".join(f"{l['san'][0]} ({sf_pct(l['white_cp']) if turn else round(100 - sf_pct(l['white_cp']), 1)}%)" for l in lines[:3])
        facts.add(f"Stockfish's top moves for {side(turn)}: {top}.", [[coach.sq(best.from_square), coach.sq(best.to_square), coach.TEAL]])
        pv = [chess.Move.from_uci(u) for u in lines[0]["uci"][:6]]
        if len(pv) >= 2:
            facts.add(f"Stockfish's main line: {board.variation_san(pv)}.",
                      [[coach.sq(x.from_square), coach.sq(x.to_square), coach.TEAL if i % 2 == 0 else coach.RED] for i, x in enumerate(pv[:3])])


def review_facts(facts, model, moves, board, m, who, hide):
    """The model's verdict on one move and the reasons it can check."""
    if model is None:
        return sf_review_facts(facts, board, m, who, hide)
    d = coach.review(model, [m.uci()], base=board) if moves is None else coach.review(model, moves + [m.uci()])
    mover = side(board.turn)
    w = d["yours"] if board.turn else round(100 - d["yours"], 1)
    facts.add(f"{who} {d['san']}{' (played from the current position)' if who == 'The move' else ''}: the model rates it \"{d['label']}\", "
              f"{d['yours']}% for {mover}, so after it {outlook(w)}.", d["arrows"][:3])
    for reason in d["why"]:
        facts.add(f"About {d['san']}: {reason}")
    for n in (d["notes"] + d["intent"])[:3]:
        facts.add(f"About {d['san']}, right after it is played (in this note \"you\" means {mover}, whoever the user is): {n}")
    if not hide and d["better"]:
        b = d["better"]
        facts.add(f"Instead of {d['san']}, the model prefers {b['san']} ({b['pct']}%).",
                  [[b["uci"][:2], b["uci"][2:4], coach.TEAL]])


def position_facts(facts, model, board, hide):
    turn = board.turn
    state = coach.game_state(board)
    if state:
        facts.add(f"The game is over: {state}.")
        return
    bal = coach.balance(board, chess.WHITE)
    facts.add("Material is level." if bal == 0 else
              f"{side(bal > 0)} is ahead by {coach.points(abs(bal))} of material (pawn 1, knight and bishop 3, rook 5, queen 9).")
    if board.is_check():
        facts.add(f"{side(turn)} is in check.")

    rows = []
    if model is None:
        sf_position_facts(facts, board, hide)
    else:
        with model.lock:
            s = model.search(board, SEARCH_SIMS)
            rows = [r for r in coach.root_table(s) if r[2] is not None]
            line = coach.principal_line(s, board, 6)
    if rows:
        w = coach.white_pct(coach.win_pct(rows[0][2]), turn)
        facts.add(f"Right now the model gives White {w}% (its expected score; 50% is equal), so {outlook(w)}.")
        best = rows[0][0]
        if hide:
            kind = "a check" if board.gives_check(best) else "a capture" if board.is_capture(best) else "a quiet move"
            facts.add(f"Hint: the model's best move for {side(turn)} is {kind} with the {coach.name(board, best.from_square)}. (The move itself is hidden.)")
        else:
            top = ", ".join(f"{board.san(r[0])} ({coach.win_pct(r[2])}%)" for r in rows[:3])
            facts.add(f"The model's top moves for {side(turn)}: {top}.", [[coach.sq(best.from_square), coach.sq(best.to_square), coach.TEAL]])
            if len(line) >= 2:
                facts.add(f"The model's main line: {board.variation_san([x[0] for x in line])}.",
                          [[coach.sq(x[0].from_square), coach.sq(x[0].to_square), coach.TEAL if i % 2 == 0 else coach.RED] for i, x in enumerate(line[:3])])

    # Captures that win material, for both sides.
    for color in (turn, not turn):
        where = board if board.turn == color else coach.passed(board)
        if where is None:
            continue
        found = coach.threats(board, color)[:2]
        for mv, gain, mate in found:
            what = "checkmate" if mate else f"wins the {coach.name(where, mv.to_square)} on {coach.sq(mv.to_square)} ({coach.points(gain)}, after the recaptures on that square)"
            if color == turn and hide:
                facts.add(f"Hint: {side(color)} has a move that {'gives checkmate' if mate else f'wins {coach.points(gain)} of material'}. (The move itself is hidden.)")
                break
            if color == turn:
                facts.add(f"{side(color)} can play {where.san(mv)}, which {what}.", [[coach.sq(mv.from_square), coach.sq(mv.to_square), coach.GREEN]])
            else:
                facts.add(f"{side(color)} threatens {where.san(mv)}, which {what}.", [[coach.sq(mv.from_square), coach.sq(mv.to_square), coach.RED]])
        if not found:
            facts.add(f"{side(color)} has no capture that wins material right now." if color == turn else
                      f"{side(color)} threatens no capture that wins material right now.")

    # What the opponent would like to do: give them a free move and ask the model.
    p = coach.passed(board)
    if p is not None and not p.is_game_over():
        if model is None:
            import review
            ls = review.ENGINE.lines(p.copy(stack=False), 100_000, multipv=1)
            rows2 = [(ls[0][0],)] if ls else []
        else:
            with model.lock:
                rows2 = coach.root_table(model.search(p, 150))
        if rows2:
            idea = rows2[0][0]
            facts.add(f"If {side(not turn)} could move now, {'Stockfish' if model is None else 'the model'} would play {p.san(idea)}: that is {side(not turn)}'s idea.",
                      [[coach.sq(idea.from_square), coach.sq(idea.to_square), coach.RED]])


def square_facts(facts, board, name):
    s = chess.parse_square(name)
    p = board.piece_at(s)
    if p is None:
        w, b = len(board.attackers(chess.WHITE, s)), len(board.attackers(chess.BLACK, s))
        facts.add(f"{name} is empty. White attacks it with {w} piece(s), Black with {b}.")
        return
    them = [piece_at(board, a) for a in board.attackers(not p.color, s)]
    us = [piece_at(board, a) for a in board.attackers(p.color, s)]
    facts.add(f"{piece_at(board, s).capitalize()} is attacked by {coach.join_names(them) if them else 'nothing'} "
              f"and defended by {coach.join_names(us) if us else 'nothing'}.",
              [[coach.sq(a), name, coach.RED] for a in board.attackers(not p.color, s)][:3])


MINE = re.compile(r"\b(my|i|me|mine)\b", re.I)


def gather(model, board, moves, question, tried, hide, me=None, start=None):
    """me: the user's colour (chess.WHITE/BLACK) or None. start: the FEN the moves are played from (None = the normal start)."""
    facts = Facts()
    if me is not None:
        facts.add(f"The user (\"you\") plays {side(me)}; the opponent plays {side(not me)}. "
                  f"It is {'your' if board.turn == me else 'the opponent' + chr(39) + 's'} turn ({side(board.turn)} to move).")
    # Moves are reviewed from a base board when the game did not start from the normal position.
    seq = None if start else moves
    asked = read_question(board, question)
    for mv in asked["moves"]:
        review_facts(facts, model, seq, board, mv, "The move", hide)
    if asked["line"]:
        b = board.copy()
        for mv in asked["line"]:
            b.push(mv)
        if not b.is_game_over() and model is None:
            import review
            ls = review.analysis(b.fen(), 1)["lines"]
            if ls:
                w = sf_pct(ls[0]["white_cp"])
                facts.add(f"After the line {board.variation_san(asked['line'])}, Stockfish gives White {w}%, so {outlook(w)}, "
                          f"and its best move for {side(b.turn)} there is {ls[0]['san'][0]}.",
                          [[coach.sq(m.from_square), coach.sq(m.to_square), coach.BLUE] for m in asked["line"][:3]])
        elif not b.is_game_over():
            with model.lock:
                rows = [r for r in coach.root_table(model.search(b, SEARCH_SIMS)) if r[2] is not None]
            if rows:
                w = coach.white_pct(coach.win_pct(rows[0][2]), b.turn)
                facts.add(f"After the line {board.variation_san(asked['line'])}, the model gives White {w}%, so {outlook(w)}, "
                          f"and its best move for {side(b.turn)} there is {b.san(rows[0][0])}.",
                          [[coach.sq(m.from_square), coach.sq(m.to_square), coach.BLUE] for m in asked["line"][:3]])
        else:
            facts.add(f"After {board.variation_san(asked['line'])} the game is over: {coach.game_state(b) or b.result()}.")
    other = coach.passed(board)
    for tok in asked["illegal"]:
        mv = parse_move(other, tok) if other is not None else None
        if mv is not None:
            facts.add(f"{other.san(mv)} would be a move for {side(not board.turn)}, but it is {side(board.turn)}'s turn.")
        else:
            facts.add(f"{tok} is not a legal move for either side here.")
    for name in asked["squares"]:
        square_facts(facts, board, name)
    if tried is not None and tried not in asked["moves"]:
        review_facts(facts, model, seq, board, tried, "Your move, which was taken back,", hide)
    elif moves and not asked["moves"] and ABOUT_LAST.search(question):
        # "My move" is the user's own latest move, which may be one before the last move played.
        k = len(moves) - 1
        if me is not None and MINE.search(question):
            while k >= 0 and coach.board_from(moves[:k], fen=start).turn != me:
                k -= 1
        if k >= 0:
            last = chess.Move.from_uci(moves[k])
            before = coach.board_from(moves[:k], fen=start)
            mine = me is not None and before.turn == me
            review_facts(facts, model, None if start else moves[:k], before, last,
                         "Your last move" if mine else "The opponent's last move" if me is not None else "The last move", hide)
    position_facts(facts, model, board, hide)
    if me is not None:
        # Tag every colour with who it is, so a threat or a best move can't be read as the wrong person's.
        tag = {"White": "White (you)" if me else "White (your opponent)", "Black": "Black (your opponent)" if me else "Black (you)"}
        for f in facts.items[1:]:
            f["text"] = re.sub(r"\b(White|Black)\b(?!'s| \()", lambda m: tag[m.group(1)], f["text"])
    return facts


# ---------- wording ----------
TOKEN = re.compile(r"(?<![\w-])(?:[KQRBN][a-h1-8]?x?[a-h][1-8]|[a-h]x[a-h][1-8]|O-O(?:-O)?|[a-h][1-8])(?![\w-])")
PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s?%")
CITE = re.compile(r"\s*[\[(]\s*(F\d+(?:\s*[,;]\s*F\d+)*)\s*[\])]")


def unsupported(answer, allowed):
    """Moves, squares and percentages in the answer that appear nowhere in the facts or the question.
    A percentage may be rounded, so it only has to be within 1 of one in the facts."""
    bad = {t for t in TOKEN.findall(answer) if t not in allowed}
    known = [float(p) for p in PERCENT.findall(allowed)]
    bad |= {p + "%" for p in PERCENT.findall(answer) if not any(abs(float(p) - k) <= 1 for k in known)}
    return sorted(bad)


def prompt(hide, engine="the model"):
    return ("You write the words for a chess coach. A chess engine has already analysed the position, and its findings are "
            "the numbered facts in the user's message. You do no chess analysis yourself.\n"
            "- Use only the facts. Do not mention any move, square, piece placement, evaluation, line or tactic that is not in them, and do not guess.\n"
            "- Do not combine facts into new chess conclusions. For example, a threat a move makes may stop working after later moves: only say it still works if a fact says so. "
            "Use the words given for who is better (such as \"Black is slightly better\") rather than reading the percentages yourself.\n"
            "- Cite the facts you use in square brackets, like [F2], at the end of the sentence. The user's board shows the arrows of cited facts.\n"
            "- Answer the question first. If the facts do not answer it, say so in one sentence and say what they do show.\n"
            f"- Percentages are {engine}'s expected score, its opinion, so say \"{engine}\".\n"
            "- General chess principles are fine, for example why trades help the side that is ahead, as long as they name no moves or squares.\n"
            + ("- Facts marked Hint hide the move on purpose: the user wants to find it. Never guess it.\n" if hide else "")
            + "- At most 90 words of plain text, no lists, headings or tables. Speak to the user as \"you\".\n"
            "- If a fact says which colour the user plays, \"you\" is ONLY that colour. The other colour is \"your opponent\" (or White/Black), "
            "never \"you\". On the opponent's turn, their best moves and threats are what your opponent can do to you, not advice for you.")


def colour(me):
    return {"w": chess.WHITE, "b": chess.BLACK}.get(me)


def chat(model, key, llm, messages, moves=None, fen=None, page="", mode="", tried=None, hide=False, me=None, start=None):
    """The answer, the arrows of the facts it cites, and the facts, so the page can show where it came from.
    me: "w"/"b", the colour the user plays on this page. start: the FEN that `moves` are played from."""
    me = colour(me)
    board = coach.board_from(moves, fen=start) if moves is not None else chess.Board(fen)
    if fen and board.fen().split(" ")[:4] != chess.Board(fen).fen().split(" ")[:4]:
        board, moves, start = chess.Board(fen), None, None   # the moves don't lead to the board on screen: trust the board
    history = [{"role": m["role"], "content": m["content"][:1500]} for m in messages
               if isinstance(m, dict) and m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)][-7:]
    if not history or history[-1]["role"] != "user":
        raise ValueError("no question to answer")
    question = history[-1]["content"]
    hide = hide and not WANTS_ANSWER.search(question)
    tried_move = None
    if tried:
        tried_move = chess.Move.from_uci(tried)
        if tried_move not in board.legal_moves:
            tried_move = None
    facts = gather(model, board, moves, question, tried_move, hide, me, start)

    allowed = facts.text() + "\n" + question
    msgs = [{"role": "system", "content": prompt(hide, "Stockfish" if model is None else "the model")}] + history[:-1] + [
        {"role": "user", "content": f"Question: {question}\n\nFacts about the current position ({side(board.turn)} to move"
                                    f"{'' if me is None else f'; the user plays {side(me)}'}):\n{facts.text()}"}]
    answer, grounded = None, False
    for _ in range(2):
        text = complete(key, llm, msgs)
        extra = unsupported(CITE.sub("", text), allowed)
        if not extra and text:
            answer, grounded = text, True
            break
        msgs += [{"role": "assistant", "content": text},
                 {"role": "user", "content": f"Your answer mentions {', '.join(extra) or 'nothing'} which is not in the facts. Rewrite it using only the facts, with citations."}]

    by_id = {f["id"]: f for f in facts.items}
    if grounded:
        cited = [i.strip() for group in CITE.findall(answer) for i in re.split(r"[,;]", group)]
        reply = CITE.sub("", answer).strip()
        # Facts about a move the answer names count as cited too, so their arrows show even without a citation.
        named = {t for t in TOKEN.findall(reply) if len(t) > 2}
        cited += [f["id"] for f in facts.items if f["arrows"] and named & set(TOKEN.findall(f["text"])) and f["id"] not in cited]
    else:
        cited = [f["id"] for f in facts.items[:5]]
        reply = "Groq's answer added claims that are not in the analysis, so here is the analysis itself:\n" + \
                "\n".join("- " + by_id[i]["text"] for i in cited)
    arrows, seen = [], set()
    for i in cited:
        for a in by_id.get(i, {}).get("arrows", []):
            if (a[0], a[1]) not in seen and len(arrows) < MAX_ARROWS:
                seen.add((a[0], a[1]))
                arrows.append(a)
    return {"reply": reply, "arrows": arrows, "touched": bool(arrows), "grounded": grounded,
            "facts": [f["text"] for f in facts.items], "cited": [by_id[i]["text"] for i in cited if i in by_id]}


# ---------- one or two coach sentences from Stockfish's facts (Play & Coach) ----------
ARROW_TAG = re.compile(r"\[?\bARROW[:\s]+([KQRBNa-hxO1-8=+#-]+)\s+(green|red|blue|yellow)\b\]?", re.I)
ARROW_COLOUR = {"green": "g", "red": "r", "blue": "b", "yellow": "y"}


def coach_arrows(found, facts_text, fens, limit=4):
    """Groq's ARROW requests -> [[from, to, colour]]. Only moves named in the facts, and only if the move is legal on one
    of the boards the page shows (fens), so Groq can point at the facts but never invent a move."""
    named = set(TOKEN.findall(facts_text))
    boards = []
    for f in fens or []:
        try:
            boards.append(chess.Board(str(f)))
        except ValueError:
            pass
    out, seen = [], set()
    for san, col in found:
        san = san.strip(".,").rstrip("+#!?")
        pair = re.fullmatch(r"[KQRBN]?([a-h][1-8])[-x]?([a-h][1-8])", san)
        if pair:
            # "f3-e5": what a piece covers. Allowed if a piece stands on f3 and attacks e5 on one of the boards shown.
            a, z = chess.parse_square(pair.group(1)), chess.parse_square(pair.group(2))
            if (a, z) not in seen and len(out) < limit and any(b.piece_at(a) and z in b.attacks(a) for b in boards):
                seen.add((a, z))
                out.append([pair.group(1), pair.group(2), ARROW_COLOUR[col.lower()]])
            continue
        if san not in named:
            continue
        for b in boards:
            try:
                m = b.parse_san(san)
            except ValueError:
                continue
            k = (m.from_square, m.to_square)
            if k not in seen and len(out) < limit:
                seen.add(k)
                out.append([chess.square_name(m.from_square), chess.square_name(m.to_square), ARROW_COLOUR[col.lower()]])
            break
    return out


OPENING_STYLE = (
    "You are a friendly chess opening teacher talking to the player as \"you\". In two or three short sentences (at most 60 words) "
    "explain why the move is good and the idea behind it: what it does now and how it fits the opening's plan. "
    "You may use general opening principles in words (development, the centre, king safety, tempo, pawn structure) without naming new moves or squares. ")


PUZZLE_STYLE = (
    "You are a fun, encouraging chess puzzle coach talking to the player as \"you\". In two short sentences explain why the solution "
    "works (what the first move does and what it wins or forces), then add ONE short fun-fact sentence about the game using the names, "
    "titles, ratings, event or year in the fun-fact material, in a casual tone like \"FM X had just blundered with Bc4 here\". "
    "At most 75 words in total. If the player did not find it, be kind about it. "
    "Say what the move wins, trades or forces only as the facts state it (the captures and material in the facts are exact): "
    "never claim the player wins or regains material unless a fact says so. If the puzzle is from the player's own game, the fun "
    "fact is about what YOU played there, never that the opponent blundered. "
    "You don't know who won the game or what was played after the puzzle: never say who won, beat or lost. ")


REVIEW_STYLE = (
    "You are an energetic, funny chess commentator in the style of a popular chess YouTuber, reviewing the player's game with them "
    "and talking to them as \"you\". In three to six short sentences (at most 120 words): say what the move tried to do, why it was "
    "good or bad (the threat it missed or allowed, using the facts), what Stockfish wanted instead and the idea behind it, and then "
    "what actually happened next in the game (the moves in \"what happened next\"), for example whether your opponent punished it or "
    "missed it. Show the intention behind the lines: when a fact says \"Move by move, ... goes\", walk through the key moves "
    "of that line in order (for example: first the rook takes on f6, giving itself up; the pawn has to take back; then the queen "
    "checks on h2), using the words of that fact, so the player sees the idea, not just the moves. For a mistake, say what the "
    "other side should have played to punish it and how that line works. "
    "Be concrete and lively, with a little humour, but never mean. "
    "You may describe Stockfish's line and the game's next moves move by move as they are written in the facts. ")


BRILLIANT_STYLE = REVIEW_STYLE + (
    "This move is BRILLIANT, a real sacrifice that works, so go all out: hype it up like the YouTuber losing their mind on stream "
    "(for example \"OH MY GOODNESS!\", \"what a move!\", \"absolutely disgusting... in the best way\"), with one or two exclamations and "
    "real excitement, but still explain concretely why the sacrifice works using the facts and Stockfish's line. "
    "If the facts say the opponent played it, give them the credit and hype it all the same. ")


SHORT_STYLE = (
    "You are a friendly chess coach talking to the player as \"you\". This move is a normal one: say in ONE short sentence "
    "(at most 22 words) what it does or what idea it follows. ")
MOVE_NO = re.compile(r"\b\d+\s*(?:\.\s*\.\s*\.|…|\.)\s*(?=[KQRBNa-hO])")


def coach_line(key, llm, facts, fens=None, style=None):
    """Words the coach's facts as one or two plain sentences to the player, plus arrows Groq asks for.
    Like chat(): every move, square or percentage in the words must appear in the facts, else one rewrite, else None
    (the page keeps the facts). Returns {"text", "arrows"} or None. style="opening": explain a lesson move instead."""
    facts = [str(f)[:600] for f in facts if str(f).strip()][:24]
    if not facts:
        return None
    text = "\n".join(f"- {f}" for f in facts)
    draw = bool(fens)
    msgs = [{"role": "system", "content":
             (OPENING_STYLE if style == "opening" else PUZZLE_STYLE if style == "puzzle" else REVIEW_STYLE if style == "review" else BRILLIANT_STYLE if style == "brilliant" else SHORT_STYLE if style == "short" else
              "You are a friendly, direct chess coach talking to the player as \"you\". Turn the facts into one or two short sentences "
              "(at most 45 words) that explain the idea: what the move does wrong or right and why it matters. ") +
             "Use only the facts: do not mention any move, square, piece placement or number that is not in them, and do not guess. "
             "If a fact says not to suggest a move, do not name any move other than the ones already in the facts. " +
             ("Do not invent what a line achieves: claims about material, trades or checkmate only if a fact says so. "
              if style in ("review", "brilliant") else
              "Do not interpret a line of moves: no claims about trades, exchanges, attacks, plans or what a line achieves unless a fact says it; "
              "you may say a line is Stockfish's line. ") +
             "\"You\" is only the player; the opponent is \"your opponent\" (or Stockfish if the facts say so). "
             "Plain text: no lists, headings, bold or quotes. Never write move numbers: write Nf3, not 12. Nf3 or 12...Nf3."
             + ("\nYou can draw arrows on the player's board. After your sentences, add up to 4 lines of the form"
                "ARROW <move> <colour>, where <move> is a move written exactly as in the facts (like Nf3 or exd5) and <colour> is "
                "green (a good move for the player), red (the player's bad move or a threat against them) or blue (the opponent's move). "
                "To show what a piece covers or attacks, use two squares instead: ARROW f3-e5 blue (from the square the piece stands on "
                "to a square it attacks; blue = control, red = attacking a piece). "
                "Draw only what your sentences talk about. Example:\nARROW Nf3 green\nARROW f3-e5 red" if draw else "")},
            {"role": "user", "content": f"Facts from Stockfish:\n{text}"}]
    for _ in range(2):
        out = complete_any(key, llm, msgs) or ""
        found = ARROW_TAG.findall(out)
        words = MOVE_NO.sub("", re.sub(r"\n{2,}", "\n", ARROW_TAG.sub("", out))).strip()
        bad = unsupported(words, text)
        if words and not bad:
            return {"text": words, "arrows": coach_arrows(found, text, fens) if draw else []}
        msgs += [{"role": "assistant", "content": out},
                 {"role": "user", "content": f"You mentioned {', '.join(bad) or 'nothing'}, which is not in the facts. Rewrite using only the facts."}]
    return None
