"use strict";
const AN = () => store.an || (store.an = { multipv: 3, deep: false, start: null, moves: [], cur: 0 });
const AN_CACHE = new Map();
const AN_TAB = Math.random().toString(36).slice(2);
function startAnalysis() {
  run++;
  const a = AN();
  const v = { kind: "analysis", onClick: anClick, line: null, cur: 0, res: null, err: "", msg: "" };
  view = v;
  v.step = d => anGo(v, v.cur + d);
  v.goTo = i => anGo(v, i);
  if (!anBuild(v, a.start, a.moves)) anBuild(v, null, []);
  v.cur = Math.max(0, Math.min(a.cur || 0, v.line.length - 1));
  anShow(v);
}
function anBuild(v, start, ucis) {
  try {
    let pos = start ? new Pos(start) : new Pos();
    const line = [{ pos }];
    for (const u of ucis || []) {
      const m = pos.find(u);
      if (!m) break;
      const after = pos.play(m);
      line.push({ pos: after, m, san: pos.san(m) });
      pos = after;
    }
    v.line = line;
    v.start = start || null;
    return true;
  } catch (e) { return false; }
}
function anSave(v) {
  const a = AN();
  a.start = v.start;
  a.moves = v.line.slice(1).map(x => uciOf(x.m));
  a.cur = v.cur;
  save();
}
function anGo(v, i) {
  if (v.edit) return;
  i = Math.max(0, Math.min(v.line.length - 1, i));
  if (i === v.cur) return;
  v.cur = i;
  anSave(v);
  anShow(v);
}
function anMove(v, m) {
  const here = v.line[v.cur].pos, uci = uciOf(m), next = v.line[v.cur + 1];
  if (next && uciOf(next.m) === uci) { anGo(v, v.cur + 1); return; }
  const mv = here.find(uci) || m;
  v.line = v.line.slice(0, v.cur + 1).concat({ pos: here.play(mv), m: mv, san: here.san(mv) });
  v.cur++;
  anSave(v);
  anShow(v);
}
function anPlayLine(v, ucis) {
  for (const u of ucis) {
    const here = v.line[v.cur].pos, m = here.find(u);
    if (!m) break;
    const next = v.line[v.cur + 1];
    if (!(next && uciOf(next.m) === u)) v.line = v.line.slice(0, v.cur + 1).concat({ pos: here.play(m), m, san: here.san(m) });
    v.cur++;
  }
  anSave(v);
  anShow(v);
}
function anKey(fen) { const a = AN(); return `${fen}|${a.multipv}|${a.deep ? 1 : 0}`; }
async function anEval(v) {
  const pos = v.line[v.cur].pos, fen = pos.fen(), key = anKey(fen);
  if (AN_CACHE.has(key)) { v.res = AN_CACHE.get(key); v.err = ""; anPaint(v); return; }
  v.res = null; v.err = "";
  const id = ++anEval.n;
  await new Promise(r => setTimeout(r, 180));
  if (id !== anEval.n || view !== v) return;
  try {
    const a = AN(), r = await api("/api/analysis", { fen, multipv: a.multipv, deep: a.deep, tab: AN_TAB });
    if (r.stale) return;
    AN_CACHE.set(key, r);
    if (AN_CACHE.size > 400) AN_CACHE.delete(AN_CACHE.keys().next().value);
    if (id !== anEval.n || view !== v || v.line[v.cur].pos.fen() !== fen) return;
    v.res = r;
  } catch (e) {
    if (id !== anEval.n || view !== v) return;
    v.err = e.message;
  }
  anPaint(v);
}
anEval.n = 0;
function anScore(l) {
  if (l.mate != null) return (l.mate > 0 ? "#" : "#-") + Math.abs(l.mate);
  const cp = l.white_cp;
  return (cp >= 0 ? "+" : "−") + (Math.abs(cp) / 100).toFixed(2);
}
function anLineSans(pos, l, limit = 12) {
  let n = pos.full, white = pos.white, out = "";
  l.san.slice(0, limit).forEach((s, k) => {
    if (white) out += `<span class="n">${n}.</span>`;
    else if (k === 0) out += `<span class="n">${n}…</span>`;
    out += `<button data-g="an-pvm" data-k="${k}">${esc(s)}</button>`;
    if (!white) n++;
    white = !white;
  });
  return out;
}
function anShow(v) {
  const h = v.line[v.cur];
  v.res = null;
  board.set(h.pos, { last: h.m ? [h.m.from, h.m.to] : null, arrows: [] });
  board.enabled = h.pos.moves().length > 0;
  board.onMove = m => anMove(v, m);
  players(null, null);
  anPaint(v);
  anEval(v);
}
function anArrows(v) {
  const r = v.res;
  if (!r || !r.lines || !r.lines.length) return [];
  return r.lines.slice(0, 2).map((l, i) => {
    const u = l.uci[0];
    return [sqOf(u.slice(0, 2)), sqOf(u.slice(2, 4)), i === 0 ? "g" : "b"];
  });
}
function anPaint(v) {
  const a = AN(), h = v.line[v.cur], r = v.res, pos = h.pos;
  board.arrowsList = anArrows(v);
  board.paint();
  evalSide(r ? r.white_cp : (evalSide.last != null ? evalSide.last : 0));
  const over = !pos.moves().length ? (pos.inCheck() ? `Checkmate: ${pos.white ? "Black" : "White"} wins.` : "Stalemate.") : "";
  const head = over ? `<div class="hd">${over}</div>`
    : r ? `<div class="an-top"><b class="an-big">${r.lines && r.lines[0] ? anScore(r.lines[0]) : "0.00"}</b>
          <span class="small">Stockfish${r.depth ? ` · depth ${r.depth}` : ""} · ${pos.white ? "White" : "Black"} to move</span></div>`
    : v.err ? `<div class="msg bad">${esc(v.err)}</div>`
    : `<div class="an-top"><b class="an-big an-wait">…</b><span class="small">Stockfish is thinking · ${pos.white ? "White" : "Black"} to move</span></div>`;
  const lines = r && r.lines ? r.lines.map((l, i) => `<div class="an-line" data-i="${i}"><button class="an-ev ${l.white_cp >= 0 ? "w" : "b"}" data-g="an-pv" data-i="${i}" title="Play this move">${anScore(l)}</button>
      <div class="an-sans mono" data-i="${i}">${anLineSans(pos, l)}</div></div>`).join("") : "";
  const pick = (k, label) => `<button class="chip ${a.multipv === k ? "on" : ""}" data-g="an-mpv" data-k="${k}">${label}</button>`;
  panel.innerHTML = `<div class="rv-head"><span class="star">✦</span><span>Analysis</span></div>
    ${head}
    <div class="an-lines">${lines}</div>
    <div class="row an-opts"><span class="small">Lines</span>${pick(1, "1")}${pick(3, "3")}${pick(5, "5")}
      <label class="small an-deep"><input type="checkbox" id="anDeep" ${a.deep ? "checked" : ""}> Deeper</label></div>
    ${v.line.length > 1 ? sheetHtml(v.line, v.cur) : `<div class="small">Make a move on the board, or paste a game below.</div>`}
    <details class="an-load" ${v.msg ? "open" : ""}><summary>Load a PGN or FEN · copy this position</summary>
      <textarea id="anText" rows="4" spellcheck="false" placeholder="Paste a PGN (from chess.com, Lichess…) or a FEN"></textarea>
      <div class="row"><button class="btn main" data-g="an-load">Load</button><button class="btn" data-g="an-fen">Copy FEN</button><button class="btn" data-g="an-pgn">Copy PGN</button>${v.line.length > 2 ? `<button class="btn" data-g="an-review">Full review</button>` : ""}</div>
      ${v.msg ? `<div class="small" role="status">${esc(v.msg)}</div>` : ""}</details>
    <div class="rv-foot"><div class="navbtns"><button class="btn" data-g="an-first" aria-label="Start">⏮</button><button class="btn" data-g="an-prev" aria-label="Previous move">◀</button>
      <button class="btn" data-g="an-next" aria-label="Next move">▶</button><button class="btn" data-g="an-last" aria-label="End">⏭</button></div>
      <div class="navbtns" style="grid-template-columns:1fr 1fr"><button class="btn" data-g="an-new">New board</button><button class="btn" data-g="an-flip">Flip board</button></div>
      <button class="btn" data-g="an-setup">Set up a position</button></div>`;
  scrollSheet(panel);
  const d = $("anDeep");
  if (d) d.addEventListener("change", () => { AN().deep = d.checked; save(); anEval(v); anPaint(v); });
}
const FEN_RE = /^\s*([pnbrqkPNBRQK1-8]+\/){7}[pnbrqkPNBRQK1-8]+\s+[wb]\b/;
function anParse(text) {
  text = String(text || "").trim();
  if (!text) throw new Error("Paste a PGN or a FEN first.");
  if (FEN_RE.test(text)) {
    const parts = text.split(/\s+/);
    while (parts.length < 6) parts.push(["w", "-", "-", "0", "1"][parts.length - 1]);
    const fen = parts.slice(0, 6).join(" "), pos = new Pos(fen);
    if (pos.king(true) < 0 || pos.king(false) < 0) throw new Error("That FEN has no king for one side.");
    return { start: fen, moves: [] };
  }
  const tag = text.match(/\[FEN\s+"([^"]+)"\]/i);
  let body = text.replace(/\[[^\]]*\]/g, " ").replace(/\{[^}]*\}/g, " ").replace(/;[^\n]*/g, " ");
  for (let k = 0; k < 20 && /\([^()]*\)/.test(body); k++) body = body.replace(/\([^()]*\)/g, " ");
  const toks = body.replace(/\$\d+/g, " ").split(/\s+/)
    .map(t => t.replace(/^\d+\.+/, "").replace(/[!?]+$/, "").replace(/[+#]+$/, ""))
    .filter(t => t && !/^(1-0|0-1|1\/2-1\/2|\*)$/.test(t) && !/^\d+\.*$/.test(t));
  let pos = tag ? new Pos(tag[1]) : new Pos();
  const moves = [];
  for (const t of toks) {
    const m = pos.fromSan(t.replace(/^0-0-0$/, "O-O-O").replace(/^0-0$/, "O-O"));
    if (!m) { if (!moves.length) throw new Error(`"${t}" is not a legal move here.`); break; }
    moves.push(uciOf(m));
    pos = pos.play(m);
  }
  if (!moves.length) throw new Error("No moves found in that text.");
  return { start: tag ? tag[1] : null, moves };
}
function anPgn(v) {
  let out = v.start ? `[SetUp "1"]\n[FEN "${v.start}"]\n\n` : "", s = v.line[0].pos, n = s.full, white = s.white;
  v.line.slice(1).forEach((x, k) => {
    if (white) out += `${n}. `;
    else if (k === 0) out += `${n}... `;
    out += x.san + " ";
    if (!white) n++;
    white = !white;
  });
  return out.trim() + " *";
}
async function anCopy(v, text, what) {
  try { await navigator.clipboard.writeText(text); v.msg = `${what} copied.`; }
  catch (e) { const t = $("anText"); if (t) t.value = text; v.msg = `Your browser blocked the clipboard: the ${what} is in the box above.`; }
  anPaint(v);
}
function anClick(b) {
  const g = b.dataset.g, v = view;
  if (v.edit) return anEditClick(b);
  if (!g || !g.startsWith("an-")) return false;
  if (g === "an-setup") { anEditStart(v); return true; }
  if (g === "an-prev") anGo(v, v.cur - 1);
  else if (g === "an-next") anGo(v, v.cur + 1);
  else if (g === "an-first") anGo(v, 0);
  else if (g === "an-last") anGo(v, v.line.length - 1);
  else if (g === "an-flip") $("flip").click();
  else if (g === "an-new") { anBuild(v, null, []); v.cur = 0; v.msg = ""; anSave(v); anShow(v); }
  else if (g === "an-mpv") { AN().multipv = +b.dataset.k; save(); anEval(v); anPaint(v); }
  else if (g === "an-pv" || g === "an-pvm") {
    const i = +(b.dataset.i != null ? b.dataset.i : b.closest(".an-sans").dataset.i), l = v.res && v.res.lines[i];
    if (l) anPlayLine(v, l.uci.slice(0, g === "an-pv" ? 1 : +b.dataset.k + 1));
  }
  else if (g === "an-load") {
    try {
      const p = anParse($("anText").value);
      anBuild(v, p.start, p.moves);
      v.cur = p.moves.length ? 0 : 0;
      v.msg = p.moves.length ? `Loaded ${p.moves.length} moves. Use ▶ or the arrow keys to step through.` : "Position loaded.";
      anSave(v);
      anShow(v);
    } catch (e) { v.msg = e.message; anPaint(v); }
  }
  else if (g === "an-fen") anCopy(v, v.line[v.cur].pos.fen(), "FEN");
  else if (g === "an-review") {
    b.disabled = true;
    reviewPgn(anPgn(v), "w", t => { v.msg = t; const s = panel.querySelector(".an-load [role=status]"); if (s) s.textContent = t; else anPaint(v); })
      .then(id => { if (view === v) openReview(id); })
      .catch(e => { v.msg = e.message; if (view === v) anPaint(v); });
  }
  else if (g === "an-pgn") anCopy(v, anPgn(v), "PGN");
  else return false;
  return true;
}
const ED_PIECES = ["K", "Q", "R", "B", "N", "P", "k", "q", "r", "b", "n", "p"];
function edPos(pos) {
  const p = pos.clone();
  p.inCheck = () => false;
  return p;
}
function anEditStart(v) {
  run++;
  const cur = v.line[v.cur].pos;
  v.edit = { pos: edPos(cur), tool: "P", white: cur.white, castle: cur.castle, err: "" };
  anEditShow(v);
}
function anEditShow(v) {
  const e = v.edit;
  board.set(e.pos, { last: null, arrows: [] });
  board.enabled = false;
  board.onMove = null;
  evalSide(null);
  const tool = (t, inner, label) => `<button class="ed-tool ${e.tool === t ? "on" : ""}" data-g="ed-tool" data-t="${t}" aria-label="${label}" title="${label}">${inner}</button>`;
  const names = { k: "king", q: "queen", r: "rook", b: "bishop", n: "knight", p: "pawn" };
  const row = w => ED_PIECES.filter(p => isWhite(p) === w).map(p => tool(p, pieceSvg(p), `${w ? "White" : "Black"} ${names[p.toLowerCase()]}`)).join("");
  const cb = (k, label) => `<label class="small"><input type="checkbox" data-c="${k}" ${e.castle.includes(k) ? "checked" : ""}> ${label}</label>`;
  panel.innerHTML = `<div class="rv-head"><span class="star">✦</span><span>Set up a position</span></div>
    <p class="small" style="margin:12px 0 6px">Pick a piece, then click squares to place it. Click a square holding the same piece, or right-click, to clear it.</p>
    <div class="ed-pal">${row(true)}</div><div class="ed-pal">${row(false)}</div>
    <div class="ed-pal">${tool("x", "✕", "Eraser")}<span class="small" style="align-self:center">Eraser</span></div>
    <div class="row an-opts"><span class="small">To move</span>
      <button class="chip ${e.white ? "on" : ""}" data-g="ed-turn" data-w="1">White</button><button class="chip ${e.white ? "" : "on"}" data-g="ed-turn" data-w="0">Black</button></div>
    <div class="row an-opts" style="flex-wrap:wrap"><span class="small">Castling</span>${cb("K", "White O-O")}${cb("Q", "White O-O-O")}${cb("k", "Black O-O")}${cb("q", "Black O-O-O")}</div>
    <div class="navbtns" style="grid-template-columns:1fr 1fr 1fr"><button class="btn" data-g="ed-start">Start position</button><button class="btn" data-g="ed-clear">Clear board</button><button class="btn" data-g="an-flip">Flip board</button></div>
    ${e.err ? `<div class="msg bad" style="margin-top:8px">${esc(e.err)}</div>` : ""}
    <div class="rv-foot"><div class="navbtns" style="grid-template-columns:1fr 2fr"><button class="btn" data-g="ed-cancel">Cancel</button><button class="btn main" data-g="ed-done">Analyse this position</button></div></div>`;
  panel.querySelectorAll("[data-c]").forEach(x => x.addEventListener("change", () => {
    const want = "KQkq".split("").filter(k => k === x.dataset.c ? x.checked : e.castle.includes(k));
    e.castle = want.join("");
  }));
}
function anEditSquare(v, s, erase) {
  const e = v.edit, p = e.pos, put = erase || e.tool === "x" ? null : e.tool;
  p.b[s] = put && p.b[s] === put ? null : put;
  if (put && put.toLowerCase() === "k") p.b.forEach((x, i) => { if (x === put && i !== s) p.b[i] = null; });
  e.err = "";
  anEditShow(v);
}
function edCastle(b, c) {
  const ok = { K: b[4] === "K" && b[7] === "R", Q: b[4] === "K" && b[0] === "R", k: b[60] === "k" && b[63] === "r", q: b[60] === "k" && b[56] === "r" };
  return c.split("").filter(k => ok[k]).join("");
}
function anEditDone(v) {
  const e = v.edit, b = e.pos.b;
  const count = p => b.filter(x => x === p).length;
  let err = "";
  if (count("K") !== 1 || count("k") !== 1) err = "Each side needs exactly one king.";
  else if (b.some((x, i) => x && x.toLowerCase() === "p" && (i < 8 || i >= 56))) err = "Pawns can't stand on the first or last rank.";
  else if (count("P") > 8 || count("p") > 8) err = "A side can have at most 8 pawns.";
  let fen = "";
  if (!err) {
    const t = new Pos(e.pos.fen());
    t.white = e.white;
    t.castle = edCastle(b, e.castle);
    t.ep = -1; t.half = 0; t.full = 1;
    fen = t.fen();
    const chk = new Pos(fen);
    if (chk.inCheck(!chk.white)) err = `${chk.white ? "Black" : "White"} is in check but it's ${chk.white ? "White" : "Black"}'s turn: switch who is to move.`;
  }
  if (err) { e.err = err; anEditShow(v); return; }
  v.edit = null;
  anBuild(v, fen, []);
  v.cur = 0;
  v.msg = "";
  anSave(v);
  anShow(v);
}
function anEditClick(b) {
  const g = b.dataset.g, v = view, e = v.edit;
  if (!g || !e || !(g.startsWith("ed-") || g === "an-flip")) return false;
  if (g === "ed-tool") e.tool = b.dataset.t;
  else if (g === "ed-turn") e.white = b.dataset.w === "1";
  else if (g === "ed-start") { e.pos = edPos(new Pos()); e.white = true; e.castle = "KQkq"; e.err = ""; }
  else if (g === "ed-clear") { e.pos = edPos(new Pos("8/8/8/8/8/8/8/8 w - - 0 1")); e.castle = ""; e.err = ""; }
  else if (g === "an-flip") { $("flip").click(); return true; }
  else if (g === "ed-cancel") { v.edit = null; anShow(v); return true; }
  else if (g === "ed-done") { anEditDone(v); return true; }
  anEditShow(v);
  return true;
}
board.el.addEventListener("pointerdown", ev => {
  const v = view;
  if (!v || v.kind !== "analysis" || !v.edit) return;
  ev.stopPropagation();
  ev.preventDefault();
  const s = board.sqAt(ev);
  if (s >= 0) anEditSquare(v, s, ev.button === 2);
}, true);
function openAnalysis(start, moves, cur) {
  store.an = Object.assign(AN(), { start: start || null, moves: moves || [], cur: cur || 0 });
  save();
  setMode("analysis");
}
MODES.analysis = startAnalysis;
