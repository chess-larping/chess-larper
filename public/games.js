"use strict";
const CC = () => store.cc || (store.cc = { user: DATA.defaultUser != null ? DATA.defaultUser : "PlatonRP", target: 1400, tc: "rapid", filter: "all" });
const LABEL = {
  brilliant: ["!!", "Brilliant"], great: ["!", "Great"], best: ["★", "Best"], excellent: ["✓", "Excellent"], good: ["✓", "Good"],
  book: ["≡", "Book"], inaccuracy: ["?!", "Inaccuracy"], mistake: ["?", "Mistake"], miss: ["✗", "Miss"], blunder: ["??", "Blunder"],
};
const ORDER = Object.keys(LABEL);
const BADMOVE = new Set(["inaccuracy", "mistake", "miss", "blunder"]);
const lbl = k => `<span class="lbl ${k}" title="${LABEL[k][1]}">${moveIcon(k) || LABEL[k][0]}</span>`;
const G = { games: null, ratings: {}, user: null, status: null, timer: null, reviews: {}, drills: null, done: new Set() };
const wpOf = cp => { cp = Math.max(-2000, Math.min(2000, cp)); return 50 + 50 * (2 / (1 + Math.exp(-0.00368208 * cp)) - 1); };
const dateOf = t => new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" });
const pc1 = x => x == null ? "–" : (+x).toFixed(1);
const moveNo = ply => Math.floor(ply / 2) + 1 + (ply % 2 ? "…" : ".");
function wide(on) { document.body.classList.toggle("wide", on); }
function pollStatus() {
  if (G.timer) return;
  const tick = async () => {
    let s;
    try { s = await (await fetch("/api/analyse/status")).json(); } catch (e) { G.timer = null; return; }
    const before = G.status && G.status.current && G.status.current.id;
    G.status = s;
    const busy = s.current || s.queued.length;
    paintProgress();
    if (before && (!s.current || s.current.id !== before)) G.done.add(before), refreshAfterAnalysis();
    G.timer = busy ? setTimeout(tick, 1200) : null;
    if (!busy) refreshAfterAnalysis();
  };
  G.timer = setTimeout(tick, 300);
}
let refreshing = null;
function refreshAfterAnalysis() {
  clearTimeout(refreshing);
  refreshing = setTimeout(async () => {
    G.drills = null;
    if (view.kind === "games") await loadGames(true);
    if (view.kind === "report") loadReport();
  }, 250);
}
const EST_LS = "dx.revSecs";
const estRate = () => { const v = +(localStorage.getItem(EST_LS) || 0); return v > 0.05 && v < 20 ? v : 0.75; };
const movesOf = id => { const g = (G.games || []).find(x => x.id === id) || (G.look || []).find(x => x.id === id); return Math.max(10, (g && g.moves) || 40); };
function estLearn(secs, moves) {
  const r = secs / Math.max(10, moves), old = estRate();
  try { localStorage.setItem(EST_LS, String(Math.round(1000 * (old * 0.6 + r * 0.4)) / 1000)); } catch (e) {}
}
function batchHtml() {
  const B = G.batch, now = Date.now();
  const k = B.deep ? 5 : 1, per = B.moves * estRate() * k, spent = (now - B.t0) / 1000;
  const frac = Math.min(Math.max(B.base, 0.97), B.base + spent / Math.max(1, per));
  const w = Math.round(100 * (B.done + frac) / B.n);
  const leftS = Math.max(1, Math.round((1 - frac) * per + (B.n - B.done - 1) * 40 * estRate() * k));
  return `<div class="card"><div class="row"><b>Stockfish is reviewing ${B.n > 1 ? `game ${Math.min(B.n, B.done + 1)} of ${B.n}` : "your game"}</b>
      <span class="small">${w}% · about ${leftS >= 90 ? `${Math.round(leftS / 60)} min` : `${leftS} s`} left${B.deep ? " (deep)" : ""}</span></div>
    <div class="progress" role="progressbar" aria-valuenow="${w}" aria-valuemin="0" aria-valuemax="100"><i style="width:${w}%;transition:width .5s linear"></i></div></div>`;
}
function progressHtml() {
  if (G.batch) return batchHtml();
  const s = G.status;
  if (!s || (!s.current && !s.queued.length)) return "";
  const c = s.current;
  const n = (c ? 1 : 0) + s.queued.length;
  const w = c ? Math.round(100 * c.done / Math.max(1, c.total)) : 0;
  return `<div class="card"><div class="row"><b>Stockfish is reviewing your games</b><span class="small">${n} left${c && c.total > 1 ? ` · this one ${c.done}/${c.total} positions${c.depth === "deep" ? " (deep)" : ""}` : ""}</span></div>
    <div class="progress" role="progressbar" aria-valuenow="${w}" aria-valuemin="0" aria-valuemax="100"><i style="width:${w}%"></i></div></div>`;
}
function paintProgress() {
  const el = $("anaProg");
  if (!el) return;
  const bar = el.querySelector(".progress i"), html = progressHtml();
  if (bar && G.batch && el.querySelector(".card")) {
    const tmp = document.createElement("div"); tmp.innerHTML = html;
    bar.style.width = tmp.querySelector(".progress i").style.width;
    el.querySelector(".row").innerHTML = tmp.querySelector(".row").innerHTML;
  } else el.innerHTML = html;
}
async function analyse(ids, deep, opt = {}) {
  if (!ids.length) return;
  try {
    const n = ids.length;
    G.batch = { n, done: 0, id: ids[0], base: 0, t0: Date.now(), moves: movesOf(ids[0]), deep: !!deep };
    clearInterval(G.batchTick);
    G.batchTick = setInterval(paintProgress, 500);
    G.status = { current: { id: ids[0], done: 0, total: 1 }, queued: ids.slice(1), errors: {} };
    if (view.kind === "games") paintGames();
    paintProgress();
    let s = await api("/api/analyse", { user: CC().user, ids, deep: !!deep, budget: opt.budget });
    let fails = 0;
    if (!s.inline) { clearInterval(G.batchTick); G.batch = null; }
    while (s.inline) {
      const left = (s.current ? [s.current.id] : []).concat(s.queued), B = G.batch;
      G.status = { current: s.current || (left.length ? { id: left[0], done: 0, total: 1 } : null),
                   queued: s.current ? s.queued : s.queued.slice(1), errors: s.errors };
      const was = (B.done < n - left.length ? (1 - B.base) * B.moves : 0)
        + ids.slice(B.done + 1, n - left.length).reduce((t, id) => t + movesOf(id), 0);
      const kf = s.current && s.current.total ? s.current.done / s.current.total : 0;
      const worth = (s.current && s.current.id === B.id ? (kf - B.base) * B.moves : was + kf * movesOf(left[0] || B.id));
      if (worth > 3) estLearn((Date.now() - B.t0) / 1000 * (deep ? 0.2 : 1), worth);
      if (s.added) refreshAfterAnalysis();
      Object.assign(B, { done: n - left.length, id: left[0], base: kf, t0: Date.now(), moves: movesOf(left[0]) });
      paintProgress();
      if (!left.length) break;
      try { s = await api("/api/analyse", { user: CC().user, ids: left, deep: !!deep, budget: opt.budget }); fails = 0; }
      catch (e) { if (++fails >= 3) throw e; await new Promise(r => setTimeout(r, 1500)); }
    }
    if (s.inline) { clearInterval(G.batchTick); G.batch = null; G.status = { current: null, queued: [], errors: s.errors }; paintProgress(); return "done"; }
    G.status = s;
    paintProgress();
    pollStatus();
    return "queued";
  } catch (e) { clearInterval(G.batchTick); G.batch = null; G.status = null; paintProgress(); alert(e.message); }
}
function startGames() {
  beWarm();
  wide(true);
  board.enabled = false;
  view = { kind: "games", onClick: gamesClick };
  const cc = CC();
  panel.innerHTML = `<div class="head"><div class="eyebrow">Your chess.com games</div><h1>My Games</h1>
      <p>Pick a game for a full Stockfish review: every move labelled, your accuracy, a rating estimate for the game, and why each mistake was one.</p></div>
    <div class="row" style="align-items:flex-end">
      <label class="field">chess.com username<input id="ccUser" value="${esc(cc.user)}" autocomplete="off" spellcheck="false"></label>
      <button class="btn main" data-g="load">Load games</button>
      <button class="btn" data-g="refresh" title="Look for games you finished since the list was loaded">⟳ Refresh</button>
      <span id="refMsg" class="small" role="status"></span>
      <span class="grow"></span>
      <button class="btn" data-g="analyse-new">Review my last 20</button>
      <label class="small"><input type="checkbox" id="ccDeep" ${cc.deep ? "checked" : ""}> Deep (slower, ~5× more nodes)</label>
    </div>
    <details class="card pgn-imp" id="lookImp"><summary><b>Look up a player</b> <span class="small">review anyone's chess.com game; it doesn't count toward your report, ratings or puzzles</span></summary>
      <div class="row" style="align-items:flex-end"><label class="field">Their chess.com username<input id="lookUser" value="${esc(cc.lookUser || "")}" autocomplete="off" spellcheck="false"></label>
        <button class="btn main" data-g="look">Show their games</button></div>
      <div id="lookList"></div><div id="lookMsg" class="small" role="status"></div></details>
    <details class="card pgn-imp" id="pgnImp"><summary><b>Import a PGN</b> <span class="small">review any game: over-the-board, Lichess, a game you found. Doesn't count toward your report</span></summary>
      <textarea id="pgnText" rows="5" spellcheck="false" placeholder="Paste the PGN here (headers optional)"></textarea>
      <div class="row" style="align-items:center"><span class="small">I played</span>
        <select id="pgnSide" aria-label="Which side you played"><option value="">Auto (by my username)</option><option value="w">White</option><option value="b">Black</option></select>
        <button class="btn main" data-g="pgn-review">Review it</button></div>
      <div id="pgnMsg" class="small" role="status"></div></details>
    <div id="anaProg">${progressHtml()}</div>
    <div id="gtable"></div>`;
  $("ccUser").addEventListener("keydown", e => { if (e.key === "Enter") gamesClick({ dataset: { g: "load" } }); });
  $("ccDeep").addEventListener("change", e => { cc.deep = e.target.checked; save(); });
  $("lookUser").addEventListener("keydown", e => { if (e.key === "Enter") gamesClick({ dataset: { g: "look" } }); });
  if (G.games && G.user === cc.user.toLowerCase()) paintGames(); else loadGames();
  pollStatus();
}
async function loadGames(quiet) {
  const cc = CC();
  if (!cc.user) {
    if ($("gtable")) $("gtable").innerHTML = `<div class="msg">Enter your chess.com username above and press <b>Load games</b>.</div>`;
    return;
  }
  if (!quiet && $("gtable")) $("gtable").innerHTML = `<div class="msg">Fetching games from chess.com…</div>`;
  try {
    const d = await api("/api/games", { user: cc.user, limit: 60 });
    G.games = d.games; G.ratings = d.ratings; G.user = d.user;
  } catch (e) {
    if ($("gtable")) $("gtable").innerHTML = `<div class="msg bad">${esc(e.message)}</div>`;
    return;
  }
  if (view.kind === "games") paintGames();
}
async function refreshGames(btn) {
  const cc = CC(), msg = $("refMsg");
  if (!cc.user) return;
  btn.disabled = true;
  if (msg) msg.textContent = "Looking for new games…";
  try {
    const known = new Set((G.user === cc.user.toLowerCase() ? G.games || [] : []).map(g => g.id));
    const d = await api("/api/games", { user: cc.user, limit: 60, fresh: true });
    const added = known.size ? d.games.filter(g => !known.has(g.id)) : [];
    G.games = d.games; G.ratings = d.ratings; G.user = d.user;
    G.fresh = new Set(added.map(g => g.id));
    if (view.kind === "games") {
      paintGames();
      const m = $("refMsg");
      if (m) m.textContent = added.length ? `${added.length} new game${added.length > 1 ? "s" : ""} added.` : "No new games yet.";
    }
  } catch (e) { if ($("refMsg")) $("refMsg").textContent = e.message; }
  btn.disabled = false;
}
function shownGames() {
  const f = CC().filter || "all";
  return (G.games || []).filter(g => f === "all" || g.time_class === f);
}
function paintGames() {
  const el = $("gtable");
  if (!el) return;
  const cc = CC(), r = G.ratings || {};
  const classes = ["all", ...new Set((G.games || []).map(g => g.time_class))];
  const busy = new Set(G.status ? [...(G.status.current ? [G.status.current.id] : []), ...G.status.queued] : []);
  const rows = shownGames().map(g => {
    const rv = g.review, you = g.you_white;
    const counts = rv ? ["blunder", "mistake", "miss", "inaccuracy"].filter(k => rv.counts[k]).map(k => `<span style="white-space:nowrap">${rv.counts[k]} ${lbl(k)}</span>`).join(" ") : "";
    const act = rv ? `<button class="btn" data-g="open" data-id="${g.id}">Review</button>`
      : busy.has(g.id) ? `<span class="small">${G.status.current && G.status.current.id === g.id ? "analysing…" : "queued"}</span>`
      : `<button class="btn" data-g="analyse" data-id="${g.id}">Analyse</button>`;
    return `<tr class="${rv ? "click" : ""}" ${rv ? `data-row="${g.id}"` : ""}>
      <td>${G.fresh && G.fresh.has(g.id) ? `<b class="lc-best">New</b> ` : ""}${dateOf(g.end)}<div class="small">${esc(g.time_class)} ${esc(g.time_control)}</div></td>
      <td><span class="cdot ${you ? "w" : "b"}" title="You played ${you ? "White" : "Black"}"></span></td>
      <td>${esc(g.opp)} <span class="small">(${g.opp_elo})</span><div class="small">you ${g.you_elo}</div></td>
      <td><span class="res ${g.outcome}" title="${esc(g.how)}">${g.outcome === "win" ? "W" : g.outcome === "loss" ? "L" : "½"}</span></td>
      <td>${esc(g.opening || "–")}<div class="small">${g.book_plies ? `book until move ${Math.ceil(g.book_plies / 2)} · ` : ""}${g.moves} moves</div></td>
      <td class="num">${rv ? `<b>${pc1(rv.accuracy)}</b> <span class="small">/ ${pc1(rv.opp_accuracy)}</span>` : "–"}</td>
      <td class="num">${rv ? rv.rating : "–"}</td>
      <td>${counts}</td>
      <td class="num">${act}</td></tr>`;
  }).join("");
  const rating = Object.entries(r).map(([k, v]) => `<span>${esc(k)} <b>${v.now}</b>${v.best ? ` (best ${v.best})` : ""}</span>`).join("");
  el.innerHTML = `<div class="stats" style="margin-bottom:8px">${rating}</div>
    <div class="tabs" style="margin-bottom:8px">${classes.map(c => `<button class="chip ${c === (cc.filter || "all") ? "on" : ""}" data-g="filter" data-tc="${c}">${c === "all" ? "All games" : esc(c)}</button>`).join("")}</div>
    <div class="card" style="padding:4px 8px;overflow-x:auto"><table class="tbl">
      <thead><tr><th>Date</th><th></th><th>Opponent</th><th></th><th>Opening</th><th class="num" title="Your accuracy / theirs">Accuracy</th><th class="num" title="A rough estimate from how well you played the moves that mattered in this game (never from anyone's rating)">Est. rating</th><th>Errors</th><th></th></tr></thead>
      <tbody>${rows || `<tr><td colspan="9">No games.</td></tr>`}</tbody></table></div>
    <p class="foot">Accuracy uses the win-chance curve published by Lichess. "Est. rating" is a rough estimate from the win chance you lost per move while the game was still open (only your moves count, not the opponent's rating), not an official rating.</p>`;
}
function gamesClick(b) {
  const g = b.dataset && b.dataset.g;
  if (!g) return false;
  const cc = CC();
  if (g === "look") {
    const u = ($("lookUser").value || "").trim();
    if (!u) return true;
    cc.lookUser = u; save();
    lookPaint(u);
    return true;
  }
  if (g === "look-review") {
    liveLook(b.dataset.u, b.dataset.id);
    return true;
  }
  if (g === "pgn-review") {
    const text = $("pgnText").value;
    if (!text.trim()) { $("pgnMsg").textContent = "Paste a PGN first."; return true; }
    livePgn(text, $("pgnSide").value);
    return true;
  }
  if (g === "refresh") { refreshGames(b); return true; }
  if (g === "load") {
    const u = ($("ccUser").value || "").trim();
    if (!u) return true;
    cc.user = u; save();
    G.games = null; G.drills = null;
    loadGames();
  } else if (g === "filter") { cc.filter = b.dataset.tc; save(); paintGames(); }
  else if (g === "analyse") liveReview(b.dataset.id);
  else if (g === "analyse-new") liveBatch(shownGames().filter(x => !x.review).slice(0, 20).map(x => x.id), "games");
  else if (g === "open") openReview(b.dataset.id);
  else if (g === "look-open") openReview(b.dataset.id, b.dataset.u);
  else return false;
  return true;
}
document.addEventListener("click", e => {
  const tr = e.target.closest("tr[data-row]");
  if (tr && !e.target.closest("button") && view && view.kind === "games") openReview(tr.dataset.row);
});
function openReview(id, who) { CC().lastReview = id; CC().lastReviewUser = who || null; save(); setMode("review"); }
async function lookPaint(u) {
  const el = $("lookList");
  el.innerHTML = `<div class="small">Fetching ${esc(u)}'s games from chess.com…</div>`;
  let d;
  try { d = await api("/api/games", { user: u, limit: 25 }); }
  catch (e) { el.innerHTML = `<div class="msg bad">${esc(e.message)}</div>`; return; }
  if (!d.games.length) { el.innerHTML = `<div class="msg">No recent games for ${esc(u)}.</div>`; return; }
  el.innerHTML = `<table class="tbl"><thead><tr><th>Date</th><th>White</th><th>Black</th><th>Opening</th><th></th></tr></thead><tbody>${d.games.map(g => {
    const dt = new Date(g.end * 1000).toLocaleDateString();
    return `<tr><td>${dt}<div class="small">${esc(g.time_class || "")}</div></td><td>${esc(g.white)} <span class="small">${g.white_elo || ""}</span></td>
      <td>${esc(g.black)} <span class="small">${g.black_elo || ""}</span></td><td class="small">${esc(g.opening || "")}</td>
      <td>${g.review ? `<button class="btn" data-g="look-open" data-id="${esc(g.id)}" data-u="${esc(d.user)}">Open review</button>`
        : `<button class="btn main" data-g="look-review" data-id="${esc(g.id)}" data-u="${esc(d.user)}">Review</button>`}</td></tr>`;
  }).join("")}</tbody></table>`;
}
async function lookReview(user, id, say, prog = () => {}) {
  const deep = !!CC().deep;
  say("Stockfish is reviewing it… (a game takes about a minute)");
  const ask = async () => {
    for (let f = 0; ; f++) {
      try { return await api("/api/analyse", { user, ids: [id], deep, budget: ev ? 40 : 12, evals: ev ? { [id]: ev } : undefined }); }
      catch (e) { if (f >= 3) throw e; say("Still reviewing… (the server needed another go)"); await new Promise(r => setTimeout(r, 1500)); }
    }
  };
  let ev = null;
  try {
    const g = await api("/api/game/pgn", { user, id });
    ev = await beEvals(g.pgn, deep, { id, done: 0, total: 1, cps: [] }, c => { say(`Stockfish is reviewing it… ${Math.round(100 * c.done / c.total)}%`); prog(c); });
  } catch (e) {}
  let s = await ask();
  ev = null;
  for (let k = 0; k < 60; k++) {
    if (s.inline) {
      if (!s.current && !(s.queued || []).length) break;
      if (s.current) { say(`Stockfish is reviewing it… ${Math.round(100 * s.current.done / Math.max(1, s.current.total))}%`); prog(s.current); }
      s = await ask();
      continue;
    }
    if (s.errors && s.errors[id]) throw new Error(s.errors[id]);
    const cur = s.current && s.current.id === id ? s.current : null;
    if (!cur && !(s.queued || []).includes(id)) break;
    say(cur ? `Stockfish is reviewing it… ${Math.round(100 * cur.done / Math.max(1, cur.total))}%` : "Waiting for the games ahead of it…");
    if (cur) prog(cur);
    await new Promise(r => setTimeout(r, 800));
    k = Math.min(k, 5);
    try { s = await (await fetch("/api/analyse/status")).json(); } catch (e) {}
  }
  if (s.errors && s.errors[id]) throw new Error(s.errors[id]);
  delete G.reviews[id];
}
async function reviewPgn(pgn, side, say, prog = () => {}, onId = () => {}) {
  const body = { user: CC().user, pgn, side: side || "", deep: !!CC().deep, budget: 12 };
  say("Reading the game…");
  const ev = await beEvals(pgn, body.deep, { id: null, done: 0, total: 1, cps: [] },
    c => { say(`Stockfish is reviewing it… ${Math.round(100 * c.done / c.total)}%`); prog(c); });
  if (ev) body.budget = 40;
  let s = await api("/api/import_pgn", ev ? { ...body, evals: ev } : body), fails = 0;
  const id = s.id;
  onId(id);
  for (let k = 0; k < 80; k++) {
    if (s.inline) {
      if (!s.current && !s.queued.length) break;
      if (s.current) { say(`Stockfish is reviewing it… ${Math.round(100 * s.current.done / Math.max(1, s.current.total))}%`); prog(s.current); }
      try { s = await api("/api/import_pgn", body); fails = 0; } catch (e) { if (++fails >= 3) throw e; }
      continue;
    }
    if (s.errors && s.errors[id]) throw new Error(s.errors[id]);
    const cur = s.current && s.current.id === id ? s.current : null;
    if (!cur && !s.queued.includes(id)) break;
    say(cur ? `Stockfish is reviewing it… ${Math.round(100 * cur.done / Math.max(1, cur.total))}%` : "Waiting for the games ahead of it…");
    if (cur) prog(cur);
    await new Promise(r => setTimeout(r, 800));
    k = Math.min(k, 5);
    try { s = await (await fetch("/api/analyse/status")).json(); } catch (e) {}
  }
  if (s.errors && s.errors[id]) throw new Error(s.errors[id]);
  delete G.reviews[id];
  return id;
}
const BE_LIM = (() => {
  const nav = self.navigator || {}, hc = nav.hardwareConcurrency || 2, mem = nav.deviceMemory || 4;
  const mobile = !!(nav.userAgentData && nav.userAgentData.mobile) || /Android|iPhone|iPad|iPod|Mobile/i.test(nav.userAgent || "")
    || (nav.maxTouchPoints > 1 && /Mac/.test(nav.platform || ""));
  const threads = mobile ? Math.min(4, Math.max(1, Math.floor(hc / 2))) : Math.min(8, Math.max(1, hc - 1));
  return { mobile, threads, hash: mobile || mem <= 2 ? 16 : mem <= 4 ? 32 : 64, ms: mobile ? 1000 : 1500,
           items: 400, rounds: 30, idle: 180000 };
})();
const BE = { ready: null, w: null, threads: 1, broken: false, fails: 0, queue: Promise.resolve(), MATE: 10000, mpv: 0, idleT: 0 };
function beBoot(mt) {
  return new Promise((res, rej) => {
    let w;
    try { w = new Worker(`/engine/stockfish-19-lite${mt ? "" : "-single"}.js`); } catch (e) { return rej(e); }
    const threads = mt ? BE_LIM.threads : 1;
    const fail = e => { clearTimeout(to); try { w.terminate(); } catch (x) {} rej(e instanceof Error ? e : new Error("the engine didn't start")); };
    const to = setTimeout(() => fail(new Error("the engine took too long to start")), 20000);
    w.onerror = fail;
    w.onmessage = e => {
      const s = String(e.data);
      if (s === "uciok") {
        if (threads > 1) w.postMessage(`setoption name Threads value ${threads}`);
        w.postMessage(`setoption name Hash value ${BE_LIM.hash}`);
        w.postMessage("isready");
      } else if (s === "readyok") { clearTimeout(to); w.onmessage = null; w.onerror = null; BE.threads = threads; BE.mpv = 1; res(w); }
    };
    w.postMessage("uci");
  });
}
function beCan() { return !BE.broken && typeof Worker !== "undefined" && typeof WebAssembly !== "undefined"; }
function beStart() {
  if (!beCan()) return Promise.reject(new Error("no engine on this device"));
  if (!BE.ready) {
    const mt = self.crossOriginIsolated && typeof SharedArrayBuffer !== "undefined" && BE_LIM.threads > 1;
    BE.ready = beBoot(mt).catch(e => mt ? beBoot(false) : Promise.reject(e));
    BE.ready.then(w => { BE.w = w; }, () => { BE.broken = true; BE.ready = null; });
  }
  return BE.ready;
}
function beStop() {
  if (BE.w) { try { BE.w.terminate(); } catch (e) {} }
  BE.w = null; BE.ready = null;
}
function beWarm() {
  if (BE.ready || !beCan() || BE.warming) return;
  BE.warming = true;
  const go = () => { BE.warming = false; beStart().then(() => beIdle(), () => {}); };
  if (self.requestIdleCallback) requestIdleCallback(go, { timeout: 1500 }); else setTimeout(go, 600);
}
function beIdle() { clearTimeout(BE.idleT); BE.idleT = setTimeout(beStop, BE_LIM.idle); }
function beJob(fn) {
  const run = async () => {
    clearTimeout(BE.idleT);
    for (let k = 0; k < 2; k++) {
      let w;
      try { w = await beStart(); } catch (e) { return null; }
      try { const r = await fn(w); BE.fails = 0; return r; }
      catch (e) {
        beStop();
        if (++BE.fails >= 2) { BE.broken = true; return null; }
      }
    }
    return null;
  };
  const p = BE.queue.then(run, run).finally(beIdle);
  BE.queue = p.catch(() => {});
  return p;
}
function beSearch(w, cmds, onLine, ms) {
  return new Promise((res, rej) => {
    const done = (f, x) => { clearTimeout(to); w.onmessage = null; w.onerror = null; f(x); };
    const to = setTimeout(() => done(rej, new Error("the engine stopped answering")), ms + 8000);
    w.onerror = () => done(rej, new Error("the engine crashed"));
    w.onmessage = e => { const s = String(e.data); onLine(s); if (s.startsWith("bestmove")) done(res); };
    for (const c of cmds) w.postMessage(c);
  });
}
async function beLines(w, fen, nodes, multipv = 2) {
  const best = {}, cap = BE.threads >= 3 ? 1500000 : 250000;
  const cmds = [];
  if (BE.mpv !== multipv) { cmds.push(`setoption name MultiPV value ${multipv}`); BE.mpv = multipv; }
  cmds.push(`position fen ${fen}`, `go nodes ${Math.max(1000, Math.min(cap, nodes))} movetime ${BE_LIM.ms}`);
  await beSearch(w, cmds, s => {
    if (s.startsWith("info ") && s.includes(" pv ")) {
      const k = +((s.match(/ multipv (\d+)/) || [])[1] || 1), sc = s.match(/ score (cp|mate) (-?\d+)/);
      if (sc) {
        const n = +sc[2], cp = sc[1] === "cp" ? n : n > 0 ? BE.MATE - n : -BE.MATE - n;
        const pv = s.split(" pv ")[1].trim().split(/\s+/).slice(0, 16);
        best[k] = [pv[0], cp, pv];
      }
    }
  }, BE_LIM.ms);
  return Object.keys(best).sort((a, b) => a - b).map(k => best[k]).slice(0, multipv);
}
async function bePlay(w, fen, elo) {
  let mv = null;
  await beSearch(w, ["setoption name MultiPV value 1", "setoption name UCI_LimitStrength value true",
    `setoption name UCI_Elo value ${Math.max(1320, Math.min(3190, elo))}`, `position fen ${fen}`, "go movetime 250"],
    s => { if (s.startsWith("bestmove")) mv = s.split(/\s+/)[1]; }, 250);
  w.postMessage("setoption name UCI_LimitStrength value false");
  BE.mpv = 1;
  if (!mv || mv === "(none)") throw new Error("no move");
  return [[mv, 0, [mv]]];
}
function beNeed(items) {
  if (!items.length || items.length > BE_LIM.items) return Promise.resolve(null);
  return beJob(async w => {
    const out = {};
    for (const it of items) out[it.key] = it.elo ? await bePlay(w, it.fen, it.elo) : await beLines(w, it.fen, it.nodes, it.multipv || 1);
    return out;
  });
}
function pgnPositions(pgn) {
  const fen = /\[SetUp "1"\]/.test(pgn || "") ? pgnTag(pgn, "FEN") : "";
  const out = [new Pos(fen || undefined)];
  for (const tok of pgnSans(pgn)) {
    const p = out[out.length - 1], m = p.fromSan(tok.replace(/^0-0-0$/, "O-O-O").replace(/^0-0$/, "O-O"));
    if (!m) break;
    out.push(p.play(m));
  }
  return out;
}
function beEvals(pgn, deep, cur, prog = () => {}) {
  const ps = pgnPositions(pgn), evals = [];
  Object.assign(cur, { done: 0, total: ps.length, cps: [], local: true });
  return beJob(async w => {
    const strong = BE.threads >= 3;
    const nodes = deep ? (strong ? 1500000 : 500000) : (strong ? 300000 : 120000);
    for (let i = evals.length; i < ps.length; i++) {
      const p = ps[i];
      let ev = null, cp;
      if (!p.moves().length) cp = p.inCheck() ? (p.white ? -BE.MATE : BE.MATE) : 0;
      else { ev = await beLines(w, p.fen(), nodes, 2); if (!ev.length) break; cp = p.white ? ev[0][1] : -ev[0][1]; }
      evals.push(ev);
      cur.cps.push(cp);
      cur.done = evals.length;
      prog(cur);
    }
    return evals;
  }).then(r => r || (evals.length ? evals : null));
}
async function submitEvals(user, id, deep, evals) {
  for (let f = 0; ; f++) {
    try {
      let s = await api("/api/analyse", { user, ids: [id], deep: !!deep, budget: 40, evals: { [id]: evals } });
      for (let k = 0; s.inline && (s.current || (s.queued || []).length) && k < 20; k++)
        s = await api("/api/analyse", { user, ids: [id], deep: !!deep, budget: 40 });
      if (s.errors && s.errors[id]) throw new Error(s.errors[id]);
      if (!s.inline) { G.status = s; pollStatus(); await waitQueue([id]); }
      delete G.reviews[id];
      return;
    } catch (e) { if (f >= 2) throw e; await new Promise(r => setTimeout(r, 1500)); }
  }
}
function liveStart(o) {
  const L = G.live = Object.assign({ done: false, error: null, cur: null, over: false }, o);
  if (L.id) delete G.reviews[L.id];
  Promise.resolve().then(() => L.run(L)).then(() => { L.done = true; }, e => { L.error = e.message || String(e); });
  CC().lastReview = L.id && !L.ids ? L.id : "__live"; CC().lastReviewUser = L.who || null; save();
  setMode("review");
}
async function waitQueue(ids) {
  for (;;) {
    await new Promise(r => setTimeout(r, 1000));
    const s = G.status;
    if (!s) return;
    const bad = ids.find(i => s.errors && s.errors[i]);
    if (bad) throw new Error(s.errors[bad]);
    if (!(s.current && ids.includes(s.current.id)) && !ids.some(i => (s.queued || []).includes(i))) return;
  }
}
const runIds = (ids, deep) => async L => {
  const user = CC().user;
  for (let i = 0; i < ids.length; i++) {
    const id = ids[i], cur = { id, done: 0, total: 1, cps: [] };
    G.status = { current: cur, queued: ids.slice(i + 1), errors: {} };
    if (view.kind === "games") paintGames();
    let g = null, ev = null;
    try { g = await api("/api/game/pgn", { user, id }); } catch (e) {}
    if (g) ev = await beEvals(g.pgn, deep, cur);
    if (!ev) {
      const rest = ids.slice(i);
      if (await analyse(rest, deep, { budget: 12 }) === "queued") await waitQueue(rest);
      return;
    }
    await submitEvals(user, id, deep, ev);
    refreshAfterAnalysis();
  }
  G.status = { current: null, queued: [], errors: {} };
  if (view.kind === "games") paintGames();
};
function liveReview(id) { liveStart({ id, run: runIds([id], CC().deep) }); }
function liveBatch(ids, back) {
  if (!ids.length) return;
  if (ids.length === 1) return liveReview(ids[0]);
  liveStart({ id: ids[0], ids, back, run: runIds(ids, CC().deep) });
}
function liveLook(user, id) { liveStart({ id, who: user, run: L => lookReview(user, id, () => {}, c => { L.cur = c; }) }); }
function livePgn(pgn, side) {
  liveStart({ id: null, pgn, side, run: L => reviewPgn(pgn, side, () => {}, c => { L.cur = c; }, id => { L.id = id; }) });
}
function pgnSans(pgn) {
  return String(pgn || "").replace(/^\[.*\]\s*$/gm, "").replace(/\{[^}]*\}/g, " ").replace(/\$\d+/g, " ")
    .replace(/\d+\.(\.\.)?/g, " ").replace(/(1-0|0-1|1\/2-1\/2|\*)\s*$/, " ").split(/\s+/).filter(Boolean);
}
function pgnTag(pgn, k) { const m = String(pgn || "").match(new RegExp("\\[" + k + ' "([^"]*)"\\]')); return m ? m[1] : ""; }
async function liveGame(v, id) {
  const L = G.live, cc = CC();
  let g = null;
  if (L.pgn && !L.ids) g = { pgn: L.pgn, white: pgnTag(L.pgn, "White"), black: pgnTag(L.pgn, "Black"), white_elo: pgnTag(L.pgn, "WhiteElo"),
    black_elo: pgnTag(L.pgn, "BlackElo"),
    you_white: L.side ? L.side !== "b" : pgnTag(L.pgn, "Black").toLowerCase() !== String(cc.user || "").toLowerCase() };
  else { try { g = await api("/api/game/pgn", { user: L.who || cc.user, id }); } catch (e) { g = null; } }
  if (view !== v) return;
  v.gid = id; v.g = g; v.cps = []; v.k = 0; v.hold = 0;
  v.line = [{ pos: new Pos() }];
  for (const tok of pgnSans(g && g.pgn)) {
    const p = v.line[v.line.length - 1].pos, m = p.fromSan(tok.replace(/^0-0-0$/, "O-O-O").replace(/^0-0$/, "O-O"));
    if (!m) break;
    v.line.push({ pos: p.play(m), m, san: p.san(m) });
  }
  board.flip(g ? g.you_white !== false : true);
  const name = (n, e) => `<b>${esc(n || "?")}</b> <span class="small">${e ? `(${e})` : ""}</span>`;
  $("lvPlayers").innerHTML = g ? `${name(g.white, g.white_elo)}<span>vs</span>${name(g.black, g.black_elo)}` : "";
  if (L.ids) $("lvHd").textContent = `Stockfish is reviewing game ${Math.max(1, L.ids.indexOf(id) + 1)} of ${L.ids.length}…`;
  v.shown = 0; v.prevHave = 0; v.lastGrowT = 0; v.int = 0; v.speed = 0; v.finish = false; v.shownK = -1;
  if ($("lvGraph")) $("lvGraph").innerHTML = liveGraph(v.line.length - 1);
}
async function startLive(v) {
  const L = G.live;
  panel.innerHTML = `<div class="rv-head"><span class="star">★</span><span>Game Review</span></div>
    <div class="coachbox"><div class="face" aria-hidden="true">!!</div><div class="bubble">
      <div class="hd" id="lvHd">Stockfish is reviewing ${L.who ? `${esc(L.who)}'s game` : L.pgn ? "the game" : "your game"}…</div>
      <div class="small">Here's a replay while you wait. ${L.ids ? "Your games come back to the list as each one is done." : "The review opens by itself as soon as it's ready."}</div></div></div>
    <div class="row small" id="lvPlayers" style="justify-content:space-between;margin:8px 0"></div>
    <div id="lvGraph"></div>
    <div class="progress" role="progressbar" style="margin-top:8px"><i id="lvBar" style="width:0%;transition:width .6s linear"></i></div>
    <div class="row small" style="justify-content:space-between;margin-top:6px"><span id="lvMove"></span><span id="lvEngine" class="small" style="opacity:.7"></span><span id="lvPct"></span></div>
    <div class="rv-foot"><button class="btn" data-mode="${L.back || "games"}">${L.back === "report" ? "Back to Report & Plan" : "Back to My Games"}</button></div>`;
  v.line = [{ pos: new Pos() }];
  await liveGame(v, L.ids ? L.ids[0] : L.id);
  liveDraw(v);
  const tick = () => {
    if (view !== v) { clearInterval(v.timer); return; }
    const sc = G.status && G.status.current;
    if (L.ids && sc && sc.id !== v.gid && L.ids.includes(sc.id) && !v.switching) {
      v.switching = true;
      liveGame(v, sc.id).then(() => { v.switching = false; });
      return;
    }
    const n = v.line.length - 1;
    const cur = (sc && sc.id === v.gid ? sc : null) || (L.cur && (!L.cur.id || !v.gid || L.cur.id === v.gid || L.cur.id === L.id) ? L.cur : null);
    const cps = (cur && cur.cps) || [];
    if (cps.length > v.cps.length) v.cps = cps.slice();
    v.local = !!(cur && cur.local);
    const eng = $("lvEngine");
    if (eng && cur) eng.textContent = cur.local ? `Stockfish 19 on this device · ${BE.threads > 1 ? `${BE.threads} cores` : "1 core (this browser can't use more)"}`
      : cur.total > 1 ? "Stockfish on the server" : "";
    v.src = cur;
    if (v.cps.length < 2) {
      if (v.k >= n) { if (++v.hold > 4) { v.k = 0; v.hold = 0; } } else v.k++;
      liveBoard(v, v.k);
    }
    let pct = cur && cur.total > 1 ? cur.done / cur.total : 0;
    const B = G.batch;
    if (B && B.id === v.gid) {
      const per = B.moves * estRate() * (B.deep ? 5 : 1), spent = (Date.now() - B.t0) / 1000;
      pct = Math.max(pct, Math.min(Math.max(B.base, 0.97), B.base + spent / Math.max(1, per)));
    }
    if (L.ids) pct = (Math.max(0, L.ids.indexOf(v.gid)) + pct) / L.ids.length;
    $("lvBar").style.width = `${Math.round(100 * pct)}%`;
    $("lvPct").textContent = `${Math.round(100 * pct)}%`;
    if (L.error) { clearInterval(v.timer); L.over = true; $("lvHd").textContent = `The review failed: ${L.error}`; return; }
    if (L.done) {
      clearInterval(v.timer);
      L.over = true;
      $("lvHd").textContent = L.ids ? "All done! Back to your games…" : "Done! Opening the review…";
      if (L.id && !L.ids) { CC().lastReview = L.id; CC().lastReviewUser = L.who || null; save(); delete G.reviews[L.id]; }
      liveFinish(v, L).then(() => { if (view === v) { G.live = null; setMode(L.ids ? (L.back || "games") : "review"); } });
    }
  };
  v.timer = setInterval(tick, 650);
  v.fast = setInterval(() => { if (view !== v || L.over) clearInterval(v.fast); else if (L.done || L.error) tick(); }, 150);
  tick();
}
const LG = { W: 640, H: 110 };
async function liveFinish(v, L) {
  if (L.id && !L.ids) {
    try {
      const r = G.reviews[L.id] = await api("/api/game_review", { user: L.who || CC().user, id: L.id });
      if (view === v && r.moves && r.moves.length) {
        v.finish = true;
        v.cps = [(v.cps && v.cps[0] != null) ? v.cps[0] : 30].concat(r.moves.map(m => m.white_cp));
      }
    } catch (e) {}
  }
  const t0 = Date.now();
  while (view === v && v.cps && v.shown < v.cps.length - 1.01 && Date.now() - t0 < 1500) await new Promise(r => setTimeout(r, 40));
  await new Promise(r => setTimeout(r, 200));
}
function liveGraph(n) {
  const { W, H } = LG;
  return `<div class="chart" aria-label="Evaluation graph, drawn as Stockfish works">
    <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" style="height:${H}px;border-radius:6px;box-shadow:0 0 0 1px var(--line);display:block" role="img">
      <rect width="${W}" height="${H}" fill="#2b312e"/>
      <path id="lgArea" d="" fill="#ecebe0"/>
      <line x1="0" x2="${W}" y1="${H / 2}" y2="${H / 2}" stroke="#8f988f" stroke-width="1" stroke-dasharray="3 4" vector-effect="non-scaling-stroke"/>
      <path id="lgLine" d="" fill="none" stroke="#7d877f" stroke-width="1.5" vector-effect="non-scaling-stroke"/>
      <line id="lgHead" x1="0" x2="0" y1="0" y2="${H}" stroke="var(--good)" stroke-width="1.5" vector-effect="non-scaling-stroke" opacity=".8"/>
      <line id="lgCur" x1="0" x2="0" y1="0" y2="${H}" stroke="var(--brilliant)" stroke-width="2" vector-effect="non-scaling-stroke" opacity=".55"/>
    </svg></div>`;
}
function liveBoard(v, k) {
  const it = v.line[Math.max(0, Math.min(v.line.length - 1, k))];
  if (!it || v.shownK === k) return;
  v.shownK = v.k = v.cur = k;
  board.set(it.pos, { last: it.m ? [it.m.from, it.m.to] : null });
  $("lvMove").textContent = k ? `${Math.ceil(k / 2)}${k % 2 ? "." : "..."} ${it.san}` : "Start";
}
function liveDraw(v) {
  const { W, H } = LG;
  let last = performance.now();
  const frame = now => {
    if (view !== v || !$("lgLine")) return;
    const dt = Math.min(0.1, (now - last) / 1000); last = now;
    if (!v.finish && v.src && v.src.cps && v.src.cps.length > (v.cps || []).length) v.cps = v.src.cps.slice();
    const n = Math.max(1, v.line.length - 1), cps = v.cps || [];
    const have = Math.max(0, cps.length - 1);
    if (have > (v.prevHave || 0)) {
      const t = now, inline = !!(G.batch && G.batch.id === v.gid) || !!(G.live && G.live.cur);
      if (v.lastGrowT) v.int = v.int ? 0.5 * v.int + 0.5 * (t - v.lastGrowT) : t - v.lastGrowT;
      v.lastGrowT = t; v.prevHave = have;
      const span = v.finish ? 0.8 : v.local ? Math.max(0.1, Math.min(2, (v.int || 150) / 1000))
        : Math.max(0.6, Math.min(14, (v.int || (inline ? 12000 : 1200)) / 1000));
      v.speed = Math.max(0.5, (have - v.shown) / span);
    }
    if (have > v.shown) v.shown = Math.min(have, v.shown + (v.speed || 2) * dt);
    const x = i => (i / n) * W, y = cp => H * (1 - wpOf(cp == null ? 0 : cp) / 100);
    const k = Math.floor(v.shown), f = v.shown - k;
    if (cps.length) {
      const pts = [];
      for (let i = 0; i <= Math.min(k, have); i++) pts.push([x(i), y(cps[i])]);
      if (f > 0 && k + 1 <= have) {
        const ya = y(cps[k]), yb = y(cps[k + 1]), e = f * f * (3 - 2 * f);
        pts.push([x(k + f), ya + (yb - ya) * e]);
      }
      const tipX = pts[pts.length - 1][0];
      const d = "M" + pts.map(p => `${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join(" L");
      $("lgLine").setAttribute("d", d);
      $("lgArea").setAttribute("d", `M0 ${H} L` + pts.map(p => `${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join(" L") + ` L${tipX.toFixed(1)} ${H} Z`);
      $("lgHead").setAttribute("x1", tipX); $("lgHead").setAttribute("x2", tipX);
    }
    if (cps.length > 1) liveBoard(v, Math.round(v.shown));
    const cx = x(v.cur || 0);
    $("lgCur").setAttribute("x1", cx); $("lgCur").setAttribute("x2", cx);
    requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
}
async function startReview() {
  beWarm();
  wide(false);
  board.enabled = false;
  const cc = CC(), id = cc.lastReview, who = cc.lastReviewUser || cc.user;
  const v = { kind: "greview", id, cur: 0, onClick: reviewClick };
  view = v;
  if (G.live && !G.live.over && (id === "__live" || id === G.live.id)) { v.kind = "live"; startLive(v); return; }
  if (!id) {
    board.set(new Pos(), { last: null });
    panel.innerHTML = `<div class="head"><h1>Game Review</h1><p>Pick a game in <button class="textbtn" data-mode="games">My Games</button> and analyse it first.</p></div>`;
    return;
  }
  panel.innerHTML = `<div class="msg">Loading the review…</div>`;
  let r;
  try { r = G.reviews[id] || (G.reviews[id] = await api("/api/game_review", { user: who, id })); }
  catch (e) { panel.innerHTML = `<div class="msg bad">${esc(e.message)}</div><button class="btn" data-mode="games">My Games</button>`; return; }
  if (view !== v) return;
  v.r = r;
  v.you = r.you === "w";
  labelStyle(r);
  v.line = [{ pos: new Pos(r.moves.length ? r.moves[0].fen : undefined) }];
  for (const rec of r.moves) {
    const p = v.line[v.line.length - 1].pos, m = p.find(rec.uci);
    if (!m) break;
    v.line.push({ pos: p.play(m), m, rec });
  }
  v.goTo = i => { if (v.page === "idea") v.page = "moves"; v.cur = Math.max(0, Math.min(v.line.length - 1, i)); reviewShow(v); };
  v.step = d => v.page === "idea" ? ideaStep(v, d) : v.goTo(v.cur + d);
  board.flip(v.you);
  reviewShow(v);
  reviewPrefetch(v);
}
const LABEL_STYLES = { chesscom: "Chess.com style", stockfish: "Stockfish (plain)" };
function labelStyle(r) {
  const style = CC().labels === "stockfish" ? "stockfish" : "chesscom";
  for (const m of r.moves) {
    if (m.label0 == null) m.label0 = m.label;
    m.label = style === "chesscom" || m.label0 === "book" ? m.label0
      : m.loss > 20 ? "blunder" : m.loss > 10 ? "mistake" : m.loss > 5 ? "inaccuracy" : m.is_best ? "best" : "good";
  }
  for (const [side, col] of [["you", r.you], ["opp", r.you === "w" ? "b" : "w"]]) {
    const c = Object.fromEntries(ORDER.map(k => [k, 0]));
    for (const m of r.moves) if (m.color === col) c[m.label]++;
    r.stats[side].counts = c;
  }
  r.labelStyle = style;
}
function labelPicker(r) {
  return `<div class="row small" style="align-items:center;gap:6px;margin:2px 0 6px">Labels:
    ${Object.entries(LABEL_STYLES).map(([k, t]) => `<button class="btn${r.labelStyle === k ? " main" : ""}" style="padding:3px 10px" data-g="labels-${k}">${t}</button>`).join("")}</div>`;
}
function myLast(v) {
  for (let i = v.cur; i > 0; i--) if ((v.line[i].rec.color === "w") === v.you) return i;
  return 0;
}
function nextBad(v, dir = 1) {
  for (let i = v.cur + dir; i > 0 && i < v.line.length; i += dir) {
    const rec = v.line[i].rec;
    if (rec && (rec.color === "w") === v.you && BADMOVE.has(rec.label)) return i;
  }
  return -1;
}
const SAY = {
  brilliant: "is brilliant", great: "is a great move", best: "is best", excellent: "is excellent", good: "is good", book: "is a book move",
  inaccuracy: "is an inaccuracy", mistake: "is a mistake", miss: "is a miss", blunder: "is a blunder",
};
const WHY = {
  brilliant: "A sound sacrifice, and the best move.", great: "The only good move here: the next best was much worse.",
  best: "Stockfish's top choice.", excellent: "Almost as good as the best move.", good: "A fine move, a little below the best.",
  book: "A known opening move.", inaccuracy: "A small slip.", mistake: "This gives away a real part of your chances.",
  miss: "Your opponent had just made an error, and this move lets the chance go.", blunder: "This throws away a large part of the game.",
};
function clocksAt(v, i) {
  const base = +(String(v.r.game.time_control || "").split("+")[0]) || null;
  const c = { w: base, b: base };
  for (let k = 1; k <= i; k++) { const rec = v.line[k].rec; if (rec.clock != null) c[rec.color] = rec.clock; }
  return c;
}
function reviewBars(v) {
  const g = v.r.game, c = clocksAt(v, v.cur), s = v.r.stats;
  const w = { name: g.white, rating: g.white_elo, white: true, clock: c.w, extra: v.you ? "" : "" };
  const b = { name: g.black, rating: g.black_elo, white: false, clock: c.b };
  if (board.white) players(b, w); else players(w, b);
}
function phaseIcon(ph) {
  if (!ph || ph.accuracy == null) return `<span class="small">–</span>`;
  const a = ph.accuracy;
  const k = a >= 90 ? "best" : a >= 80 ? "excellent" : a >= 70 ? "good" : a >= 55 ? "inaccuracy" : a >= 40 ? "mistake" : "blunder";
  return `<span title="${pc1(a)} accuracy">${lbl(k)}</span>`;
}
function reviewShow(v) {
  const it = v.line[v.cur], rec = it.rec, r = v.r, g = r.game;
  if (!v.page) v.page = "summary";
  if (v.page === "summary" && v.cur > 0) v.page = "moves";
  let arrows = [];
  if (rec && (rec.color === "w") === v.you) {
    if (rec.arrows) arrows = arrowsOf(rec.arrows);
    else if (!rec.is_best && rec.label !== "book") arrows = [[sqOf(rec.best_uci.slice(0, 2)), sqOf(rec.best_uci.slice(2, 4)), "g"]];
    else if (it.m) arrows = [[it.m.from, it.m.to, "g"]];
  }
  board.set(it.pos, { last: it.m ? [it.m.from, it.m.to] : null, arrows, badge: rec ? { s: it.m.to, kind: rec.label, text: LABEL[rec.label][0] } : null });
  reviewBars(v);
  evalSide(rec ? rec.white_cp : 30);
  board.enabled = true;
  board.onMove = m => startWhatIf(v, { at: v.cur, first: m });
  const s = r.stats;
  const wSt = v.you ? s.you : s.opp, bSt = v.you ? s.opp : s.you;
  const title = `<div class="rv-head">${v.page === "moves" ? `<button class="textbtn" data-g="summary" aria-label="Back to the summary">‹</button>` : ""}
      <span class="star">★</span><span>Game Review</span>${CC().lastReviewUser ? `<span class="small" style="margin-left:auto">${esc(CC().lastReviewUser)}'s game · not counted for you</span>` : ""}</div>`;
  if (v.page === "summary") {
    const yourSt = s.you;
    const res = g.outcome === "win" ? "You won" : g.outcome === "loss" ? "You lost" : "A draw";
    const worst = s.moments.worst.length;
    const bubble = `<div class="hd">${res} (${esc(g.how)}).</div>
      <div>${esc(g.opening || "An unnamed opening")}${g.book_plies ? `, in book until move ${Math.ceil(g.book_plies / 2)}` : ""}.
      You played with <b>${pc1(yourSt.accuracy)}</b> accuracy${worst ? `, and there ${worst === 1 ? "is 1 moment" : `are ${worst} moments`} worth a closer look` : ""}.</div>`;
    panel.innerHTML = `${title}
      <div class="coachbox"><div class="face" aria-hidden="true">!!</div><div class="bubble">${bubble}</div></div>
      ${evalGraph(v)}
      <div class="sumgrid">
        <div class="acc-row"><span class="pl"><span class="av w">${esc(g.white[0].toUpperCase())}</span>${esc(g.white)}</span><span class="small">Players</span><span class="pl"><span class="av b">${esc(g.black[0].toUpperCase())}</span>${esc(g.black)}</span></div>
        <div class="acc-row"><span class="accb w">${pc1(wSt.accuracy)}</span><span class="small">Accuracy</span><span class="accb b">${pc1(bSt.accuracy)}</span></div>
        <div class="sep"></div>
        ${labelPicker(r)}
        ${classTable(v)}
        <div class="sep"></div>
        <div class="acc-row"><span class="gr">${wSt.rating ?? "–"}</span><span class="small" title="A rough estimate from the win chance you lost per move while the game was still open. Only the moves count, not anyone's rating.">Game Rating</span><span class="gr">${bSt.rating ?? "–"}</span></div>
        ${["opening", "middlegame", "endgame"].map(p => `<div class="acc-row"><span>${phaseIcon(wSt.phases[p])}</span><span class="small">${p[0].toUpperCase() + p.slice(1)}</span><span>${phaseIcon(bSt.phases[p])}</span></div>`).join("")}
      </div>
      ${summaryHtml(v)}
      <div class="rv-foot"><button class="btn main big" data-g="start">Start Review</button></div>`;
  } else {
    const mi = myLast(v), my = mi > 0 ? v.line[mi].rec : null;
    let bubble;
    if (!my) bubble = `<div class="hd">${rec ? `${esc(rec.san)} was played.` : "The starting position."}</div><div>You haven't moved yet. Press ▶ to go through the game, or drag a piece to play a different move.</div>`;
    else {
      const better = !my.is_best && my.label !== "book" ? `<div style="margin-top:6px"><b>Best was:</b> <b class="mono">${esc(my.best_san)}</b> <span class="small mono">${esc(my.best_line)}</span></div>` : "";
      const why = my.why ? `<ul>${my.why.map(t => `<li>${esc(t)}</li>`).join("")}</ul>` : "";
      const reply = rec !== my ? `<div class="small" style="margin-top:6px">They answered ${lbl(rec.label)}<b class="mono">${esc(rec.san)}</b> (${LABEL[rec.label][1].toLowerCase()}).</div>` : "";
      bubble = `<div class="hd">${lbl(my.label)}<span class="lc-${my.label}">Your move ${esc(my.san)} ${SAY[my.label]}</span>
          <span class="evp ${my.white_cp >= 0 ? "w" : ""}">${fmt(my.white_cp)}</span></div>
        <div>${WHY[my.label]}${my.loss > 1 ? ` <span class="small">(you lost ${my.loss}% win chance)</span>` : ""}</div>${better}${why}${reply}
        <div style="margin-top:8px" class="row">${IDEA_FOR.has(my.label) ? `<button class="btn main" data-g="idea">💡 ${IDEA_LABEL}</button>` : ""}${BADMOVE.has(my.label) && my.label !== "inaccuracy" ? `<button class="btn" data-g="practise">Practise this position</button><button class="btn" data-g="whatif">Retry this move</button>` : ""}</div>`;
    }
    const nb = nextBad(v, 1);
    panel.innerHTML = `${title}
      <div class="coachbox"><div class="face" aria-hidden="true">!!</div><div class="bubble">${bubble}</div></div>
      ${evalGraph(v, 70)}
      ${gameSheet(v)}
      <div class="small">Drag a piece on the board to try your own move against Stockfish (~${v.you ? g.black_elo : g.white_elo}).</div>
      <div class="rv-foot">
        <div class="navbtns"><button class="btn" data-g="first" aria-label="First move">⏮</button><button class="btn" data-g="prev" aria-label="Previous move">◀</button>
          <button class="btn" data-g="next" aria-label="Next move">▶</button><button class="btn" data-g="last" aria-label="Last move">⏭</button></div>
        <button class="btn main big" data-g="nextbad" ${nb < 0 ? "disabled" : ""}>Next mistake ▶</button>
        <button class="btn" data-g="toanalysis">Open in Analysis</button></div>`;
    const sh = panel.querySelector(".gsheet .on");
    if (sh) { const box = panel.querySelector(".gsheet"); box.scrollTop = Math.max(0, sh.offsetTop - box.offsetTop - box.clientHeight / 2); }
    if (my) reviewSay(v, mi);
  }
  bindChart(v);
}
const KEY_MOMENT = new Set(["brilliant", "inaccuracy", "mistake", "miss", "blunder"]);
const IDEA_LABEL = "Explain the idea";
const evText = cp => cp >= 9000 ? "White is mating" : cp <= -9000 ? "Black is mating" : `${cp >= 0 ? "+" : ""}${(cp / 100).toFixed(1)} (${cp >= 0 ? "White" : "Black"} better)`;
function rvAnswer(rec) {
  const t = (rec.why || []).find(x => x.startsWith("Stockfish's answer:"));
  const m = t && t.match(/^Stockfish's answer:\s*(.*?)(?:, which .*|\.)?$/);
  return m ? m[1].trim() : "";
}
function reviewFacts(v, mi) {
  const my = v.line[mi].rec, full = KEY_MOMENT.has(my.label) || my.label === "great";
  const before = v.line[mi - 1].pos.fen(), after = v.line[mi].pos.fen(), side = v.you ? "w" : "b";
  const mine = (my.color === "w") === v.you, who = mine ? "the player" : "the opponent", other = mine ? "the opponent" : "the player";
  const Who = who[0].toUpperCase() + who.slice(1), Other = other[0].toUpperCase() + other.slice(1);
  const facts = [`The player plays ${v.you ? "White" : "Black"}.`,
    `${Who}'s move ${my.san} ${SAY[my.label]}${my.loss > 1 ? `: it lost ${my.loss}% win chance` : ""}.`];
  if (!my.is_best && my.label !== "book") facts.push(`Instead of ${my.san}, ${who}'s best move was ${my.best_san} (Stockfish's choice for ${who}, not a reply).${full ? ` Stockfish's line: ${my.best_line}.` : ""}`);
  else if (my.label !== "book") facts.push(`${my.san} was Stockfish's top move.${full && my.best_line ? ` Stockfish's line: ${my.best_line}.` : ""}`);
  const lines = [], brill = my.label === "brilliant";
  if (brill) facts.push(`${my.san} is a brilliant move: a sacrifice that works, played by ${who}. Explain the idea of the sacrifice move by move with Stockfish's line.`);
  if (full) {
    facts.push(...(my.why || []).map(x => mine ? x : x.replace(/costs you/g, "costs the opponent")));
    const prevCp = mi > 1 ? v.line[mi - 1].rec.white_cp : 30;
    facts.push(`Evaluation before the move: ${evText(prevCp)}; after it: ${evText(my.white_cp)}.`);
    const next = [];
    for (let i = mi + 1; i < v.line.length && next.length < 6; i++) {
      const r = v.line[i].rec, m2 = (r.color === "w") === v.you;
      next.push(`${r.san} (${m2 ? "the player" : "the opponent"}: ${LABEL[r.label][1].toLowerCase()})`);
    }
    if (next.length) {
      const end = v.line[Math.min(v.line.length - 1, mi + next.length)].rec;
      facts.push(`What happened next in the game: ${next.join(", ")}. Evaluation after these moves: ${evText(end.white_cp)}.`);
      const slip = v.line.slice(mi + 1, mi + 1 + next.length).map(x => x.rec).find(r => (r.color === my.color) === false && BADMOVE.has(r.label));
      if (BADMOVE.has(my.label)) facts.push(slip ? `${Other} did not punish it at once: ${slip.san} ${SAY[slip.label]}.` : `${Other}'s next moves were accurate.`);
    } else facts.push(`This was the last move of the game (${v.r.game.how || "the game ended"}).`);
    const ans = rvAnswer(my);
    if (ans) {
      lines.push({ fen: after, line: ans, player: side, name: `Stockfish's answer to ${my.san}` });
      if (BADMOVE.has(my.label) && my.label !== "miss") facts.push(`What ${other} should have played to punish ${my.san} is Stockfish's answer: ${ans}. Explain its idea move by move.`);
    }
    if (my.label === "miss" && my.best_line) facts.push(`${Who} missed ${my.best_san}: explain Stockfish's line ${my.best_line} move by move, the chance that was missed.`);
    if (my.label === "great" && my.best_line) facts.push(`${my.san} was the only good move: explain the idea of Stockfish's line ${my.best_line} move by move.`);
    if (my.best_line) lines.push({ fen: before, line: my.best_line, player: side, name: "Stockfish's best line" });
  }
  return { facts, lines, fens: [before, after], style: brill ? "brilliant" : full ? "review" : "short",
    cache: `${brill ? "rv5" : "rv4"}:${v.r.game.id}:${mi}:${v.r.labelStyle}`, delay: KEY_MOMENT.has(my.label) ? 0 : my.label === "great" ? 2000 : 1200 };
}
const IDEA_FOR = new Set(["brilliant", "great", "inaccuracy", "miss", "mistake", "blunder"]);
function reviewTemplate(v, mi) {
  const my = v.line[mi].rec, g = v.r.game, name = g.opening;
  if (my.label === "book") {
    const now = my.opening || name, before = mi > 1 ? v.line[mi - 1].rec.opening : null, fam = x => String(x || "").split(":")[0];
    const last = my.ply + 1 >= (g.book_plies || 0);
    const head = !now ? `${my.san} is a book move.`
      : now === before || (!my.opening && name) ? `${my.san} is a book move in the ${now}.`
      : !before ? `${my.san} is a book move: the ${now}.`
      : fam(now) !== fam(before) ? `${my.san} is a book move, changing the opening to the ${now}.`
      : `${my.san} is a book move, going into the ${now}.`;
    return last ? `${head} It's your last book move: from here you're on your own.` : head;
  }
  if (my.label === "best") return my.is_best ? `${my.san} is the best move.` : `${my.san} is as good as the top move, ${my.best_san}.`;
  if (my.label === "excellent") return `${my.san} is an excellent move. The top move was ${my.best_san}.`;
  if (my.label === "good") return `${my.san} is a good move. The top recommended move was ${my.best_san}.`;
  if (my.label === "great") return `${my.san} is a great move: the only move that keeps it going${my.gap ? ` (the next best gave up ${my.gap}% win chance)` : ""}.`;
  return null;
}
function reviewSay(v, mi) {
  const el = panel.querySelector(".bubble"), my = v.line[mi].rec, t = reviewTemplate(v, mi);
  if (t) el.insertAdjacentHTML("afterbegin", `<div class="pl-say pl-tpl">${esc(t)}</div>`);
  if (t && my.label !== "great") return;
  const f = reviewFacts(v, mi);
  if (my.label === "great" && !SAY_CACHE.has(f.cache)) {
    setTimeout(() => { if (el.isConnected) coachSay(el, f.facts, () => { const x = el.querySelector(".pl-tpl"); if (x) x.remove(); }, Object.assign({}, f, { delay: 0 })); }, 2000);
    return;
  }
  if (t) { const x = el.querySelector(".pl-tpl"); if (x) x.remove(); }
  coachSay(el, f.facts, null, f);
}
async function reviewPrefetch(v) {
  if (!groqKey()) return;
  const token = v.prefetch = {};
  for (let mi = 1; mi < v.line.length; mi++) {
    const rec = v.line[mi].rec;
    if ((rec.color === "w") !== v.you || !KEY_MOMENT.has(rec.label)) continue;
    const f = reviewFacts(v, mi);
    if (SAY_CACHE.has(f.cache)) continue;
    if (view !== v || v.prefetch !== token) return;
    let d = null;
    try { d = await sayFetch(f.facts, f); } catch (e) { return; }
    if (!d || (!d.text && d.reason && d.reason !== "ungrounded")) return;
    await new Promise(r => setTimeout(r, 1500));
  }
}
function ideaLine(pos0, text) {
  const steps = [];
  let p = pos0;
  for (let tok of String(text || "").replace(/…/g, "...").split(/\s+/)) {
    tok = tok.split(".").pop().replace(/[,;]$/, "");
    if (!tok) continue;
    const m = p.fromSan(tok.replace(/^0-0-0$/, "O-O-O").replace(/^0-0$/, "O-O"));
    if (!m) break;
    steps.push({ m, san: p.san(m), white: p.white, pos: p = p.play(m) });
    if (steps.length >= 8) break;
  }
  return steps;
}
function ideaOpen(v) {
  const mi = myLast(v), my = v.line[mi].rec, before = v.line[mi - 1].pos;
  const lines = [];
  const played = { m: v.line[mi].m, san: my.san, white: before.white, pos: v.line[mi].pos };
  const game = [];
  for (let i = mi + 1; i < v.line.length && game.length < 5; i++) game.push({ m: v.line[i].m, san: v.line[i].rec.san, white: v.line[i - 1].pos.white, pos: v.line[i].pos });
  if (BADMOVE.has(my.label)) {
    const ans = ideaLine(v.line[mi].pos, rvAnswer(my));
    lines.push({ name: `Why ${my.san} ${SAY[my.label]}`, steps: [played, ...(ans.length ? ans : game)] });
    lines.push({ name: `What ${my.best_san} does`, steps: ideaLine(before, my.best_line) });
  } else if (my.is_best && my.best_line) {
    lines.push({ name: `The idea of ${my.san}`, steps: ideaLine(before, my.best_line) });
    if (game.length) lines.push({ name: "What happened in the game", steps: [played, ...game] });
  } else {
    lines.push({ name: `After ${my.san}`, steps: [played, ...game] });
    if (my.best_line && my.label !== "book") lines.push({ name: `Stockfish's ${my.best_san}`, steps: ideaLine(before, my.best_line) });
  }
  v.idea = { mi, lines: lines.filter(l => l.steps.length), li: 0, i: 0, before, text: (SAY_CACHE.get(reviewFacts(v, mi).cache) || {}).text };
  v.page = "idea";
  ideaShow(v);
}
function ideaStep(v, d) {
  const L = v.idea.lines[v.idea.li];
  v.idea.i = Math.max(0, Math.min(L.steps.length, v.idea.i + d));
  ideaShow(v);
}
function ideaShow(v) {
  const I = v.idea, my = v.line[I.mi].rec, L = I.lines[I.li] || { name: "", steps: [] }, st = I.i ? L.steps[I.i - 1] : null;
  board.enabled = false; board.onMove = null;
  const yours = st && st.white === v.you;
  board.set(st ? st.pos : I.before, { last: st ? [st.m.from, st.m.to] : null, arrows: st ? [[st.m.from, st.m.to, yours ? "g" : "r"]] : [],
    badge: st && I.i === 1 && st.san === my.san ? { s: st.m.to, kind: my.label, text: LABEL[my.label][0] } : null });
  const why = I.text ? esc(I.text) : `${WHY[my.label]}${(my.why || []).length ? `<ul>${my.why.map(t => `<li>${esc(t)}</li>`).join("")}</ul>` : ""}`;
  const cap = !st ? `The position before ${esc(my.san)}. Press ▶ to play through the idea.`
    : `<b class="mono">${esc(st.san)}</b> <span class="small">${yours ? "your move" : "your opponent"}${I.i === 1 && st.san === my.san ? "" : I.i === L.steps.length ? " · end of the line" : ""}</span>`;
  panel.innerHTML = `<div class="rv-head"><button class="textbtn" data-g="idea-back" aria-label="Back to the review">‹</button><span class="star">💡</span><span>${IDEA_LABEL}</span></div>
    <div class="coachbox"><div class="face" aria-hidden="true">!!</div><div class="bubble"><div class="hd">${lbl(my.label)}<span class="lc-${my.label}">${esc(my.san)} ${SAY[my.label]}</span></div><div>${why}</div></div></div>
    ${I.lines.length > 1 ? `<div class="row" style="gap:6px">${I.lines.map((l, k) => `<button class="btn${k === I.li ? " main" : ""}" data-g="idea-line" data-i="${k}" style="padding:4px 10px">${esc(l.name)}</button>`).join("")}</div>` : `<div class="small"><b>${esc(L.name)}</b></div>`}
    <div class="msg" style="font-size:17px">${cap}</div>
    <div class="small">Step ${I.i} of ${L.steps.length}. Use ◀ ▶ (or the arrow keys).</div>
    <div class="rv-foot"><div class="navbtns"><button class="btn" data-g="idea-first" aria-label="Start">⏮</button><button class="btn" data-g="idea-prev" aria-label="Back">◀</button>
      <button class="btn" data-g="idea-next" aria-label="Forward">▶</button><button class="btn" data-g="idea-last" aria-label="End">⏭</button></div>
      <button class="btn" data-g="idea-back">Back to the review</button></div>`;
}
function classTable(v) {
  const s = v.r.stats, w = v.you ? s.you : s.opp, b = v.you ? s.opp : s.you;
  const keys = v.r.labelStyle === "stockfish" ? ["best", "good", "book", "inaccuracy", "mistake", "blunder"] : ORDER;
  return `<table class="cls-tbl"><tbody>${keys.map(k => `<tr><td class="c lc-${k}">${w.counts[k]}</td>
    <td class="mid">${lbl(k)}<span style="min-width:84px">${LABEL[k][1]}</span></td><td class="c lc-${k}">${b.counts[k]}</td></tr>`).join("")}</tbody></table>`;
}
function gameSheet(v) {
  const rows = [];
  for (let i = 1; i < v.line.length; i++) {
    const rec = v.line[i].rec, n = Math.floor(rec.ply / 2);
    if (!rows[n]) rows[n] = { w: "", b: "" };
    const icon = ["brilliant", "great", "best", "inaccuracy", "mistake", "miss", "blunder"].includes(rec.label)
      ? `<span class="mi lbl ${rec.label}">${moveIcon(rec.label) || LABEL[rec.label][0]}</span>` : "";
    rows[n][rec.color] = `<button data-go="${i}" class="${i === v.cur ? "on" : ""}">${icon}${esc(rec.san)}</button>`;
  }
  const html = rows.map((r, n) => r ? `<div class="mr"><span class="n">${n + 1}.</span>${r.w || "<span></span>"}${r.b || "<span></span>"}</div>` : "").join("");
  return `<div class="gsheet" id="sheet">${html}</div>`;
}
function evalGraph(v, H = 110) {
  const W = 640, n = v.line.length - 1;
  if (!n) return "";
  const x = i => (i / n) * W, y = wp => H * (1 - wp / 100);
  const pts = [[0, y(50)]];
  for (let i = 1; i <= n; i++) pts.push([x(i), y(wpOf(v.line[i].rec.white_cp))]);
  const area = `M0 ${H} ` + pts.map(p => `L${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join(" ") + ` L${W} ${H} Z`;
  const line = "M" + pts.map(p => `${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join(" L");
  const cx = x(v.cur);
  return `<div class="chart" id="evalChart" aria-label="Evaluation graph: higher is better for White">
    <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" style="height:${H}px;border-radius:6px;box-shadow:0 0 0 1px var(--line)" role="img">
      <rect width="${W}" height="${H}" fill="#2b312e"/>
      <path d="${area}" fill="#ecebe0"/>
      <line x1="0" x2="${W}" y1="${H / 2}" y2="${H / 2}" stroke="#8f988f" stroke-width="1" stroke-dasharray="3 4" vector-effect="non-scaling-stroke"/>
      <path d="${line}" fill="none" stroke="#7d877f" stroke-width="1.5" vector-effect="non-scaling-stroke"/>
      <line id="evalCur" x1="${cx}" x2="${cx}" y1="0" y2="${H}" stroke="var(--brilliant)" stroke-width="2" vector-effect="non-scaling-stroke"/>
      <line id="evalHover" x1="0" x2="0" y1="0" y2="${H}" stroke="var(--plan)" stroke-width="1" vector-effect="non-scaling-stroke" visibility="hidden"/>
    </svg>
    <div class="evmarks">${[...Array(n).keys()].map(k => k + 1).filter(i => ["brilliant", "great", "mistake", "miss", "blunder"].includes(v.line[i].rec.label))
      .map(i => `<span class="lbl ${v.line[i].rec.label}" style="position:absolute;left:${(100 * i / n).toFixed(2)}%;top:${(100 * pts[i][1] / H).toFixed(2)}%;transform:translate(-50%,-50%) scale(.8);box-shadow:0 0 0 2px var(--panel)">${LABEL[v.line[i].rec.label][0]}</span>`).join("")}</div>
    <div class="tip" id="evalTip" hidden></div></div>`;
}
function bindChart(v) {
  const box = $("evalChart");
  if (!box) return;
  const svg = box.querySelector("svg"), tip = $("evalTip"), hov = $("evalHover"), n = v.line.length - 1;
  const at = e => { const b = svg.getBoundingClientRect(); return Math.max(1, Math.min(n, Math.round((e.clientX - b.left) / b.width * n))); };
  box.style.cursor = "pointer";
  box.addEventListener("pointermove", e => {
    const i = at(e), rec = v.line[i].rec, b = svg.getBoundingClientRect();
    const xpx = (i / n) * b.width;
    hov.setAttribute("x1", (i / n) * 640); hov.setAttribute("x2", (i / n) * 640); hov.setAttribute("visibility", "visible");
    tip.hidden = false;
    tip.style.left = xpx + "px"; tip.style.top = "0px";
    tip.textContent = `${moveNo(rec.ply)} ${rec.san} · ${LABEL[rec.label][1]} · ${fmt(rec.white_cp)}`;
  });
  box.addEventListener("pointerleave", () => { tip.hidden = true; hov.setAttribute("visibility", "hidden"); });
  box.addEventListener("click", e => v.goTo(at(e)));
}
function summaryHtml(v) {
  const s = v.r.stats, a = v.you ? s.you : s.opp, b = v.you ? s.opp : s.you;
  const you = s.you, opp = s.opp;
  const ph = ["opening", "middlegame", "endgame"].filter(p => you.phases[p] || opp.phases[p]).map(p => {
    const y = you.phases[p] || {}, o = opp.phases[p] || {};
    return `<tr><td>${p[0].toUpperCase() + p.slice(1)}</td><td class="num"><b>${pc1(y.accuracy)}</b></td><td class="num">${y.rating ?? "–"}</td><td class="num">${pc1(o.accuracy)}</td><td class="num">${o.rating ?? "–"}</td></tr>`;
  }).join("");
  const habits = s.habits.map(h => `<li><span class="${h.ok ? "ok" : "no"}">${h.ok ? "✓" : "✗"}</span><span><b>${esc(h.title)}</b>. ${esc(h.text)}</span></li>`).join("");
  const go = ply => `<button class="textbtn" data-go="${ply + 1}">${moveNo(ply)}</button>`;
  const time = [];
  if (s.avg_spent != null) time.push(`You spent ${s.avg_spent} s per move on average.`);
  if (s.fast_errors.length) time.push(`Errors played in under ${s.fast_threshold} s while you still had time: ${s.fast_errors.map(go).join(", ")}.`);
  if (s.time_trouble.length) time.push(`You were short of time from move ${go(s.time_trouble[0])}${s.trouble_errors.length ? `, with ${s.trouble_errors.length} error${s.trouble_errors.length > 1 ? "s" : ""} after that` : ""}.`);
  if (s.threw_win != null) time.push(`You stood clearly better and let it go at ${go(s.threw_win)}.`);
  if (!time.length) time.push("No clock problems found.");
  return `<details class="card insights"><summary><b>Insights</b> <span class="small">phases, habits, clock</span></summary>
      <table class="tbl"><thead><tr><th></th><th class="num">Your acc.</th><th class="num">≈ rating</th><th class="num">Opp. acc.</th><th class="num">≈ rating</th></tr></thead><tbody>${ph}</tbody></table>
      <h3>Habits</h3><ul class="checks">${habits}</ul>
      <h3>Clock and turning points</h3>${time.map(t => `<div class="small">${t}</div>`).join("")}</details>`;
}
function reviewClick(b) {
  const g = b.dataset.g, v = view;
  if (!g) return false;
  if (g === "first") v.goTo(0);
  else if (g === "prev") v.goTo(v.cur - 1);
  else if (g === "next") v.goTo(v.cur + 1);
  else if (g === "last") v.goTo(v.line.length - 1);
  else if (g === "nextbad") { const i = nextBad(v, 1); if (i > 0) v.goTo(i); }
  else if (g === "prevbad") { const i = nextBad(v, -1); if (i > 0) v.goTo(i); }
  else if (g === "whatif") {
    const mi = myLast(v);
    if (mi > 0 && mi !== v.cur) startWhatIf(v, { at: mi - 1, replaced: v.line[mi].rec });
    else startWhatIf(v);
  }
  else if (g === "toanalysis") openAnalysis(v.line[0].pos.fen(), v.line.slice(1).map(x => uciOf(x.m)), v.cur);
  else if (g === "idea") ideaOpen(v);
  else if (g === "idea-back") { v.page = "moves"; reviewShow(v); }
  else if (g === "idea-line") { v.idea.li = +b.dataset.i; v.idea.i = 0; ideaShow(v); }
  else if (g === "idea-first") { v.idea.i = 0; ideaShow(v); }
  else if (g === "idea-prev") ideaStep(v, -1);
  else if (g === "idea-next") ideaStep(v, 1);
  else if (g === "idea-last") ideaStep(v, 99);
  else if (g.startsWith("labels-")) { CC().labels = g.slice(7); save(); labelStyle(v.r); reviewShow(v); }
  else if (g === "start") { v.page = "moves"; v.goTo(Math.max(1, v.cur)); }
  else if (g === "summary") { v.page = "summary"; v.cur = 0; reviewShow(v); }
  else if (g === "practise") { const rec = v.line[myLast(v)].rec; G.pick = { game: v.r.game.id, ply: rec.ply }; CC().drillKind = "fix"; save(); setMode("drills"); }
  else return false;
  return true;
}
function startWhatIf(rv, opts = {}) {
  run++;
  const g = rv.r.game;
  const curRec = rv.line[rv.cur].rec;
  const from = opts.at !== undefined ? opts.at : curRec && (curRec.color === "w") === rv.you ? rv.cur - 1 : rv.cur;
  const at = rv.line[from];
  const you = at.pos.white;
  const w = {
    kind: "whatif", rv, from, replaced: opts.replaced || (from !== rv.cur && opts.at === undefined ? curRec : null), start: at.pos, fen: at.pos.fen(),
    you, opp: you ? g.black : g.white, me: you ? g.white : g.black,
    elo: opts.elo || (you ? g.black_elo : g.white_elo) || 1200,
    hist: [{ pos: at.pos, m: at.m, san: null }], cp: at.rec ? at.rec.white_cp : 30,
    busy: false, over: null, onClick: whatIfClick, opts: { at: from },
  };
  w.hist[0].cp = w.cp;
  w.step = d => whatIfClick({ dataset: { g: d > 0 ? "wi-next" : "wi-prev" } });
  view = w;
  board.onMove = m => whatIfYou(w, m);
  if (opts.first) { whatIfYou(w, opts.first); return; }
  whatIfTurn(w);
}
const wiMoves = w => w.hist.slice(1).map(h => uciOf(h.m));
function whatIfShow(w, note) {
  const last = w.hist.length - 1;
  const idx = w.sel == null || w.sel > last ? last : w.sel;
  const h = w.hist[idx];
  const live = idx === last;
  const arrows = h.mine && h.r && !h.r.ok ? [[sqOf(h.r.best.slice(0, 2)), sqOf(h.r.best.slice(2, 4)), "g"]] : [];
  board.set(h.pos, { last: h.m && idx ? [h.m.from, h.m.to] : null, arrows, badge: idx && h.label ? { s: h.m.to, kind: h.label, text: LABEL[h.label][0] } : null });
  board.enabled = live && !w.busy && !w.over && h.pos.white === w.you;
  const bot = { name: `Stockfish as ${w.opp}`, rating: w.elo, white: !w.you, extra: "bot" }, me = { name: w.me, white: w.you };
  if (board.white === w.you) players(bot, me); else players(me, bot);
  evalSide(h.cp != null ? h.cp : w.cp);
  const startPly = (w.start.full - 1) * 2 + (w.start.white ? 0 : 1);
  const rows = [];
  w.hist.slice(1).forEach((x, i) => {
    const p = startPly + i, n = Math.floor(p / 2), col = p % 2 ? "b" : "w";
    if (!rows[n]) rows[n] = { w: "", b: "" };
    const icon = x.label ? `<span class="mi lbl ${x.label}">${moveIcon(x.label) || LABEL[x.label][0]}</span>` : x.mine || x.bot ? `<span class="mi" style="background:#5d5b57">…</span>` : "";
    rows[n][col] = `<button data-g="wi-go" data-i="${i + 1}" class="${i + 1 === idx ? "on" : ""}">${icon}${esc(x.san)}</button>`;
  });
  const list = rows.map((r, n) => r ? `<div class="mr"><span class="n">${n + 1}.</span>${r.w || "<span></span>"}${r.b || "<span></span>"}</div>` : "").join("");
  let mi = idx;
  while (mi > 0 && !w.hist[mi].mine) mi--;
  const my = mi ? w.hist[mi] : null;
  let rated = "";
  if (my && my.r) {
    const r = my.r;
    rated = `<div class="hd">${lbl(r.label)}<span class="lc-${r.label}">Your move ${esc(r.san)} ${SAY[r.label]}</span>${my.cp != null ? `<span class="evp ${my.cp >= 0 ? "w" : ""}">${fmt(my.cp)}</span>` : ""}</div>
      <div>${r.ok ? (r.label === "best" ? `${WHY.best}` : `${WHY[r.label] || "Fine."} Stockfish's top choice was <b class="mono">${esc(r.best_san)}</b>.`)
        : `${WHY[r.label]} You gave away ${r.loss}% win chance. Best was <b class="mono">${esc(r.best_san)}</b> <span class="small mono">${esc(r.line)}</span>`}</div>`;
  } else if (my) rated = `<div class="hd"><span class="mi" style="background:#5d5b57;width:20px;height:20px">…</span> Rating your move ${esc(my.san)}…</div>`;
  if (idx && !h.mine) {
    const reply = `<div class="small" style="margin-top:6px">Stockfish ${my ? "answered" : "played"} ${h.label ? lbl(h.label) : ""}<b class="mono">${esc(h.san)}</b>${h.label ? ` (${LABEL[h.label][1].toLowerCase()})` : ""}.</div>`;
    rated = rated ? rated + reply : `<div class="hd">${w.replaced ? `You're back before ${moveNo(w.replaced.ply)} ${esc(w.replaced.san)}.` : "Your turn."}</div>${reply}`;
  }
  const intro = w.replaced ? `You're back before ${moveNo(w.replaced.ply)} ${esc(w.replaced.san)}. Try another move.`
    : `You took over ${w.from ? `after ${moveNo(w.rv.line[w.from].rec.ply)} ${esc(w.rv.line[w.from].rec.san)}` : "from the start"}. Drag a piece to play.`;
  const status = w.over ? `<div class="msg ${w.over.cls}"><strong>${esc(w.over.text)}</strong></div>`
    : !live ? `<div class="small">Looking back. Press ⏭ to return to the current position.</div>`
    : w.busy ? `<div class="small">Stockfish is thinking…</div>` : `<div class="small"><strong>Your move.</strong></div>`;
  panel.innerHTML = `<div class="rv-head"><button class="textbtn" data-g="wi-back" aria-label="Back to the review">‹</button><span class="star">♞</span><span>What if…</span></div>
    <div class="coachbox"><div class="face" aria-hidden="true">!!</div><div class="bubble">
      ${rated || `<div class="hd">${intro}</div>`}
      ${note ? `<div style="margin-top:6px">${note}</div>` : ""}</div></div>
    ${status}
    <div class="gsheet tall" id="sheet">${list || '<div class="mr"><span class="small">No moves yet.</span></div>'}</div>
    <div class="row small"><span>Stockfish plays ${esc(w.opp)} at about</span>
      <input id="wiElo" type="number" min="100" max="3000" step="50" value="${w.elo}" aria-label="Stockfish rating" style="width:80px;background:#1f1e1c;border:1px solid #3c3a37;color:#fff;border-radius:5px;padding:4px 6px">
      <button class="btn" data-g="wi-elo" style="padding:4px 10px">Set</button></div>
    <div class="small">${w.elo < 1320 ? "Below 1320 Stockfish has no built-in limit, so it picks from its top moves with deliberate randomness: an approximation of that level." : "Uses Stockfish's own rating limit."}</div>
    <div class="rv-foot">
      <div class="navbtns"><button class="btn" data-g="wi-first" aria-label="First move">⏮</button><button class="btn" data-g="wi-prev" aria-label="Previous move">◀</button>
        <button class="btn" data-g="wi-next" aria-label="Next move">▶</button><button class="btn" data-g="wi-last" aria-label="Current position">⏭</button></div>
      <div class="navbtns" style="grid-template-columns:1fr 1fr">
        <button class="btn" data-g="wi-undo" ${w.hist.length < 2 || w.busy ? "disabled" : ""}>↶ Take back</button>
        <button class="btn" data-g="wi-restart" ${w.busy ? "disabled" : ""}>⟲ Restart</button></div></div>`;
  const on = panel.querySelector(".gsheet .on");
  if (on) { const box = panel.querySelector(".gsheet"); box.scrollTop = Math.max(0, on.offsetTop - box.offsetTop - box.clientHeight / 2); }
  if (my && my.r) {
    const r = my.r, side = w.you ? "w" : "b", before = w.hist[mi - 1].pos.fen(), after = w.hist[mi].pos.fen();
    const facts = [`The player plays ${w.you ? "White" : "Black"}; the opponent is Stockfish playing at about ${w.elo}.`,
      `The player's move ${r.san} ${SAY[r.label]}${r.loss > 1 ? `: it lost ${r.loss}% win chance` : ""}.`,
      r.label === "best" ? `${r.san} was Stockfish's top move.${r.line ? ` Stockfish's line: ${r.line}.` : ""}` : `Instead of ${r.san}, the player's best move was ${r.best_san} (Stockfish's choice for the player, not a reply).${r.line ? ` Stockfish's line: ${r.line}.` : ""}`,
      ...(r.why || [])];
    const lines = [];
    if (r.reply && !r.ok) lines.push({ fen: after, line: r.reply, player: side, name: `Stockfish's answer to ${r.san}` });
    if (r.line) lines.push({ fen: before, line: r.line, player: side, name: "Stockfish's best line for the player" });
    let fens = [before, after];
    if (idx > mi && h.san) {
      const hr = h.r;
      facts.push(`The opponent (Stockfish) answered ${h.san}${h.label ? `, which ${SAY[h.label]}` : ""}${hr && hr.loss > 1 ? `: it gave away ${hr.loss}% win chance` : ""}.`);
      if (hr && !hr.ok) {
        facts.push(`The opponent's better move was ${hr.best_san}.`);
        if (hr.reply) facts.push(`How the player punishes ${h.san} (Stockfish's best answer for the player): ${hr.reply}.`);
        facts.push(...(hr.why || []).map(t => `About the opponent's move ${h.san}: ${t.replace(/you(r)?/g, (x, s) => s ? "their" : "them")}`));
        if (hr.reply) lines.push({ fen: w.hist[mi + 1].pos.fen(), line: hr.reply, player: side, name: `the punishment of ${h.san}` });
        fens = [w.hist[mi + 1].pos.fen(), after];
      }
      if (h.cp != null) facts.push(`Evaluation now: ${evText(h.cp)}.`);
    }
    coachSay(panel.querySelector(".bubble"), facts, null,
      { fens, lines, style: "review", cache: `wi:${w.fen}:${wiMoves(w).slice(0, idx).join(",")}:${h.label || ""}:2`, delay: 350 });
  }
}
function rateEntry(w, entry, fenBefore) {
  api("/api/drill/check", { fen: fenBefore, uci: uciOf(entry.m) })
    .then(r => { entry.r = r; entry.label = r.label; if (r.white_cp != null && entry.cp == null) entry.cp = r.white_cp; if (view === w && !w.busy) whatIfShow(w); })
    .catch(() => {});
}
function whatIfTurn(w) {
  const pos = w.hist[w.hist.length - 1].pos;
  if (!pos.moves().length) {
    const mated = pos.inCheck();
    w.over = mated ? (pos.white === w.you ? { cls: "bad", text: "Checkmate. Stockfish wins." } : { cls: "ok", text: "Checkmate. You win!" }) : { cls: "", text: "Stalemate." };
    whatIfShow(w);
    return;
  }
  if (pos.white === w.you) { whatIfShow(w); return; }
  whatIfBot(w);
}
async function whatIfBot(w) {
  w.busy = true;
  w.sel = null;
  whatIfShow(w);
  const id = run;
  let r;
  try { r = await api("/api/whatif/move", { fen: w.fen, moves: wiMoves(w), elo: w.elo }); }
  catch (e) { w.busy = false; whatIfShow(w, `<span class="lc-blunder">${esc(e.message)}</span>`); return; }
  if (id !== run || view !== w) return;
  const pos = w.hist[w.hist.length - 1].pos, m = pos.find(r.uci);
  const entry = { pos: pos.play(m), m, san: r.san, bot: true, cp: r.white_cp };
  w.hist.push(entry);
  if (r.white_cp != null) w.cp = r.white_cp;
  w.busy = false;
  rateEntry(w, entry, pos.fen());
  if (r.state === "draw") { w.over = { cls: "", text: "Draw." }; whatIfShow(w); return; }
  whatIfTurn(w);
}
async function whatIfYou(w, m) {
  if (w.busy || w.over) return;
  w.sel = null;
  const pos = w.hist[w.hist.length - 1].pos;
  const entry = { pos: pos.play(m), m, san: pos.san(m), mine: true };
  w.hist.push(entry);
  rateEntry(w, entry, pos.fen());
  const next = entry.pos;
  if (!next.moves().length) { if (next.inCheck()) entry.cp = w.cp = next.white ? -9999 : 9999; whatIfTurn(w); return; }
  whatIfBot(w);
}
function whatIfClick(b) {
  const g = b.dataset.g, w = view;
  if (!g || !g.startsWith("wi-")) return false;
  const last = w.hist.length - 1, cur = w.sel == null ? last : w.sel;
  const go = i => { w.sel = Math.max(0, Math.min(last, i)); if (w.sel === last) w.sel = null; whatIfShow(w); };
  if (g === "wi-back") { run++; board.enabled = false; board.onMove = null; view = w.rv; reviewShow(w.rv); }
  else if (g === "wi-go") go(+b.dataset.i);
  else if (g === "wi-first") go(0);
  else if (g === "wi-prev") go(cur - 1);
  else if (g === "wi-next") go(cur + 1);
  else if (g === "wi-last") go(last);
  else if (g === "wi-restart") startWhatIf(w.rv, { elo: w.elo, at: w.from });
  else if (g === "wi-elo") { w.elo = Math.max(100, Math.min(3000, +$("wiElo").value || w.elo)); whatIfShow(w); }
  else if (g === "wi-undo") {
    run++;
    w.busy = false; w.over = null; w.sel = null;
    do { w.hist.pop(); } while (w.hist.length > 1 && w.hist[w.hist.length - 1].pos.white !== w.you);
    if (w.hist[w.hist.length - 1].pos.white !== w.you) { startWhatIf(w.rv, { elo: w.elo, at: w.from }); return true; }
    const h = w.hist[w.hist.length - 1];
    if (h.cp != null) w.cp = h.cp;
    whatIfShow(w);
  }
  return true;
}
function startReport() {
  wide(true);
  board.enabled = false;
  view = { kind: "report", onClick: reportClick };
  const cc = CC();
  panel.innerHTML = `<div class="head"><div class="eyebrow">Across your reviewed games</div><h1>Report &amp; Plan</h1>
      <p>Where your rating points go, and a daily plan to reach your goal.</p></div>
    <div class="row" style="align-items:flex-end">
      <label class="field">Goal rating<input id="ccTarget" type="number" min="100" max="3000" step="50" value="${cc.target}" style="width:110px"></label>
      <label class="field">Time control<select id="ccTc">${["rapid", "blitz", "bullet", "daily"].map(t => `<option ${t === cc.tc ? "selected" : ""}>${t}</option>`).join("")}</select></label>
      <button class="btn main" data-g="plan">Update plan</button><span class="grow"></span>
      <button class="btn" data-g="analyse20">Review my last 20 games</button></div>
    <div id="anaProg">${progressHtml()}</div>
    <div id="report"><div class="msg">Building your report…</div></div>`;
  loadReport();
  pollStatus();
}
const REPORT_LS = "dx.report";
function reportKey() { const cc = CC(); return `${String(cc.user).toLowerCase()}|${cc.target}|${cc.tc}`; }
async function loadReport() {
  const cc = CC();
  let shown = null;
  try {
    const c = JSON.parse(localStorage.getItem(REPORT_LS) || "null");
    if (c && c.key === reportKey()) { shown = JSON.stringify(c.rep); if (view.kind === "report") paintReport(c.rep); }
  } catch (e) {}
  try {
    if (!G.games || G.user !== cc.user.toLowerCase()) {
      const d = await api("/api/games", { user: cc.user, limit: 60 });
      G.games = d.games; G.ratings = d.ratings; G.user = d.user;
    }
    const current = (G.ratings[cc.tc] || {}).now || null;
    const rep = await api("/api/report", { user: cc.user, target: cc.target, current });
    delete rep.saved;
    try { localStorage.setItem(REPORT_LS, JSON.stringify({ key: reportKey(), rep })); } catch (e) {}
    if (view.kind === "report" && JSON.stringify(rep) !== shown) paintReport(rep);
  } catch (e) { if (!shown && $("report")) $("report").innerHTML = `<div class="msg bad">${esc(e.message)}</div>`; }
}
function today() { const d = new Date(); return `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`; }
function daily() {
  if (!store.daily || store.daily.date !== today()) store.daily = { date: today(), done: {} };
  return store.daily;
}
function paintReport(rep) {
  const el = $("report"), cc = CC();
  if (!el) return;
  if (!rep.games) {
    el.innerHTML = `<div class="msg">No reviewed games yet. Review some first: the report needs at least a few, and gets better with 20 or more.</div>`;
    return;
  }
  const cur = (G.ratings[cc.tc] || {}).now;
  const few = rep.games < 10 ? `<div class="msg">Based on ${rep.games} game${rep.games > 1 ? "s" : ""}. With 20 or more the numbers settle down.</div>` : "";
  const tiles = `<div class="tiles">
    <div class="tile"><span>chess.com ${esc(cc.tc)}</span><b>${cur ?? "–"}</b><span>your rating now</span></div>
    <div class="tile"><span>Rating from your moves</span><b>≈ ${rep.est_rating}</b><span>rough estimate, ${rep.games} games</span></div>
    <div class="tile"><span>Accuracy</span><b>${pc1(rep.accuracy)}</b><span>avg. centipawn loss ${rep.acpl}</span></div>
    <div class="tile"><span>Record</span><b>${rep.record.win}–${rep.record.draw}–${rep.record.loss}</b><span>win · draw · loss</span></div>
    <div class="tile"><span>Per game</span><b>${rep.per_game.blunder}</b><span>blunders, ${rep.per_game.mistake} mistakes</span></div></div>`;
  const p = rep.plan, d = daily();
  const plan = p ? `<div class="card"><h3>Plan: ${p.current ?? "?"} → ${p.target}</h3>
      <div>${p.gap > 0 ? `${p.gap} points to go.` : ""} ${esc(p.verdict)} ${p.reachable > 0 ? `Fixing all of the leaks below together is worth about <b>+${p.reachable}</b> (they overlap, so their numbers don't simply add up).` : ""}</div>
      <div class="small">Today's plan, about ${p.daily.reduce((a, s) => a + (s.minutes || 0), 0)} minutes:</div>
      <ul class="checks">${p.daily.map(s => `<li><span class="${d.done[s.kind] ? "ok" : "no"}" style="color:${d.done[s.kind] ? "" : "var(--muted)"}">${d.done[s.kind] ? "✓" : "○"}</span>
        <span class="grow"><b>${esc(s.title)}</b> · ${s.minutes} min${s.points > 0 ? ` · worth ≈ +${s.points}` : ""}<div class="small">${esc(s.text)}${s.available != null ? ` ${s.available} position${s.available === 1 ? "" : "s"} from your games.` : ""}</div></span>
        <button class="btn" data-g="drill" data-kind="${s.kind}">Start</button></li>`).join("")}</ul></div>` : "";
  const brief = `<div class="card"><h3>Coach's summary</h3>${rep.brief.map(t => `<div>${esc(t)}</div>`).join("")}</div>`;
  const maxPts = Math.max(1, ...rep.areas.map(a => a.points));
  const areas = `<div class="areas">${rep.areas.map(a => `<div class="area"><h3>${esc(a.title)}</h3>
      <div class="pts">${a.points > 0 ? `≈ +${a.points}` : "0"}<span class="small"> rating pts</span></div>
      <div class="bar" title="Share of the biggest leak"><i style="width:${Math.round(100 * Math.max(0, a.points) / maxPts)}%"></i></div>
      <div class="small">Score ${a.score}/100 · ${a.count} move${a.count === 1 ? "" : "s"} (${a.per_game} per game)</div>
      <div class="small">${esc(a.about)}</div></div>`).join("")}</div>`;
  const phases = `<div class="card"><h3>By phase</h3><table class="tbl"><thead><tr><th></th><th class="num">Accuracy</th><th class="num">Avg. loss</th><th class="num">≈ rating</th></tr></thead><tbody>
    ${["opening", "middlegame", "endgame"].filter(k => rep.phases[k]).map(k => `<tr><td>${k[0].toUpperCase() + k.slice(1)}</td><td class="num">${pc1(rep.phases[k].accuracy)}</td><td class="num">${rep.phases[k].acpl}</td><td class="num"><b>${rep.phases[k].rating}</b></td></tr>`).join("")}</tbody></table></div>`;
  const openings = `<div class="card"><h3>Openings</h3><table class="tbl"><thead><tr><th>Opening</th><th></th><th class="num">Games</th><th class="num">Score</th><th class="num">Opening acc.</th><th class="num">Book moves</th><th></th></tr></thead><tbody>
    ${rep.openings.map(o => { const les = lessonFor(o.name); return `<tr><td>${esc(o.name)}</td><td><span class="cdot ${o.color}"></span></td><td class="num">${o.games}</td><td class="num">${o.score}%</td><td class="num">${pc1(o.accuracy)}</td><td class="num">${o.book}</td>
      <td>${les ? `<button class="btn" data-g="lesson" data-id="${les.id}">Study ${esc(les.name)}</button>` : ""}</td></tr>`; }).join("")}</tbody></table></div>`;
  el.innerHTML = `${few}${tiles}${plan}${brief}<h3 style="margin:6px 0 0">Where your points go</h3>${areas}
    <div class="split">${phases}${trendChart()}</div>${openings}
    <p class="foot">Rating effects are estimates: each area's moves are replaced by a typical move of yours, and the change in average centipawn loss is turned into rating with one fixed curve. Use them to compare areas, not as promises.</p>`;
  bindTrend();
}
function lessonFor(name) {
  if (!name || typeof OP === "undefined") return null;
  const norm = s => s.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/defense/g, "defence").replace(/['’]/g, "").replace(/-/g, " ");
  const n = norm(name);
  return OP.find(o => norm(o.name).split(" ").filter(w => w.length > 2).every(w => n.includes(w))) || null;
}
function trendChart() {
  const cc = CC();
  const gs = (G.games || []).filter(g => g.time_class === cc.tc && g.you_elo).sort((a, b) => a.end - b.end);
  if (gs.length < 2) return `<div class="card"><h3>chess.com ${esc(cc.tc)} rating</h3><div class="small">Not enough ${esc(cc.tc)} games.</div></div>`;
  const W = 520, H = 160, P = 30;
  const lo = Math.min(...gs.map(g => g.you_elo)), hi = Math.max(...gs.map(g => g.you_elo));
  const span = Math.max(20, hi - lo);
  const x = i => P + (i / (gs.length - 1)) * (W - P - 8), y = e => 10 + (1 - (e - lo) / span) * (H - 30);
  const d = gs.map((g, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(g.you_elo).toFixed(1)}`).join(" ");
  G.trend = { gs, x, y, W };
  return `<div class="card"><h3>chess.com ${esc(cc.tc)} rating, last ${gs.length} games</h3>
    <div class="chart" id="trend"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Rating after each game">
      <line x1="${P}" x2="${W}" y1="${y(hi)}" y2="${y(hi)}" stroke="var(--line)"/><line x1="${P}" x2="${W}" y1="${y(lo)}" y2="${y(lo)}" stroke="var(--line)"/>
      <text x="${P - 4}" y="${y(hi) + 4}" text-anchor="end" font-size="11" fill="var(--muted)">${hi}</text><text x="${P - 4}" y="${y(lo) + 4}" text-anchor="end" font-size="11" fill="var(--muted)">${lo}</text>
      <path d="${d}" fill="none" stroke="var(--ink)" stroke-width="2" stroke-linejoin="round"/>
      <line id="trX" y1="0" y2="${H - 16}" stroke="var(--muted)" stroke-dasharray="3 3" visibility="hidden"/>
      <circle id="trDot" r="5" fill="var(--ink)" stroke="var(--panel)" stroke-width="2" visibility="hidden"/>
    </svg><div class="tip" id="trTip" hidden></div></div></div>`;
}
function bindTrend() {
  const box = $("trend");
  if (!box || !G.trend) return;
  const { gs, x, y, W } = G.trend, svg = box.querySelector("svg");
  box.addEventListener("pointermove", e => {
    const b = svg.getBoundingClientRect(), sx = (e.clientX - b.left) / b.width * W;
    let i = 0, best = Infinity;
    gs.forEach((g, k) => { const dd = Math.abs(x(k) - sx); if (dd < best) { best = dd; i = k; } });
    const g = gs[i];
    $("trX").setAttribute("x1", x(i)); $("trX").setAttribute("x2", x(i)); $("trX").setAttribute("visibility", "visible");
    $("trDot").setAttribute("cx", x(i)); $("trDot").setAttribute("cy", y(g.you_elo)); $("trDot").setAttribute("visibility", "visible");
    const tip = $("trTip"); tip.hidden = false;
    tip.style.left = (x(i) / W * b.width) + "px"; tip.style.top = (y(g.you_elo) / (svg.viewBox.baseVal.height) * b.height) + "px";
    tip.textContent = `${dateOf(g.end)} · ${g.you_elo} · ${g.outcome} vs ${g.opp}`;
  });
  box.addEventListener("pointerleave", () => { $("trTip").hidden = true; $("trX").setAttribute("visibility", "hidden"); $("trDot").setAttribute("visibility", "hidden"); });
}
function reportClick(b) {
  const g = b.dataset.g, cc = CC();
  if (!g) return false;
  if (g === "plan") {
    cc.target = Math.max(100, Math.min(3000, +$("ccTarget").value || cc.target));
    cc.tc = $("ccTc").value; save();
    $("report").innerHTML = `<div class="msg">Updating…</div>`;
    loadReport();
  } else if (g === "analyse20") {
    const run20 = () => liveBatch((G.games || []).filter(x => !x.review && x.time_class === cc.tc).slice(0, 20).map(x => x.id), "report");
    if (G.games) run20(); else loadReport().then(run20);
  } else if (g === "drill") {
    const k = b.dataset.kind;
    if (k === "openings") { setMode("openings"); return true; }
    cc.drillKind = k; save(); setMode("drills");
  } else if (g === "lesson") { store.openingId = b.dataset.id; save(); setMode("openings"); }
  else return false;
  return true;
}
const DRILL_KINDS = {
  fix: ["Fix your blunders", "Your own mistakes and blunders. Find a move that holds. Solve them all to finish a round; three rounds lock them in."],
  trap: ["Spot the trap", "Two moves: the one you played and the one Stockfish wanted. Which is safe?"],
  chances: ["Missed chances", "Positions where only one move worked, or where your opponent had just slipped. Find it."],
  finish: ["Finish it", `You were winning here and did not win. Play it out against ${engName()} and win it this time.`],
};
const drillId = d => `${d.game}/${d.ply}/${d.kind}`;
function dstore() { return store.drill || (store.drill = { solved: {}, round: { fix: 1 } }); }
async function startDrills() {
  wide(false);
  const cc = CC(), kind = DRILL_KINDS[cc.drillKind] ? cc.drillKind : "fix";
  const v = { kind: "drills", dk: kind, onClick: drillsClick };
  view = v;
  board.enabled = false;
  if (!G.drills) {
    panel.innerHTML = `<div class="msg">Collecting positions from your reviewed games…</div>`;
    try { G.drills = (await api("/api/drills", { user: cc.user })).drills; }
    catch (e) { panel.innerHTML = `<div class="msg bad">${esc(e.message)}</div>`; return; }
    if (view !== v) return;
  }
  nextDrill(v);
}
function poolOf(kind) { return (G.drills || []).filter(d => d.kind === kind); }
function nextDrill(v) {
  run++;
  const ds = dstore(), pool = poolOf(v.dk);
  v.d = null; v.result = null; v.tries = 0; v.hint = 0; v.msg = "";
  if (G.pick) {
    v.d = pool.find(d => d.game === G.pick.game && d.ply === G.pick.ply) || null;
    G.pick = null;
  }
  if (!v.d && pool.length) {
    const round = ds.round[v.dk] || 1;
    const solvedIn = d => (ds.solved[drillId(d)] || 0) >= round;
    let open = pool.filter(d => !solvedIn(d) && drillId(d) !== ds.last);
    if (!open.length && pool.every(solvedIn)) {
      ds.round[v.dk] = round + 1; save();
      v.msg = `<div class="msg ok"><strong>Round ${round} done.</strong> Starting round ${round + 1} with the same positions${round + 1 > 3 ? "" : ": they should get faster"}.</div>`;
      open = pool.slice();
    }
    if (!open.length) open = pool;
    v.d = open[0];
  }
  if (v.d) { ds.last = drillId(v.d); save(); }
  drillSetup(v);
}
function drillHeader(v) {
  const ds = dstore(), pool = poolOf(v.dk), round = ds.round[v.dk] || 1;
  const done = pool.filter(d => (ds.solved[drillId(d)] || 0) >= round).length;
  const tabs = Object.entries(DRILL_KINDS).map(([k, [t]]) => `<button class="chip ${k === v.dk ? "on" : ""}" data-g="kind" data-k="${k}">${t} (${poolOf(k).length})</button>`).join("");
  return `<div class="tabs">${tabs}</div>
    <div class="head"><div class="eyebrow">${DRILL_KINDS[v.dk][0]} · round ${round} · ${done}/${pool.length} solved</div></div>
    <div class="progress"><i style="width:${pool.length ? Math.round(100 * done / pool.length) : 0}%"></i></div>${v.msg || ""}`;
}
function drillSetup(v) {
  const d = v.d;
  if (!d) {
    board.set(new Pos(), { last: null });
    panel.innerHTML = `${drillHeader(v)}<div class="msg">No positions of this kind yet. Review more games in <button class="textbtn" data-mode="games">My Games</button>.</div>`;
    return;
  }
  v.pos = new Pos(d.fen);
  v.at = v.pos;
  v.you = v.pos.white;
  v.moves = [];
  board.flip(v.you);
  players({ name: v.dk === "finish" ? (engName() === "Stockfish" ? "Stockfish" : "Double Exclam model") : d.opp, white: !v.you, extra: v.dk === "finish" ? "plays the other side" : "your opponent" },
          { name: CC().user, white: v.you });
  board.set(v.pos, { last: null, arrows: [] });
  if (v.dk === "trap") {
    const opts = [{ uci: d.played, san: d.played_san, safe: false }, { uci: d.best, san: d.best_san, safe: true }];
    if (Math.random() < .5) opts.reverse();
    v.opts = opts;
  } else {
    board.enabled = true;
    board.onMove = m => v.dk === "finish" ? finishMove(v, m) : drillMove(v, m);
  }
  drillRender(v);
}
function drillRender(v) {
  const d = v.d, side = v.you ? "White" : "Black";
  const where = `From your game against ${esc(d.opp)}, move ${Math.floor(d.ply / 2) + 1}. You are ${side}.`;
  let body = "";
  if (v.dk === "fix") body = `<h1>Find a better move</h1><p>${where} In the game you played <b class="mono">${esc(d.played_san)}</b>, a ${LABEL[d.label][1].toLowerCase()}.</p>`;
  else if (v.dk === "chances") body = `<h1>${d.label === "miss" ? "Punish the mistake" : "Find the only move"}</h1><p>${where} ${d.label === "miss" ? "Your opponent's last move was an error." : "One move keeps your position; the rest lose a lot."}</p>`;
  else if (v.dk === "trap") body = `<h1>Which move is safe?</h1><p>${where} One of these is the move you played in the game.</p>
    <div class="choice">${v.opts.map((o, i) => `<button class="btn" data-g="pick" data-i="${i}" ${v.result ? "disabled" : ""}>${esc(o.san)}</button>`).join("")}</div>`;
  else body = `<h1>Win this position</h1><p>${where} Stockfish gave you ${pc1(d.wp)}% here. In the game you played <b class="mono">${esc(d.played_san)}</b> and the win slipped away. The model plays the other side.</p>`;
  const res = v.result ? `<div class="msg ${v.result.cls}">${v.result.html}</div>` : "";
  const ctl = v.result && v.result.final
    ? `<button class="btn main" data-g="next">Next position →</button>${v.dk !== "trap" ? `<button class="btn" data-g="retry">Try again</button>` : ""}`
    : v.dk === "trap" ? "" : v.dk === "finish" ? `<button class="btn" data-g="retry">Restart</button><button class="btn" data-g="giveup">Give up</button>`
    : `<button class="btn" data-g="hint">Hint</button><button class="btn" data-g="answer">Show the answer</button><button class="btn" data-g="next">Skip</button>`;
  panel.innerHTML = `${drillHeader(v)}<div class="head">${body}</div>${res}<div class="row">${ctl}</div>
    ${v.result && v.result.final && d.game ? `<div><button class="textbtn" data-g="game">Open this game's review</button></div>` : ""}`;
}
function solved(v, ok) {
  const ds = dstore(), id = drillId(v.d);
  if (ok) ds.solved[id] = Math.max(ds.solved[id] || 0, ds.round[v.dk] || 1);
  const dd = daily(); dd.done[v.dk] = true;
  save();
}
async function drillMove(v, m) {
  board.enabled = false;
  const uci = uciOf(m), after = v.pos.play(m);
  board.set(after, { last: [m.from, m.to] });
  v.tries++;
  let r;
  try { r = await api("/api/drill/check", { fen: v.d.fen, uci }); }
  catch (e) { v.result = { cls: "bad", html: esc(e.message) }; board.enabled = true; drillRender(v); return; }
  if (view !== v) return;
  if (r.ok) {
    const first = v.tries === 1 && !v.hint;
    solved(v, first);
    const why = (v.d.why || []).length ? `<div class="small" style="margin-top:6px">Why <b>${esc(v.d.played_san)}</b> was bad: ${v.d.why.map(esc).join(" ")}</div>` : "";
    v.result = { final: true, cls: "ok", html: `<strong>${esc(r.san)}</strong> ${lbl(r.label)} works${first ? "" : " (not first try, so it stays in this round)"}. Stockfish: <span class="mono">${esc(r.line)}</span>${why}` };
    board.set(after, { last: [m.from, m.to], arrows: [[m.from, m.to, "g"]], badge: { s: m.to, kind: r.label, text: LABEL[r.label][0] } });
  } else {
    const same = uci === v.d.played;
    v.result = { cls: "bad", html: `<strong>${esc(r.san)}</strong> ${lbl(r.label)} ${same ? "is the move from your game." : `gives away ${r.loss}% win chance.`} Try again.` };
    board.set(after, { last: [m.from, m.to], badge: { s: m.to, kind: r.label, text: LABEL[r.label][0] } });
    later(() => { board.set(v.pos, { last: null }); board.enabled = true; }, 1100);
  }
  drillRender(v);
}
function showAnswer(v) {
  run++;
  board.enabled = false;
  const d = v.d, b = d.best;
  solved(v, false);
  board.set(v.pos, { last: null, arrows: [[sqOf(b.slice(0, 2)), sqOf(b.slice(2, 4)), "g"], [sqOf(d.played.slice(0, 2)), sqOf(d.played.slice(2, 4)), "r"]] });
  v.result = { final: true, cls: "", html: `The move was <strong class="mono">${esc(d.best_san)}</strong> (green). Stockfish: <span class="mono">${esc(d.line)}</span>.
    ${(d.why || []).length ? `<div class="small" style="margin-top:6px">Your game move ${esc(d.played_san)} (red): ${d.why.map(esc).join(" ")}</div>` : ""}` };
  drillRender(v);
}
function pickTrap(v, i) {
  const o = v.opts[i], d = v.d;
  solved(v, o.safe);
  const arrows = [[sqOf(d.best.slice(0, 2)), sqOf(d.best.slice(2, 4)), "g"], [sqOf(d.played.slice(0, 2)), sqOf(d.played.slice(2, 4)), "r"]];
  board.set(v.pos, { last: null, arrows });
  v.result = { final: true, cls: o.safe ? "ok" : "bad", html: `${o.safe ? `<strong>Right.</strong> ${esc(d.best_san)} is safe.` : `<strong>That's the trap.</strong> ${esc(d.played_san)} is the move from your game.`}
    <div class="small" style="margin-top:6px">${(d.why || []).length ? `<b>${esc(d.played_san)}</b>: ` + d.why.map(esc).join(" ") : `Stockfish prefers ${esc(d.best_san)}: ${esc(d.line)}.`}</div>` };
  drillRender(v);
}
async function finishMove(v, m) {
  board.enabled = false;
  const at = v.at || v.pos, uci = uciOf(m), mine = at.find(uci) || m;
  v.moves.push(uci);
  const after = at.play(mine);
  v.at = after;
  board.set(after, { last: [m.from, m.to] });
  if (!after.moves().length) { finishEnd(v, after.inCheck() ? "win" : "draw"); return; }
  v.result = { cls: "", html: `${engName(true)} is thinking…` };
  drillRender(v);
  let r;
  try { r = await api("/api/move", { moves: v.moves, fen: v.d.fen, level: 2, secret: true }); }
  catch (e) { v.result = { cls: "bad", html: esc(e.message) }; drillRender(v); return; }
  if (view !== v) return;
  const mm = after.find(r.uci);
  v.moves.push(r.uci);
  const next = after.play(mm);
  v.at = next;
  board.set(next, { last: [mm.from, mm.to] });
  const yours = v.you ? r.white : 100 - r.white;
  if (r.state === "checkmate") { finishEnd(v, "loss"); return; }
  if (r.state) { finishEnd(v, "draw"); return; }
  v.result = { cls: yours >= 60 ? "ok" : yours < 40 ? "bad" : "", html: `${engName(true)} played <b class="mono">${esc(r.san)}</b>. It gives you ${pc1(yours)}%.` };
  board.enabled = true;
  drillRender(v);
}
function finishEnd(v, how) {
  solved(v, how === "win");
  v.result = { final: true, cls: how === "win" ? "ok" : "bad", html: how === "win" ? "<strong>Checkmate. You converted it.</strong>" : how === "draw" ? "<strong>Drawn.</strong> A win was there; try again."
    : how === "giveup" ? "Stopped. The win is still there for next time." : "<strong>You were mated.</strong> Try again." };
  drillRender(v);
}
function drillsClick(b) {
  const g = b.dataset.g, v = view;
  if (!g) return false;
  if (g === "kind") { CC().drillKind = b.dataset.k; save(); v.dk = b.dataset.k; v.msg = ""; nextDrill(v); }
  else if (g === "next") nextDrill(v);
  else if (g === "retry") { run++; v.result = null; v.tries = 0; drillSetup(v); }
  else if (g === "hint") { v.hint++; board.hint(sqOf(v.d.best.slice(0, 2))); v.result = { cls: "", html: "Look at the highlighted piece." }; drillRender(v); }
  else if (g === "answer") showAnswer(v);
  else if (g === "giveup") { run++; board.enabled = false; finishEnd(v, "giveup"); }
  else if (g === "pick") pickTrap(v, +b.dataset.i);
  else if (g === "game") { CC().lastReview = v.d.game; save(); setMode("review"); }
  else return false;
  return true;
}
MODES.games = startGames;
MODES.review = startReview;
MODES.report = startReport;
MODES.drills = startDrills;
