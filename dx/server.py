"""Chess trainer website: python trainer/server.py  (or double-click run_trainer.bat), then http://127.0.0.1:8770

Loads the best rated checkpoint for inference only. It never trains and never writes to checkpoints/."""
import argparse
import hashlib
import hmac
import json
import logging
import secrets
import os
import socket
import threading
import traceback
import webbrowser

from flask import Flask, jsonify, request, send_file

HERE = os.path.dirname(os.path.abspath(__file__))


def options(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8770)))
    ap.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"), help="0.0.0.0 to accept connections from other machines")
    ap.add_argument("--public", action="store_true", help="website mode: serves the comment-free build in dist/, no local-only extras")
    ap.add_argument("--domain", default=os.environ.get("DOMAIN", ""), help="your site's domain(s), comma separated, e.g. example.com,www.example.com")
    ap.add_argument("--no-model", action="store_true", default=bool(os.environ.get("DX_NO_MODEL")),
                    help="Stockfish only: the trained model is not loaded (and its legacy pages are off)")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--inline", action="store_true", help="review games the way the website does (in ~40 s requests), for testing")
    args = ap.parse_args(argv)
    args.hosted = False
    return args


def hosted_options():
    """A serverless host (Vercel): Stockfish only, the page is served as static files, nothing runs between requests."""
    args = options([])
    args.public = args.no_model = args.no_browser = args.hosted = True
    return args


def main():
    args = options()
    if args.public:
        args.no_browser = True
        if not os.path.exists(os.path.join(HERE, "dist", "index.html")):
            raise SystemExit("No public build yet: run  python trainer/build.py --public  first.")

    # Windows lets two servers share a port, and each would load its own copy of the model onto the GPU.
    url = f"http://127.0.0.1:{args.port}"
    with socket.socket() as probe:
        probe.settimeout(1)
        running = probe.connect_ex(("127.0.0.1", args.port)) == 0
    if running:
        print(f"The trainer is already running at {url}. To load new code, close its window first.", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        return
    app = create_app(args)
    shown = url if args.host in ("127.0.0.1", "localhost") else f"http://{args.host}:{args.port}"
    print(f"\n  Chess trainer running at {shown}{'  (website mode)' if args.public else '  (close this window to stop it)'}\n", flush=True)
    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        from waitress import serve  # a production server, if installed (pip install waitress)
    except ImportError:
        if args.public:
            print("  Tip: pip install waitress  for a production-grade server.", flush=True)
        app.run(host=args.host, port=args.port, threaded=True, use_reloader=False)
    else:
        serve(app, host=args.host, port=args.port, threads=16)


def create_app(args):
    import ask
    import chesscom
    import coach
    import review as deep  # the /api/review route below is also called review
    import repertoire
    import puzzles
    import accounts
    import kv
    import chess
    model = None
    if not args.no_model:
        print("Loading the trained model…", flush=True)
        model = coach.Model()
        model.search(coach.board_from([]), 8)  # build the GPU graphs now so the first move is quick
        print(f"Model ready: step {model.step}, rating {model.elo}, on {model.device}", flush=True)
    if args.hosted:
        deep.QUEUE.inline = True   # no background work between requests: each request reviews what it can

    app = Flask(__name__, static_folder=None)
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    groq_models = {}  # hash of a key -> its model list, so loading the page does not call Groq every time (the key itself is not kept)

    def key_id(key):
        return hashlib.sha256(key.encode("utf-8")).hexdigest()

    def models_for(key, fetch=False):
        k = key_id(key)
        if k not in groq_models and fetch:
            groq_models[k] = ask.list_models(key)
        return groq_models.get(k) or []

    allowed = {f"127.0.0.1:{args.port}", f"localhost:{args.port}"}
    for dom in filter(None, (x.strip().lower() for x in args.domain.split(","))):
        allowed |= {dom, f"{dom}:{args.port}", f"{dom}:443", f"{dom}:80"}

    @app.before_request
    def only_this_site():
        # Other websites must not be able to post to this server from a visitor's browser (CSRF).
        origin = request.headers.get("Origin")
        if args.hosted:   # the host's own domains (and preview addresses): a request from a page must come from this same site
            if origin and origin.split("://", 1)[-1].lower() != request.host.lower():
                return jsonify({"error": "forbidden"}), 403
            return None
        if request.host.lower() not in allowed or (origin and origin.split("://", 1)[-1].lower() not in allowed):
            return jsonify({"error": "forbidden"}), 403

    def req_key():
        """The visitor's Groq key, sent by their browser with each request. Never stored on the server."""
        k = request.headers.get("X-Groq-Key")
        if not k:
            return None
        try:
            return ask.clean_key(k)
        except ask.GroqError:
            return None

    def page_file(name):
        """The comment-free build in website mode, the working files otherwise."""
        if args.public:
            return os.path.join(HERE, "dist", "index.html" if name == "chess-trainer.html" else name)
        return os.path.join(HERE, name)

    def user_of(d):
        """The chess.com username, or "guest" for games played or imported without one."""
        return chesscom.clean_user(d.get("user")) if d.get("user") else "guest"

    def guarded(fn):
        def wrapper():
            d = request.get_json(force=True, silent=True) or {}
            dev = None
            if d.get("device"):   # this page runs Stockfish itself: send it the positions instead of using ours
                cache = d.pop("device_evals", None)
                pin = d.pop("device_pin", None)
                dev = {"cache": cache if isinstance(cache, dict) else {}, "pin": pin if isinstance(pin, dict) else {}, "pin_out": {}}
            token = deep.DEVICE.set(dev)
            try:
                return jsonify(fn(d))
            except deep.NeedEval as n:
                return jsonify({"need": n.items[:400], "pin": {**dev["pin"], **dev["pin_out"]}})
            except ValueError as e:
                return jsonify({"error": str(e)}), 400
            except Exception as e:
                traceback.print_exc()
                return jsonify({"error": f"{type(e).__name__}: {e}"}), 500
            finally:
                deep.DEVICE.reset(token)
        wrapper.__name__ = fn.__name__
        return wrapper

    @app.get("/")
    def index():
        r = send_file(page_file("chess-trainer.html"), mimetype="text/html")
        r.headers["Cache-Control"] = "no-store"
        return r

    PAGES = {"games", "review", "report", "drills", "play", "repertoire", "puzzles", "analysis", "account",
             "coachold", "openings", "judge", "find", "finish"}
    SCRIPTS = {"games.js", "repertoire.js", "play.js", "puzzles.js", "analysis.js", "account.js"}

    ENGINE_FILES = {"stockfish-19-lite-single.js": "text/javascript", "stockfish-19-lite-single.wasm": "application/wasm",
                    "stockfish-19-lite.js": "text/javascript", "stockfish-19-lite.wasm": "application/wasm"}

    @app.after_request
    def isolate(r):
        """Cross-origin isolation, so the browser can run Stockfish on several cores (as on the website)."""
        r.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        r.headers.setdefault("Cross-Origin-Embedder-Policy", "require-corp")
        return r

    @app.get("/engine/<name>")
    def engine_file(name):
        """Stockfish for the browser (stockfish.js, GPL-3.0, see engine/Copying.txt): reviews run on the visitor's device."""
        if name not in ENGINE_FILES:
            return jsonify({"error": "not found"}), 404
        r = send_file(os.path.join(HERE, "engine", name), mimetype=ENGINE_FILES[name])
        r.headers["Cache-Control"] = "public, max-age=604800"
        return r

    @app.get("/<page>")
    def page_route(page):
        """Clean addresses (/puzzles, /review…): every page is the same app, which opens the right screen.
        The page's scripts are served from here too."""
        if page in SCRIPTS:
            r = send_file(page_file(page), mimetype="text/javascript")
            r.headers["Cache-Control"] = "no-store"
            return r
        if page not in PAGES:
            return jsonify({"error": "not found"}), 404
        return index()

    @app.get("/api/status")
    def status():
        if model is None:
            return jsonify({"step": None, "elo": None, "device": None, "engine": "stockfish", "model": False, "storage": kv.kind()})
        return jsonify({"step": model.step, "elo": model.elo, "device": model.device, "model": True})

    @app.get("/api/storage")
    def storage_check():
        """Open /api/storage on the site to see whether accounts can be saved (names only, never values)."""
        names = sorted(k for k in os.environ if any(w in k for w in ("KV_", "REDIS", "UPSTASH")))
        return jsonify({"storage": kv.kind(), "check": kv.check(), "variables_found": names})

    @app.post("/api/move")
    @guarded
    def move(d):
        if model is None:   # Stockfish answers instead (Drills' "convert the win")
            fen = d.get("fen") or chess.STARTING_FEN
            r = deep.bot_move(fen, [str(u) for u in d.get("moves") or []], 2200)
            cp = r["white_cp"]
            white = 100.0 if r["state"] == "checkmate" and cp is None else round(deep.win_pct(cp), 1) if cp is not None else 50.0
            return {"uci": r["uci"], "san": r["san"], "white": white, "state": r["state"]}
        return coach.model_move(model, d.get("moves", []), int(d.get("level", 2)), bool(d.get("vary")), d.get("among"), bool(d.get("hint")),
                                bool(d.get("secret")), d.get("fen") or None)

    # ---------- chess.com games, deep review, report, plan, drills ----------
    games_seen = {}  # user -> {id: summary}, so a review can be started by id

    @app.post("/api/games")
    @guarded
    def games(d):
        user = chesscom.clean_user(d.get("user"))
        gs = chesscom.recent(user, int(d.get("limit", 50)), d.get("time_class") or None, bool(d.get("fresh")))
        games_seen.setdefault(user, {}).update({g["id"]: g for g in gs})
        out = []
        for g in gs:
            r = deep.load(user, g["id"])
            row = {k: v for k, v in g.items() if k != "pgn"}
            row["review"] = deep.light(r) if r else None
            out.append(row)
        try:
            rating = chesscom.ratings(user)
        except chesscom.ChessComError:
            rating = {}
        return {"user": user, "games": out, "ratings": rating}

    def take_evals(user, known, d):
        """The page's own Stockfish did the work: keep its numbers so the review only has to label the moves."""
        depth = "deep" if d.get("deep") else "quick"
        for gid, ev in list((d.get("evals") or {}).items())[:5]:
            if gid in known and ev and not deep.load(user, gid):
                deep.save_partial(user, gid, depth, deep.take_evals(known[gid], ev))

    @app.post("/api/analyse")
    @guarded
    def analyse(d):
        user = chesscom.clean_user(d.get("user"))
        known = games_seen.get(user) or {g["id"]: g for g in chesscom.recent(user, 100)}
        games_seen[user] = known
        ids = d.get("ids") or []
        picked = [known[i] for i in ids if i in known]
        if len(picked) != len(ids):
            raise ValueError("Some of those games are not in your recent chess.com games.")
        take_evals(user, known, d)
        if args.hosted or getattr(args, "inline", False):   # one game per request; the page sends the rest again
            budget = max(8.0, min(40.0, float(d.get("budget") or 40)))
            return deep.QUEUE.inline_run(user, picked, "deep" if d.get("deep") else "quick", budget)
        return {"added": deep.QUEUE.add(user, picked, "deep" if d.get("deep") else "quick"), **deep.QUEUE.status()}

    @app.post("/api/game/pgn")
    @guarded
    def game_pgn(d):
        """One of your recent games' moves, for the page to replay while Stockfish reviews it."""
        user = chesscom.clean_user(d.get("user"))
        known = games_seen.get(user) or {g["id"]: g for g in chesscom.recent(user, 100)}
        games_seen[user] = known
        g = known.get(str(d.get("id")))
        if not g:
            raise ValueError("That game is not in your recent chess.com games.")
        return {"pgn": g["pgn"], "white": g["white"], "black": g["black"], "white_elo": g["white_elo"], "black_elo": g["black_elo"],
                "you_white": g["you_white"]}

    @app.get("/api/analyse/status")
    def analyse_status():
        return jsonify(deep.QUEUE.status())

    @app.post("/api/game_review")
    @guarded
    def game_review(d):
        r = deep.load(user_of(d), str(d.get("id")))
        if not r:
            raise ValueError("That game has not been analysed yet.")
        return r

    @app.post("/api/report")
    @guarded
    def report(d):
        user = chesscom.clean_user(d.get("user"))
        current = d.get("current")
        target = int(d["target"]) if d.get("target") else None
        return deep.saved_report(user, d.get("ids") or None, target, int(current) if current else None)

    @app.post("/api/repertoire")
    @guarded
    def repertoire_api(d):
        user = chesscom.clean_user(d.get("user")) if d.get("user") else None
        done = {r["game"]["id"]: r for r in deep.reviewed(user)} if user else {}
        return {"courses": repertoire.public(), "me": repertoire.personal(user, done)}

    @app.post("/api/drills")
    @guarded
    def drills(d):
        return {"drills": deep.drills(d.get("user")) if d.get("user") else []}

    @app.post("/api/whatif/move")
    @guarded
    def whatif_move(d):
        return deep.bot_move(d.get("fen"), d.get("moves") or [], d.get("elo"))

    @app.post("/api/analysis")
    @guarded
    def analysis(d):
        return deep.analysis(str(d.get("fen") or ""), d.get("multipv") or 3, "deep" if d.get("deep") else "fast", d.get("tab"))

    @app.post("/api/whatif/eval")
    @guarded
    def whatif_eval(d):
        return deep.eval_position(d.get("fen"), d.get("moves") or [])

    # ---------- Play & Coach against Stockfish ----------
    @app.post("/api/play/check")
    @guarded
    def play_check(d):
        return deep.coach_check(d.get("fen"), d.get("uci"))

    @app.post("/api/play/opp")
    @guarded
    def play_opp(d):
        return deep.opp_check(d.get("fen"), d.get("uci"))

    @app.post("/api/coach/say")
    @guarded
    def coach_say(d):
        """Groq words the coach's Stockfish facts (only with a saved key; otherwise the page shows the facts alone)."""
        key = req_key()
        if not key:
            return {"text": None, "reason": "no key"}
        llm = d.get("model") or next(iter(models_for(key)), ask.PREFERRED[0])
        try:
            facts = list(d.get("facts") or []) + deep.line_facts(d.get("lines"))
            out = ask.coach_line(key, llm, facts, [str(f) for f in (d.get("fens") or [])][:4],
                                  style=d.get("style") if d.get("style") in ("review", "brilliant", "short") else None)
        except Exception as e:  # Groq down or out of quota: the facts are still on screen
            traceback.print_exc()
            return {"text": None, "reason": f"{type(e).__name__}"}
        return out or {"text": None, "reason": "ungrounded"}

    # ---------- Puzzles: Lichess, famous games, your own mistakes ----------
    @app.post("/api/puzzle/next")
    @guarded
    def puzzle_next(d):
        user = chesscom.clean_user(d.get("user")) if d.get("user") else None   # puzzles work without a chess.com name
        return puzzles.next_puzzle(user, d.get("mode") or "rated", d.get("rating"), [str(x) for x in (d.get("seen") or [])][-1000:],
                                   [str(x) for x in (d.get("done") or [])][-2000:])

    @app.post("/api/puzzle/rush")
    @guarded
    def puzzle_rush(d):
        return {"puzzles": puzzles.rush_set([str(x) for x in (d.get("seen") or [])][-3000:])}

    @app.post("/api/puzzle/explain")
    @guarded
    def puzzle_explain(d):
        """Groq explains the solution and drops a fun fact about the game (players, event)."""
        key = req_key()
        if not key:
            return {"text": None, "reason": "no key"}
        p = puzzles.find(chesscom.clean_user(d.get("user")) if d.get("user") else None, str(d.get("id")))
        if not p:
            raise ValueError("Unknown puzzle.")
        facts, fens = puzzles.explain_facts(d.get("user"), p, bool(d.get("solved")))
        llm = d.get("model") or next(iter(models_for(key)), ask.PREFERRED[0])
        try:
            out = ask.coach_line(key, llm, facts, fens, style="puzzle")
        except Exception as e:
            traceback.print_exc()
            return {"text": None, "reason": f"{type(e).__name__}"}
        return out or {"text": None, "reason": "ungrounded"}

    opening_rated = {}  # (course, chapter, ply) -> Stockfish's fact about that lesson move

    @app.post("/api/opening/explain")
    @guarded
    def opening_explain(d):
        """Groq explains why a lesson move is good and its idea, from the lesson's note, the board and Stockfish."""
        key = req_key()
        if not key:
            return {"text": None, "reason": "no key"}
        cid, chid, i = str(d.get("course")), str(d.get("chapter")), int(d.get("i", -1))
        facts, before, after, uci = repertoire.move_facts(cid, chid, i, d.get("mode") != "practice")
        k = (cid, chid, i)
        if k not in opening_rated:
            r = deep.check_move(before, uci)
            words = {"best": "Stockfish's top move", "excellent": "excellent", "good": "a good, sound move"}.get(r["label"], r["label"])
            cp = r["white_cp"]
            bal = "about equal" if abs(cp) < 50 else ("White is a little better" if cp > 0 else "Black is a little better") if abs(cp) < 150 \
                else ("White is clearly better" if cp > 0 else "Black is clearly better")
            opening_rated[k] = f"Stockfish rates {r['san']} as {words}; after it the position is {bal}."
        facts.append(opening_rated[k])
        llm = d.get("model") or next(iter(models_for(key)), ask.PREFERRED[0])
        try:
            out = ask.coach_line(key, llm, facts, [before, after], style="opening")
        except Exception as e:
            traceback.print_exc()
            return {"text": None, "reason": f"{type(e).__name__}"}
        return out or {"text": None, "reason": "ungrounded"}

    @app.post("/api/import_pgn")
    @guarded
    def import_pgn(d):
        """A pasted PGN gets the full Game Review. Asked again with the same PGN it carries on (serverless) or reports progress."""
        user = user_of(d)
        s = deep.pgn_summary(d.get("pgn"), d.get("user"), d.get("side"))
        take_evals(user, {s["id"]: s}, {**d, "evals": {s["id"]: d.get("evals")}} if d.get("evals") else d)
        if args.hosted or getattr(args, "inline", False):
            budget = max(8.0, min(40.0, float(d.get("budget") or 40)))
            return {"id": s["id"], **deep.QUEUE.inline_run(user, [s], "deep" if d.get("deep") else "quick", budget)}
        deep.QUEUE.add(user, [s], "deep" if d.get("deep") else "quick", first=True)
        return {"id": s["id"], **deep.QUEUE.status()}

    @app.post("/api/play/finish")
    @guarded
    def play_finish(d):
        user = user_of(d)
        moves = [str(u) for u in d.get("moves") or []]
        if len(moves) < 2:
            raise ValueError("Too short to review.")
        s = deep.play_summary(user, moves, bool(d.get("you_white")), int(d.get("elo") or 1200),
                              d.get("outcome") if d.get("outcome") in ("win", "loss", "draw") else "draw", str(d.get("how") or "")[:40], d.get("mode"))
        if d.get("id") and str(d["id"]).startswith("play-") and str(d["id"])[5:].isdigit():
            s["id"] = str(d["id"])   # the page asking again for a review that didn't fit in one request
        if args.hosted:
            return {"id": s["id"], **deep.QUEUE.inline_run(user, [s], "quick")}
        deep.QUEUE.add(user, [s], "quick", first=True)
        return {"id": s["id"], **deep.QUEUE.status()}

    # ---------- optional accounts (progress follows you; the Groq key never does) ----------
    COOKIE = "dx_session"

    def client_ip():
        fwd = request.headers.get("X-Forwarded-For", "")
        return fwd.split(",")[0].strip() if fwd and request.remote_addr in ("127.0.0.1", "::1") else request.remote_addr

    def with_cookie(body, token):
        r = jsonify(body)
        if token is None:
            r.delete_cookie(COOKIE, path="/")
        else:
            r.set_cookie(COOKIE, token, max_age=accounts.SESSION_DAYS * 86400, httponly=True, samesite="Lax",
                         secure=request.is_secure or request.headers.get("X-Forwarded-Proto") == "https", path="/")
        return r

    def account_call(fn):
        def wrapper():
            try:
                return fn(request.get_json(force=True, silent=True) or {})
            except ValueError as e:
                return jsonify({"error": str(e)}), 400
        wrapper.__name__ = fn.__name__
        return wrapper

    @app.post("/api/account")
    @account_call
    def account_me(d):
        u = accounts.who(request.cookies.get(COOKIE))
        return jsonify({"user": accounts.public(u) if u else None})

    @app.post("/api/account/register")
    @account_call
    def account_register(d):
        token, u = accounts.register(d.get("name"), d.get("password"))
        return with_cookie({"user": u}, token)

    @app.post("/api/account/login")
    @account_call
    def account_login(d):
        token, u = accounts.login(d.get("name"), d.get("password"), client_ip())
        return with_cookie({"user": u}, token)

    @app.post("/api/account/logout")
    @account_call
    def account_logout(d):
        accounts.logout(request.cookies.get(COOKIE))
        return with_cookie({"user": None}, None)

    @app.post("/api/account/state")
    @account_call
    def account_state(d):
        return jsonify(accounts.save_state(request.cookies.get(COOKIE), d.get("state"), d.get("t"), d.get("base")))

    # ---------- the legacy pages sit behind a password ----------
    pw_file = os.path.join(HERE, ".legacy_pw")

    def pw_hash(pw, salt):
        return hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt), 200_000).hex()

    @app.post("/api/legacy")
    @guarded
    def legacy(d):
        """{} -> whether a password is set; {password} -> check it, or set it the first time ({password, set: true})."""
        saved = None
        if os.path.exists(pw_file):
            with open(pw_file, encoding="utf-8") as f:
                saved = json.load(f)
        pw = d.get("password")
        if pw is None:
            return {"has_password": bool(saved)}
        pw = str(pw)
        if not saved:
            if args.public:   # on a website, the first visitor must not get to choose it: set it locally, then copy .legacy_pw over
                raise ValueError("These pages are locked on this site.")
            if not d.get("set"):
                raise ValueError("No password yet: choose one first.")
            if len(pw) < 4:
                raise ValueError("Use at least 4 characters.")
            salt = secrets.token_hex(16)
            with open(pw_file, "w", encoding="utf-8") as f:
                json.dump({"salt": salt, "hash": pw_hash(pw, salt)}, f)
            return {"ok": True}
        if not hmac.compare_digest(pw_hash(pw, saved["salt"]), saved["hash"]):
            raise ValueError("Wrong password.")
        return {"ok": True}

    @app.post("/api/drill/check")
    @guarded
    def drill_check(d):
        return deep.check_move(d.get("fen"), d.get("uci"))

    @app.post("/api/review")
    @guarded
    def review(d):
        if model is None:
            raise ValueError("This page needs the trained model, which this copy does not have.")
        out = coach.review(model, d.get("moves", []), int(d.get("sims", 300)))
        # You find your own move on this page, so the best move does not even reach it.
        out.pop("better", None)
        out.pop("best", None)
        out["reply"] = out["reply"][:1]
        return out

    def groq_status(key):
        if not key:
            return {"configured": False, "models": []}
        try:
            return {"configured": True, "models": models_for(key, fetch=True)}
        except ask.GroqError as e:
            return {"configured": True, "models": [], "problem": str(e)}

    @app.post("/api/groq/status")
    @guarded
    def groq_status_route(d):
        return groq_status(req_key())

    @app.post("/api/groq/key")
    @guarded
    def groq_key(d):
        """Checks a key with Groq (raises if Groq refuses it). The browser keeps it; the server does not."""
        key = ask.clean_key(d.get("key"))
        groq_models[key_id(key)] = ask.list_models(key)
        return groq_status(key)

    @app.post("/api/groq/migrate")
    @guarded
    def groq_migrate(d):
        """Running locally, a key saved on this PC by an older version moves into the browser once, and the file goes."""
        if args.public:
            return {"key": None}
        key = ask.load_key()
        if key and os.path.exists(ask.KEY_FILE):
            ask.forget_key()
            return {"key": key}
        return {"key": None}

    @app.post("/api/groq/chat")
    @guarded
    def groq_chat(d):
        key = req_key()
        if not key:
            raise ValueError("Add a Groq API key first.")
        llm = d.get("model") or next(iter(models_for(key)), ask.PREFERRED[0])
        return ask.chat(model, key, llm, d.get("messages") or [], d.get("moves"), d.get("fen"), d.get("page") or "", d.get("mode") or "",
                        d.get("tried"), bool(d.get("hide")), d.get("me"), d.get("start"))

    return app


if __name__ == "__main__":
    main()
