"use strict";
const puzStore = () => {
  const cc = CC();
  return cc.puz || (cc.puz = { rating: 1000, n: 0, streak: 0, best: 0, seen: [], done: [], tab: "rated", log: [] });
};
const PUZ_TABS = [["rated", "Rated"], ["rush", "Rush"], ["chesscom", "Chess.com games"], ["mine", "My mistakes"], ["famous", "Famous games"]];
function startPuzzles() {
  run++;
  const v = { kind: "puzzle", onClick: puzClick };
  view = v;
  board.enabled = false;
  v.step = d => v.see && v.rush && v.rush.over ? rushSeeStep(v, d) : puzNav(v, d);
  puzNext(v);
}
async function puzNext(v) {
  run++;
  const ps = puzStore(), id = run;
  if (ps.tab === "rush") { rushSetup(v); return; }
  Object.assign(v, { p: null, state: "loading", note: `<div class="hd">Finding a puzzle…</div>`, hist: [], sel: null, failed: false, hinted: false,
                     rated: false, delta: null, busy: false, say: null, err: null });
  v.hideAsk = true;
  puzPaint(v);
  let p;
  const pre = v.pre;
  v.pre = null;
  if (pre && pre.tab === ps.tab && Math.abs(pre.rating - ps.rating) <= 150) {
    try { p = await pre.req; } catch (e) { p = null; }
    if (p && (ps.seen.includes(p.id) || (ps.done || []).includes(p.id))) p = null;
  }
  try { p = p || await puzFetch(ps, ps.seen); }
  catch (e) { if (id === run && view === v) { v.state = "error"; v.note = `<div class="msg bad">${esc(e.message)}</div>`; puzPaint(v); } return; }
  if (id !== run || view !== v) return;
  v.p = p;
  ps.seen = ps.seen.filter(x => x !== p.id).concat(p.id).slice(-1500);
  save();
  const req = puzFetch(ps, ps.seen);
  req.catch(() => {});
  v.pre = { tab: ps.tab, rating: ps.rating, req };
  const start = new Pos(p.fen), setup = start.find(p.setup);
  const after = start.play(setup);
  v.you = after.white;
  v.hist = [{ pos: start, m: null, san: null }];
  board.flip(v.you);
  v.state = "setup";
  v.note = puzIntro(v);
  puzPaint(v);
  later(() => {
    v.hist.push({ pos: after, m: setup, san: p.setup_san });
    v.pos = after; v.i = 0; v.state = "solve";
    v.note = puzIntro(v) + `<div class="rp-ask"><b>Your move:</b> find the best move for ${v.you ? "White" : "Black"}.</div>`;
    puzPaint(v);
  }, 650);
}
function puzFetch(ps, seen) {
  return api("/api/puzzle/next", { user: CC().user, mode: ps.tab, rating: ps.rating, seen: seen.slice(-1000), done: ps.done });
}
function puzName(x) { return x ? (x.real || x.name || "?") : "?"; }
function puzReal(x) { return x ? Object.assign({}, x, { name: x.real || x.name }) : x; }
function puzWho(x) { return x ? [x.title, x.name].filter(Boolean).join(" ") + (x.rating ? ` (${x.rating})` : "") : "?"; }
function puzIntro(v) {
  const p = v.p, g = p.game;
  const src = p.src === "lichess" ? `From a real Lichess ${esc((g.perf || "").toLowerCase())} game${(g.white.title || g.black.title) ? ` with a titled player` : ""}.`
    : p.src === "chesscom" ? `From a real chess.com ${esc(g.time_class || "")} game: <b>${esc(puzName(g.white))}</b> vs <b>${esc(puzName(g.black))}</b>.`
    : p.src === "famous" ? `A famous game: <b>${esc(g.white.name)}</b> vs <b>${esc(g.black.name)}</b>, ${esc(g.event)} ${g.year}.`
    : `From <b>your own game</b> against ${esc(g.opp || "?")}. You went wrong here.`;
  return `<div class="hd">${p.src === "mine" ? lbl(p.label) : ""}<span>${puzTitle(v)}</span></div><div class="small">${src}</div>`;
}
function puzTitle(v) {
  const p = v.p;
  const r = p.src === "lichess" ? p.rating : `≈${p.rating}`;
  return `Puzzle rated ${r}`;
}
function puzPaint(v, opts = {}) {
  const ps = puzStore();
  const last = v.hist.length ? v.hist.length - 1 : 0;
  const idx = v.sel == null ? last : v.sel;
  const h = v.hist[idx];
  if (h) {
    let arrows = opts.arrows || [];
    if (!opts.arrows && v.say && v.say.arrows && (idx === 1 || idx === 2)) arrows = arrowsOf(v.say.arrows);
    board.set(h.pos, { last: h.m ? [h.m.from, h.m.to] : null, arrows, badge: opts.badge || h.badge || null });
    board.enabled = v.state === "solve" && !v.busy && idx === last && h.pos.white === v.you;
    board.onMove = m => puzMove(v, m);
  }
  if (v.p) {
    const g = v.p.game, w = { name: g.white.name || "White", rating: g.white.rating, white: true }, b = { name: g.black.name || "Black", rating: g.black.rating, white: false };
    if (g.white.title) w.extra = g.white.title;
    if (g.black.title) b.extra = g.black.title;
    if (board.white) players(b, w); else players(w, b);
  } else players(null, null);
  evalSide(null);
  const rating = ps.tab === "rated"
    ? `<div class="pz-rating"><span class="small">Puzzle rating</span><b>${Math.round(ps.rating)}</b>${v.delta != null ? `<span class="${v.delta >= 0 ? "lc-best" : "lc-blunder"}">${v.delta >= 0 ? "+" : ""}${v.delta}</span>` : ""}
        <span class="small">${ps.n} played · streak ${ps.streak}${ps.best ? ` · best ${ps.best}` : ""}</span></div>`
    : ps.tab === "mine" ? `<div class="small" style="margin:6px 0">Your own mistakes from your reviewed games. Solve one cleanly and it leaves the list; miss it and it comes back.${v.p && v.p.left != null ? ` <b>${v.p.left}</b> left.` : ""}</div>`
    : ps.tab === "chesscom" ? `<div class="small" style="margin:6px 0">Moments from real chess.com games: well-known players, titled players and players at your level. Stockfish found where one side slipped. Unrated.</div>`
    : `<div class="small" style="margin:6px 0">Moments from famous games. Unrated.</div>`;
  const solving = v.state === "solve" || v.state === "setup";
  const ctl = v.state === "over"
    ? `<button class="btn main big" data-g="pz-next">Next puzzle ▶</button>
       <div class="navbtns"><button class="btn" data-g="pz-prev" aria-label="Previous move">◀</button><button class="btn" data-g="pz-fwd" aria-label="Next move">▶</button></div>
       <div class="navbtns" style="grid-template-columns:1fr 1fr">${v.p.src === "lichess" || v.p.src === "chesscom" ? `<a class="btn" href="${esc(v.p.game.url)}" target="_blank" rel="noopener">Game on ${v.p.src === "lichess" ? "Lichess" : "chess.com"} ↗</a>`
         : v.p.src === "mine" ? `<button class="btn" data-g="pz-review">Open the review</button>` : `<span></span>`}<button class="btn" data-g="pz-retry">↻ Try again</button></div>`
    : v.state === "error" ? `<button class="btn main big" data-g="pz-next">Try again</button>`
    : `<div class="navbtns" style="grid-template-columns:1fr 1fr"><button class="btn" data-g="pz-hint" ${solving && !v.busy ? "" : "disabled"}>Hint</button>
       <button class="btn" data-g="pz-show" ${solving && !v.busy ? "" : "disabled"}>Show solution</button></div>
       ${ps.tab === "rated" ? `<div class="small">A hint or the solution counts as a miss for your rating.</div>` : ""}`;
  const moves = v.hist.slice(1).map((x, i) => `<span class="${i + 1 === idx ? "on" : ""}">${x.badge ? `<span class="mi lbl ${x.badge.kind}">${moveIcon(x.badge.kind) || ""}</span>` : ""}${esc(x.san)}</span>`).join(" ");
  panel.innerHTML = `<div class="rv-head"><span class="star">✦</span><span>Puzzles</span></div>
    ${puzTabs()}
    ${rating}
    <div class="coachbox"><div class="face" aria-hidden="true">!!</div><div class="bubble">${v.note}</div></div>
    ${moves ? `<div class="pz-moves mono small">${moves}</div>` : ""}
    <div class="rv-foot">${ctl}</div>`;
  if (v.say && v.say.text && v.state === "over") {
    const b = panel.querySelector(".bubble");
    if (b && !b.querySelector(".pl-say")) b.insertAdjacentHTML("afterbegin", `<div class="pl-say">${esc(v.say.text)}</div>`);
  }
}
function puzNav(v, d) {
  if (v.state !== "over") return;
  const last = v.hist.length - 1;
  v.sel = Math.max(1, Math.min(last, (v.sel == null ? last : v.sel) + d));
  puzPaint(v);
}
async function puzMove(v, m) {
  if (v.state !== "solve" || v.busy) return;
  const p = v.p, pos = v.pos, uci = uciOf(m), want = p.solution[v.i], id = run;
  const after = pos.play(m), san = pos.san(m);
  const mate = !after.moves().length && after.inCheck(after.white);
  let ok = uci === want || mate, alt = false;
  if (!ok && p.src !== "lichess") {
    v.busy = true;
    board.set(after, { last: [m.from, m.to], arrows: [] });
    board.enabled = false;
    try { const r = await api("/api/drill/check", { fen: pos.fen(), uci }); alt = ["best", "great", "brilliant", "excellent"].includes(r.label) && r.loss <= 2; } catch (e) {}
    v.busy = false;
    if (id !== run || view !== v) return;
    ok = alt;
  }
  if (!ok) {
    puzRate(v, 0);
    v.failed = true;
    puzPaint(v, { arrows: [] });
    board.set(after, { last: [m.from, m.to], arrows: [], badge: { s: m.to, kind: "mistake", text: "?" } });
    board.enabled = false;
    v.note = puzIntro(v) + `<div class="rp-ask"><span class="lc-mistake"><b>${esc(san)}</b> isn't it.</span> Try again, or show the solution.</div>`;
    later(() => puzPaint(v), 800);
    const b = panel.querySelector(".bubble"); if (b) b.innerHTML = v.note;
    return;
  }
  v.hist.push({ pos: after, m, san, badge: { s: m.to, kind: alt ? "excellent" : "best", text: "★" } });
  v.pos = after; v.i++;
  if (alt || mate || v.i >= p.solution.length) { puzEnd(v, true, alt); return; }
  v.note = puzIntro(v) + `<div class="rp-ask"><span class="lc-best"><b>${esc(san)}</b>, good.</span> Keep going.</div>`;
  v.busy = true;
  puzPaint(v);
  later(() => {
    const r = v.pos.find(p.solution[v.i]);
    v.hist.push({ pos: v.pos.play(r), m: r, san: v.pos.san(r) });
    v.pos = v.pos.play(r); v.i++;
    v.busy = false;
    if (v.i >= p.solution.length) { puzEnd(v, true); return; }
    puzPaint(v);
  }, 500);
}
function puzRate(v, score) {
  const ps = puzStore();
  if (v.rated || ps.tab !== "rated") return;
  v.rated = true;
  const K = ps.n < 20 ? 48 : ps.n < 60 ? 32 : 20;
  const exp = 1 / (1 + Math.pow(10, (v.p.rating - ps.rating) / 400));
  v.delta = Math.round(K * (score - exp));
  ps.rating = Math.max(100, ps.rating + v.delta);
  ps.n++;
  ps.streak = score ? ps.streak + 1 : 0;
  ps.best = Math.max(ps.best || 0, ps.streak);
  ps.log = (ps.log || []).concat({ id: v.p.id, r: v.p.rating, ok: !!score, t: Date.now() }).slice(-300);
  save();
}
function puzEnd(v, solved, alt) {
  const ps = puzStore(), p = v.p;
  const clean = solved && !v.failed && !v.hinted;
  if (clean) puzRate(v, 1);
  if (ps.tab === "mine" && clean) { ps.done = ps.done.filter(x => x !== p.id).concat(p.id); save(); }
  v.state = "over"; v.busy = false; v.sel = null;
  v.hideAsk = false;
  const head = clean ? `<div class="hd">${lbl("best")}<span class="lc-best">${alt ? "Solved! Stockfish likes your move just as much." : "Solved!"}</span></div>`
    : solved ? `<div class="hd">${lbl("good")}<span class="lc-good">Solved, with help.</span></div>`
    : `<div class="hd">${lbl("mistake")}<span class="lc-mistake">Here's the solution.</span></div>`;
  v.note = head + `<div class="small mono" style="margin:4px 0">${esc(puzLine(v))}</div>` + puzFact(p);
  puzPaint(v);
  puzSay(v, solved && !v.hinted);
}
function puzLine(v) {
  const p = v.p, start = v.hist[1].pos;
  let pos = start, out = [], n = start.full;
  p.solution.forEach((u, i) => {
    const m = pos.find(u);
    out.push((pos.white ? `${n}.` : i === 0 ? `${n}...` : "") + pos.san(m));
    if (!pos.white) n++;
    pos = pos.play(m);
  });
  return out.join(" ");
}
function puzFact(p) {
  const g = p.game;
  if (p.src === "lichess") {
    const loser = p.setup && v_side(p) === "w" ? g.black : g.white;
    return `<div class="pz-fact">${esc(puzWho(g.white))} vs ${esc(puzWho(g.black))}, Lichess ${esc((g.perf || "").toLowerCase())}${g.clock ? ` ${esc(g.clock)}` : ""}.
      ${esc(loser.name || "They")} had just played <b class="mono">${esc(p.setup_san)}</b>, the mistake this puzzle punishes.</div>`;
  }
  if (p.src === "famous") return `<div class="pz-fact">${esc(g.story)}</div>`;
  if (p.src === "chesscom") {
    const slip = g.white.name === g.slipped ? g.white : g.black, sol = slip === g.white ? g.black : g.white;
    return `<div class="pz-fact">${esc(puzWho(puzReal(g.white)))} vs ${esc(puzWho(puzReal(g.black)))}, chess.com ${esc(g.time_class || "")}.
      ${esc(puzName(slip))} had just played <b class="mono">${esc(p.setup_san)}</b>. ${esc(puzName(sol))} ${p.found ? "found the punishment in the game." : `missed it and played <b class="mono">${esc(p.played_san)}</b>.`}</div>`;
  }
  return `<div class="pz-fact">In your game against ${esc(g.opp || "?")} you played <b class="mono">${esc(p.played_san)}</b> here: ${esc(LABEL[p.label][1].toLowerCase())}, −${p.loss}% win chance.
    Stockfish's line: <span class="mono">${esc(p.line || "")}</span></div>`;
}
function v_side(p) { return new Pos(p.fen).white ? "b" : "w"; }
async function puzSay(v, solved) {
  const p = v.p, id = run, key = `pz:${p.id}:${solved}`;
  const b = panel.querySelector(".bubble");
  if (b) b.insertAdjacentHTML("afterbegin", `<div class="pl-say small">…</div>`);
  let d = SAY_CACHE.get(key);
  if (!d) {
    try { d = await api("/api/puzzle/explain", { user: CC().user, id: p.id, solved, model: ($("askModel") && $("askModel").value) || null }); } catch (e) { d = null; }
    if (d && d.text) SAY_CACHE.set(key, d);
  }
  if (id !== run || view !== v || v.p !== p) return;
  if (d && d.text) {
    v.say = d;
    if (d.arrows && d.arrows.length) v.sel = 1;
  } else { const s = panel.querySelector(".bubble .pl-say.small"); if (s) s.remove(); return; }
  puzPaint(v);
}
function puzShow(v) {
  if (v.state !== "solve" || v.busy) return;
  puzRate(v, 0);
  v.hinted = true;
  v.busy = true;
  const step = () => {
    if (v.i >= v.p.solution.length) { puzEnd(v, false); return; }
    const m = v.pos.find(v.p.solution[v.i]);
    const san = v.pos.san(m);
    v.hist.push({ pos: v.pos.play(m), m, san });
    v.pos = v.pos.play(m); v.i++;
    puzPaint(v, { arrows: [[m.from, m.to, "g"]] });
    later(step, 700);
  };
  step();
}
function puzRetry(v) {
  const p = v.p;
  run++;
  Object.assign(v, { hist: v.hist.slice(0, 2), sel: null, i: 0, pos: v.hist[1].pos, state: "solve", busy: false, say: null, hideAsk: true });
  v.note = puzIntro(v) + `<div class="rp-ask"><b>Again:</b> find the best move for ${v.you ? "White" : "Black"}. (Not rated this time.)</div>`;
  v.rated = true;
  puzPaint(v);
}
const RUSH_KINDS = { 3: ["3 minutes", "Solve as many as you can in 3 minutes. Three wrong moves and the run ends."],
                     5: ["5 minutes", "Same, with 5 minutes on the clock."],
                     s: ["Survival", "No clock. Keep going until your third wrong move."] };
const rushStore = () => { const ps = puzStore(); return ps.rush || (ps.rush = { best: {}, runs: 0, seen: [] }); };
function puzTabs() {
  const ps = puzStore();
  return `<div class="tabs">${PUZ_TABS.map(([k, t]) => `<button class="chip ${ps.tab === k ? "on" : ""}" data-g="pz-tab" data-t="${k}">${t}</button>`).join("")}</div>`;
}
function rushSetup(v) {
  run++;
  const rs = rushStore();
  v.state = "rush-setup"; v.rush = null; v.p = null; v.hideAsk = false;
  if (!v.rushPre) { v.rushPre = api("/api/puzzle/rush", { seen: rs.seen.slice(-3000) }); v.rushPre.catch(() => {}); }
  board.enabled = false;
  board.set(new Pos(), { last: null, arrows: [] });
  players(null, null); evalSide(null);
  panel.innerHTML = `<div class="rv-head"><span class="star">✦</span><span>Puzzles</span></div>${puzTabs()}
    <div class="coachbox"><div class="face" aria-hidden="true">!!</div><div class="bubble"><div class="hd">Puzzle Rush</div>
      <div>Real puzzles, starting easy and getting harder with every one you solve. One wrong move costs a strike; three strikes and you're out.</div></div></div>
    ${rs.live ? rushLiveCard(rs.live) : ""}
    <div class="rush-modes">${Object.entries(RUSH_KINDS).map(([k, [t, d]]) => `<button class="pl-mode" data-g="rush-go" data-k="${k}">
      <b>${t}</b><span class="small">${d}${rs.best[k] ? ` Your best: <b>${rs.best[k]}</b>.` : ""}</span></button>`).join("")}</div>`;
}
function rushLiveCard(L) {
  const s = Math.ceil((L.left || 0) / 1000);
  const time = L.kind === "s" ? "no clock" : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")} left`;
  return `<div class="card rush-live"><div><b>Unfinished run</b> · ${RUSH_KINDS[L.kind][0]}</div>
    <div class="small">Score <b>${L.score}</b> · ${L.strikes} strike${L.strikes === 1 ? "" : "s"} · ${time}</div>
    <div class="row"><button class="btn main" data-g="rush-resume">Continue</button><button class="btn" data-g="rush-drop">End it (keep the score)</button></div></div>`;
}
const RUSH_KEEP = p => ({ id: p.id, fen: p.fen, setup: p.setup, solution: p.solution, rating: p.rating, game: p.game && p.game.url ? { url: p.game.url } : null });
function rushSave(v) {
  const R = v.rush, rs = rushStore();
  if (!R || R.over) return;
  rs.live = { kind: R.kind, list: R.list.map(RUSH_KEEP), k: R.k, score: R.score, strikes: R.strikes,
              log: R.log.map(l => ({ r: l.r, ok: l.ok, p: RUSH_KEEP(l.p) })), left: R.end ? Math.max(0, R.end - Date.now()) : null };
  rs.best[R.kind] = Math.max(rs.best[R.kind] || 0, R.score);
  save();
}
function rushRun(v) {
  v.hideAsk = true;
  const R = v.rush;
  let n = 0;
  const tick = setInterval(() => {
    if (view !== v || v.rush !== R || R.over) { if (!R.over && v.rush === R) rushSave(v); clearInterval(tick); return; }
    rushClock(v);
    if (R.end && Date.now() >= R.end) { clearInterval(tick); rushOver(v, "Time's up!"); return; }
    if (++n % 10 === 0) rushSave(v);
  }, 200);
}
function rushResume(v) {
  run++;
  const L = rushStore().live;
  if (!L) { rushSetup(v); return; }
  v.rush = { kind: L.kind, list: L.list, k: L.k - 1, score: L.score, strikes: L.strikes, log: L.log, over: false,
             end: L.kind === "s" ? null : Date.now() + (L.left || 0) };
  rushNext(v);
  rushRun(v);
}
function rushDrop(v) {
  const L = rushStore().live;
  if (!L) return;
  v.rush = { kind: L.kind, list: L.list, k: L.k, score: L.score, strikes: L.strikes, log: L.log, over: false, end: null };
  rushOver(v, "Run ended.");
}
async function rushStart(v, kind) {
  run++;
  v.see = null;
  const id = run, rs = rushStore();
  if (rs.live) { rushDrop(v); run++; }
  v.state = "rush-loading";
  panel.querySelector(".bubble").innerHTML = `<div class="hd">Getting puzzles ready…</div>`;
  let d;
  const pre = v.rushPre;
  v.rushPre = null;
  try { d = pre ? await pre.catch(() => null) : null; d = d || await api("/api/puzzle/rush", { seen: rs.seen.slice(-3000) }); }
  catch (e) { if (id === run) panel.querySelector(".bubble").innerHTML = `<div class="msg bad">${esc(e.message)}</div>`; return; }
  if (id !== run || view !== v) return;
  v.rush = { kind, list: d.puzzles, k: -1, score: 0, strikes: 0, log: [], end: kind === "s" ? null : Date.now() + (+kind) * 60000, over: false };
  rs.prevBest = rs.best[kind] || 0;
  rushNext(v);
  rushRun(v);
}
function rushClock(v) {
  const el = panel.querySelector(".rush-clock");
  if (!el || !v.rush.end) return;
  const left = Math.max(0, v.rush.end - Date.now()), s = Math.ceil(left / 1000);
  el.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  el.classList.toggle("low", s <= 20);
}
function rushNext(v) {
  const R = v.rush;
  R.k++;
  if (R.k >= R.list.length) { rushOver(v, "You solved every puzzle we had ready!"); return; }
  const p = R.list[R.k], rs = rushStore();
  rs.seen = rs.seen.concat(p.id).slice(-3000);
  const start = new Pos(p.fen), setup = start.find(p.setup), after = start.play(setup);
  R.p = p; R.pos = after; R.i = 0; R.you = after.white; R.busy = true;
  rushSave(v);
  board.flip(R.you);
  board.set(start, { last: null, arrows: [] });
  board.enabled = false;
  rushPaint(v);
  later(() => {
    board.set(after, { last: [setup.from, setup.to], arrows: [] });
    R.busy = false;
    board.enabled = true;
    board.onMove = m => rushMove(v, m);
    rushPaint(v);
  }, 350);
}
function rushPaint(v, flash) {
  const R = v.rush;
  const clock = R.end ? `<span class="rush-clock">–:––</span>` : `<span class="rush-clock">∞</span>`;
  const x = [0, 1, 2].map(i => `<i class="${i < R.strikes ? "on" : ""}">${i < R.strikes ? "✕" : ""}</i>`).join("");
  const log = R.log.map(l => `<span class="${l.ok ? "" : "x"}" title="Puzzle rated ${l.r}">${l.ok ? l.r : "✕"}</span>`).join("");
  panel.innerHTML = `<div class="rv-head"><span class="star">✦</span><span>Puzzle Rush · ${RUSH_KINDS[R.kind][0]}</span></div>
    <div class="rush-top">${clock}<span class="rush-score">${R.score}</span><span class="rush-x" aria-label="${R.strikes} strikes">${x}</span></div>
    <div class="coachbox"><div class="face" aria-hidden="true">!!</div><div class="bubble">
      ${flash || `<div class="hd">${R.you ? "White" : "Black"} to move</div><div class="small">Puzzle ${R.k + 1}, rated ${R.p.rating}</div>`}</div></div>
    <div class="rush-log">${log}</div>
    <div class="rv-foot"><button class="btn" data-g="rush-end">End run</button></div>`;
  rushClock(v);
}
function rushMove(v, m) {
  const R = v.rush;
  if (!R || R.over || R.busy) return;
  const want = R.p.solution[R.i], uci = uciOf(m);
  const after = R.pos.play(m);
  const mate = !after.moves().length && after.inCheck(after.white);
  if (uci !== want && !mate) {
    R.strikes++;
    R.log.push({ r: R.p.rating, ok: false, p: R.p });
    rushSave(v);
    R.busy = true;
    board.set(after, { last: [m.from, m.to], arrows: [], badge: { s: m.to, kind: "mistake", text: "?" } });
    board.enabled = false;
    const best = R.pos.find(want);
    rushPaint(v, `<div class="hd lc-mistake">Strike ${R.strikes}!</div><div class="small">The move was <b class="mono">${esc(R.pos.san(best))}</b>.</div>`);
    if (R.strikes >= 3) { later(() => rushOver(v, "Three strikes."), 900); return; }
    later(() => rushNext(v), 900);
    return;
  }
  R.pos = after; R.i++;
  if (mate || R.i >= R.p.solution.length) {
    R.score++;
    R.log.push({ r: R.p.rating, ok: true, p: R.p });
    rushSave(v);
    R.busy = true;
    board.set(after, { last: [m.from, m.to], arrows: [], badge: { s: m.to, kind: "best", text: "★" } });
    board.enabled = false;
    later(() => rushNext(v), 350);
    rushPaint(v, `<div class="hd lc-best">Solved!</div>`);
    return;
  }
  R.busy = true;
  board.set(after, { last: [m.from, m.to], arrows: [] });
  board.enabled = false;
  later(() => {
    const r = R.pos.find(R.p.solution[R.i]);
    R.pos = R.pos.play(r); R.i++;
    board.set(R.pos, { last: [r.from, r.to], arrows: [] });
    R.busy = false;
    board.enabled = true;
  }, 300);
}
function rushOver(v, why) {
  const R = v.rush;
  if (!R || R.over) return;
  v.see = null;
  R.over = true;
  run++;
  board.enabled = false;
  const rs = rushStore();
  const prev = rs.prevBest != null && rs.live ? rs.prevBest : (rs.best[R.kind] || 0);
  rs.best[R.kind] = Math.max(rs.best[R.kind] || 0, R.score);
  delete rs.live; delete rs.prevBest;
  rs.runs++;
  save();
  v.rushPre = api("/api/puzzle/rush", { seen: rs.seen.slice(-3000) });
  v.rushPre.catch(() => {});
  v.hideAsk = false;
  const top = R.log.filter(l => l.ok).reduce((a, l) => Math.max(a, l.r), 0);
  panel.innerHTML = `<div class="rv-head"><span class="star">✦</span><span>Puzzle Rush · ${RUSH_KINDS[R.kind][0]}</span></div>
    <div class="coachbox"><div class="face" aria-hidden="true">!!</div><div class="bubble"><div class="hd">${esc(why)}</div>
      <div>You scored <b style="font-size:22px">${R.score}</b>${R.score > prev ? `. <span class="lc-best">New best!</span>` : prev ? ` (best ${prev}).` : "."}</div>
      ${top ? `<div class="small">Hardest solved: rated ${top}.</div>` : ""}</div></div>
    <div class="small">Tap a puzzle to step through its solution (← → keys).</div>
    <div class="rush-log">${R.log.map((l, i) => `<button class="chip" data-g="rush-see" data-i="${i}" style="${l.ok ? "" : "background:#ca3431;color:#fff"}">${l.ok ? "✓" : "✕"} ${l.r}</button>`).join("")}</div>
    <div class="rv-foot"><button class="btn main big" data-g="rush-go" data-k="${R.kind}">Play again</button><button class="btn" data-g="pz-tab" data-t="rush">Other modes</button></div>`;
}
function rushSee(v, i) {
  const l = v.rush.log[i], p = l.p;
  const start = new Pos(p.fen), setup = start.find(p.setup), pos = start.play(setup);
  const line = [{ pos, m: setup }];
  for (const u of p.solution) {
    const t = line[line.length - 1].pos, m = t.find(u);
    if (!m) break;
    line.push({ pos: t.play(m), m, san: t.san(m) });
  }
  v.see = { i, l, p, line, k: 0, you: pos.white };
  board.flip(pos.white);
  panel.querySelectorAll("[data-g=rush-see]").forEach(c => c.classList.toggle("on", +c.dataset.i === i));
  rushSeePaint(v);
}
function rushSeeStep(v, d) {
  const S = v.see;
  if (!S) return;
  S.k = Math.max(0, Math.min(S.line.length - 1, S.k + d));
  rushSeePaint(v);
}
function rushSeePaint(v) {
  const S = v.see, it = S.line[S.k], nx = S.line[S.k + 1];
  const yours = k => (k % 2 === 0);
  board.set(it.pos, { last: [it.m.from, it.m.to], arrows: nx ? [[nx.m.from, nx.m.to, yours(S.k) ? "g" : "r"]] : [],
    badge: S.k && yours(S.k - 1) ? { s: it.m.to, kind: S.k === S.line.length - 1 ? "best" : "good", text: "✓" } : null });
  const moves = S.line.slice(1).map((x, j) => {
    const num = j % 2 === 0 ? `<span class="small">${j / 2 + 1}.</span> ` : "";
    return `${num}<button class="textbtn mono" data-g="rush-step" data-k="${j + 1}" style="${j + 1 === S.k ? "font-weight:700;text-decoration:underline" : ""}${yours(j) ? "" : ";opacity:.75"}">${esc(x.san)}</button>`;
  }).join(" ");
  const b = panel.querySelector(".bubble");
  if (b) b.innerHTML = `<div class="hd">Puzzle rated ${S.p.rating}: ${S.l.ok ? "solved" : "missed"}</div>
    <div style="margin:4px 0">${moves}</div>
    <div class="row" style="gap:6px;align-items:center"><button class="btn" data-g="rush-step" data-d="-1" ${S.k ? "" : "disabled"}>‹</button>
      <button class="btn" data-g="rush-step" data-d="1" ${nx ? "" : "disabled"}>›</button>
      <span class="small">${nx ? `Move ${S.k + 1} of ${S.line.length - 1}${yours(S.k) ? ": your move" : ": their reply"}` : "End of the solution"} · ← → to step</span></div>
    ${S.p.game && S.p.game.url ? `<div class="small"><a href="${esc(S.p.game.url)}" target="_blank" rel="noopener">The game on Lichess ↗</a></div>` : ""}`;
}
function puzClick(b) {
  const g = b.dataset.g, v = view;
  if (!g || !(g.startsWith("pz-") || g.startsWith("rush-"))) return false;
  const ps = puzStore();
  if (g === "rush-go") rushStart(v, b.dataset.k);
  else if (g === "rush-resume") rushResume(v);
  else if (g === "rush-drop") rushDrop(v);
  else if (g === "rush-end") rushOver(v, "Run ended.");
  else if (g === "rush-see") rushSee(v, +b.dataset.i);
  else if (g === "rush-step") { if (v.see) { if (b.dataset.k) { v.see.k = +b.dataset.k; rushSeePaint(v); } else rushSeeStep(v, +b.dataset.d); } }
  else if (g === "pz-tab") { ps.tab = b.dataset.t; save(); puzNext(v); }
  else if (g === "pz-next") puzNext(v);
  else if (g === "pz-hint") {
    if (v.state === "solve" && !v.busy) { puzRate(v, 0); v.hinted = true; board.hint(sqOf(v.p.solution[v.i].slice(0, 2))); }
  }
  else if (g === "pz-show") puzShow(v);
  else if (g === "pz-retry") puzRetry(v);
  else if (g === "pz-prev") puzNav(v, -1);
  else if (g === "pz-fwd") puzNav(v, 1);
  else if (g === "pz-review") { CC().lastReview = v.p.game.id; save(); setMode("review"); }
  else return false;
  return true;
}
MODES.puzzles = startPuzzles;
window.addEventListener("pagehide", () => { if (view && view.kind === "puzzle" && view.rush && !view.rush.over) rushSave(view); });
