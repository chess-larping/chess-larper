"use strict";
const PLAY_BAD = new Set(["inaccuracy", "mistake", "blunder", "miss"]);
const playStore = () => { const cc = CC(); return cc.play || (cc.play = { elo: 1200, mode: "guided", side: "w", game: null }); };
function startPlay() {
  run++;
  const ps = playStore();
  const v = { kind: "play", onClick: playClick };
  view = v;
  board.enabled = false;
  if (ps.game && !ps.game.over && ps.game.moves.length) { playResume(v, ps.game); return; }
  playSetup(v);
}
function playSetup(v) {
  run++;
  v.page = "setup";
  view = v;
  const ps = playStore();
  board.enabled = false;
  board.flip(ps.side !== "b");
  board.set(new Pos(), { last: null, arrows: [] });
  players(null, null); evalSide(null);
  const side = (k, t) => `<button class="chip ${ps.side === k ? "on" : ""}" data-g="pl-side" data-s="${k}">${t}</button>`;
  const modeCard = (k, t, d) => `<button class="pl-mode ${ps.mode === k ? "on" : ""}" data-g="pl-mode" data-m="${k}"><b>${t}</b><span class="small">${d}</span></button>`;
  panel.innerHTML = `<div class="rv-head"><span class="star">♟</span><span>Play &amp; Coach</span></div>
    <div class="coachbox"><div class="face" aria-hidden="true">!!</div><div class="bubble">
      Play Stockfish at your level. Stockfish is also your coach: it judges every move you make.</div></div>
    <h3 class="rp-h">Coach</h3>
    <div class="pl-modes">
      ${modeCard("guided", "Guided", "The coach steps in after a bad move: it shows why it's bad with arrows (not the better move), and you try again or keep it.")}
      ${modeCard("instant", "Instant", "No interruptions. Stockfish answers straight away, and the coach goes over the game at the end: what went wrong and what to play instead.")}
    </div>
    <h3 class="rp-h">You play</h3>
    <div class="tabs">${side("w", "White")}${side("b", "Black")}${side("r", "Random")}</div>
    <h3 class="rp-h">Stockfish's rating</h3>
    <div class="row"><input id="plElo" type="number" min="100" max="3000" step="50" value="${ps.elo}" aria-label="Stockfish rating"
        style="width:100px;background:#1f1e1c;border:1px solid #3c3a37;color:#fff;border-radius:6px;padding:8px 10px;font:inherit">
      ${[600, 1000, 1400, 1800].map(e => `<button class="chip" data-g="pl-elo" data-e="${e}">${e}</button>`).join("")}</div>
    <div class="small" style="margin-top:6px">From 1320 up Stockfish limits its own strength. Below that it picks among its top moves with deliberate randomness: an approximation of that level.</div>
    <div class="rv-foot"><button class="btn main big" data-g="pl-start">Play</button></div>`;
}
function playNew(v) {
  const ps = playStore();
  const e = +($("plElo") && $("plElo").value) || ps.elo;
  ps.elo = Math.max(100, Math.min(3000, Math.round(e)));
  const you = ps.side === "r" ? Math.random() < .5 : ps.side !== "b";
  ps.game = { you, elo: ps.elo, mode: ps.mode, moves: [], labels: {}, over: null };
  save();
  playResume(v, ps.game);
}
function playResume(v, gm) {
  run++;
  Object.assign(v, { page: "game", g: gm, you: gm.you, busy: false, pending: null, note: "", sel: null });
  view = v;
  v.hideAsk = true;
  v.hist = [{ pos: new Pos(), m: null, san: null }];
  for (const u of gm.moves) { const p = v.hist[v.hist.length - 1].pos, m = p.find(u); v.hist.push({ pos: p.play(m), m, san: p.san(m) }); }
  board.flip(v.you);
  board.onMove = m => playYou(v, m);
  evalSide(null);
  v.note = gm.moves.length ? `<div class="hd">Game resumed.</div>` : `<div class="hd">${gm.mode === "guided" ? "Guided game" : "Instant game"} against Stockfish ${gm.elo}.</div>
    <div>${gm.mode === "guided" ? "I'll stop you after a bad move and show you why." : "I'll stay quiet until the end, then go over the game with you."}</div>`;
  playTurn(v);
}
const playPos = v => v.hist[v.hist.length - 1].pos;
function playBars(v) {
  const bot = { name: "Stockfish", rating: v.g.elo, white: !v.you, extra: "bot" }, me = { name: CC().user, white: v.you };
  if (board.white === v.you) players(bot, me); else players(me, bot);
}
function playPaint(v, opts = {}) {
  const last = v.hist[v.hist.length - 1], gm = v.g;
  const pos = opts.pos || last.pos;
  const cover = pos === last.pos && last.m ? moveCover(pos, last.m) : [];
  board.set(pos, { last: opts.last !== undefined ? opts.last : last.m ? [last.m.from, last.m.to] : null, arrows: opts.arrows || cover, badge: opts.badge || null });
  const yourTurn = !gm.over && !v.busy && !v.pending && pos === last.pos && last.pos.white === v.you;
  board.enabled = yourTurn;
  playBars(v);
  const rows = [];
  v.hist.slice(1).forEach((h, i) => {
    const r = Math.floor(i / 2);
    if (!rows[r]) rows[r] = { w: "", b: "" };
    const lab = gm.mode === "guided" || gm.over ? gm.labels[i] : null;
    const icon = lab ? `<span class="mi lbl ${lab}">${moveIcon(lab) || LABEL[lab][0]}</span>` : "";
    rows[r][i % 2 ? "b" : "w"] = `<button class="${i === v.hist.length - 2 ? "on" : ""}">${icon}${esc(h.san)}</button>`;
  });
  const list = rows.map((r, j) => `<div class="mr"><span class="n">${j + 1}.</span>${r.w || "<span></span>"}${r.b || "<span></span>"}</div>`).join("");
  const status = gm.over ? "" : v.pending ? "" : v.busy ? `<div class="small">Stockfish is thinking…</div>`
    : yourTurn ? `<div class="small"><strong>Your move.</strong></div>` : "";
  const ctl = v.pending
    ? `<button class="btn main" data-g="pl-retry">↶ Try another move</button><button class="btn" data-g="pl-keep">Keep it</button>`
    : gm.over ? `<button class="btn main" data-g="pl-again">New game</button><button class="btn" data-g="pl-setup">Settings</button>`
    : `<button class="btn" data-g="pl-undo" ${v.hist.length > 1 && !v.busy ? "" : "disabled"}>↶ Take back</button><button class="btn" data-g="pl-resign" ${v.busy ? "disabled" : ""}>⚑ Resign</button>`;
  panel.innerHTML = `<div class="rv-head"><span class="star">♟</span><span>Play &amp; Coach</span><span class="rp-mode ${gm.mode === "guided" ? "learn" : "practice"}">${gm.mode}</span></div>
    <div class="coachbox"><div class="face" aria-hidden="true">!!</div><div class="bubble">${v.note}</div></div>
    ${status}
    <div class="gsheet" id="sheet">${list || '<div class="mr"><span class="small">No moves yet.</span></div>'}</div>
    <div class="rv-foot"><div class="navbtns" style="grid-template-columns:1fr 1fr">${ctl}</div></div>`;
  const box = panel.querySelector(".gsheet"); if (box) box.scrollTop = box.scrollHeight;
}
function playSave(v) { v.g.moves = v.hist.slice(1).map(h => uciOf(h.m)); save(); }
function playTurn(v) {
  const pos = playPos(v);
  if (playOverCheck(v, pos)) return;
  if (pos.white !== v.you) { playBot(v); return; }
  playPaint(v);
}
function playOverCheck(v, pos, state) {
  if (pos.moves().length && !state) return false;
  let outcome, how;
  if (state === "draw") { outcome = "draw"; how = "draw"; }
  else if (pos.inCheck(pos.white)) { outcome = pos.white === v.you ? "loss" : "win"; how = "checkmate"; }
  else { outcome = "draw"; how = "stalemate"; }
  playEnd(v, outcome, how);
  return true;
}
async function playBot(v) {
  v.busy = true;
  playPaint(v);
  const id = run, ucis = v.hist.slice(1).map(h => uciOf(h.m));
  let r;
  try { r = await api("/api/whatif/move", { fen: new Pos().fen(), moves: ucis, elo: v.g.elo }); }
  catch (e) { v.busy = false; v.note = `<div class="msg bad">${esc(e.message)}</div>`; playPaint(v); return; }
  if (id !== run || view !== v) return;
  const pos = playPos(v), m = pos.find(r.uci);
  v.hist.push({ pos: pos.play(m), m, san: r.san });
  v.busy = false;
  v.punish = null;
  playSave(v);
  if (v.g.mode === "guided") v.note = (v.keep || "") + `<div class="hd">Stockfish played <b class="mono">${esc(r.san)}</b>.</div>`;
  v.keep = "";
  if (playOverCheck(v, playPos(v), r.state)) return;
  playPaint(v);
  if (v.g.mode === "guided") playJudgeBot(v, pos.fen(), r.uci, r.san, v.hist.length - 2);
}
async function playJudgeBot(v, fen, uci, san, ply) {
  let o;
  try { o = await api("/api/play/opp", { fen, uci }); } catch (e) { return; }
  if (view !== v || v.g.over) return;
  v.g.labels[ply] = o.label;
  save();
  const here = v.hist.length - 2 === ply && !v.busy && !v.pending;
  if (PLAY_BAD.has(o.label) && o.punish) {
    v.punish = { ply: ply + 1, san, label: o.label, ...o.punish, missed: o.missed || null, shown: false };
    if (here) { v.note += playPunishHint(v); playPaint(v); }
  } else if (here) playPaint(v);
}
function playPunishHint(v) {
  const p = v.punish;
  return `<div class="pl-punish">${lbl(p.label)} <b>That was ${SAY[p.label].replace(/^is /, "")} by Stockfish.</b> ${playPunishWhat(p)} Find it!
    <div class="row" style="margin-top:6px"><button class="btn" data-g="pl-phint">Hint</button><button class="btn" data-g="pl-pshow">Show how</button></div></div>`;
}
function playMissed(p) {
  const m = p.missed;
  if (!m || p.mate || p.gain >= 1) return "";
  if (m.mate) return `Instead of ${p.san}, Stockfish had ${m.san}, which forced mate against the player.`;
  if (m.gain >= 1) return `Instead of ${p.san}, Stockfish had ${m.san}, which would have won ${m.gain === 1 ? "a pawn" : `${m.gain} points of material`} from the player.`;
  return "";
}
function playPunishWhat(p) {
  if (p.mate) return "There's a forced mate.";
  if (p.gain >= 1) return `You can win ${p.gain === 1 ? "a pawn" : `${p.gain} points of material`}.`;
  const m = p.missed;
  if (m && (m.mate || m.gain >= 1)) return `It missed <b class="mono">${esc(m.san)}</b>, which ${m.mate ? "would have mated you" : `would have won ${m.gain === 1 ? "a pawn" : `${m.gain} points`} from you`}. You got away with it: fix that now.`;
  return "There's a strong move that makes them pay.";
}
function playPunishShow(v) {
  const p = v.punish;
  p.shown = true;
  const missed = playMissed(p);
  const what = p.mate ? "It forces mate." : p.gain >= 1 ? `It wins ${p.gain === 1 ? "a pawn" : `${p.gain} points of material`}.` : missed ? "It gets you out of trouble while you still can." : "It gives you the advantage.";
  v.note = v.note.replace(/<div class="pl-punish">[\s\S]*$/, "") + `<div class="pl-punish">${lbl("best")} <b>Punish it with <span class="mono">${esc(p.best_san)}</span>.</b> ${what}
    <div class="small mono" style="margin-top:4px">${esc(p.line)}</div></div>`;
  playPaint(v, { arrows: arrowsOf(p.arrows) });
  coachSay(panel.querySelector(".pl-punish:last-of-type"), [`The opponent (Stockfish) played ${p.san}, which ${SAY[p.label]}.`,
    ...(missed ? [missed] : []),
    `The player's best move now is ${p.best_san}. ${what}`, `Stockfish's line: ${p.line}.`],
    t => { if (v.punish === p) v.note = v.note.replace(/(<div class="pl-punish">)(?![\s\S]*<div class="pl-punish">)/, `$1<div class="pl-say">${esc(t)}</div>`); });
}
async function playYou(v, m) {
  if (v.busy || v.pending || v.g.over) return;
  const pos = playPos(v), san = pos.san(m), ply = v.hist.length - 1;
  if (v.g.mode === "instant") {
    v.hist.push({ pos: pos.play(m), m, san });
    playSave(v);
    v.note = `<div class="hd">You played <b class="mono">${esc(san)}</b>.</div>`;
    playTurn(v);
    return;
  }
  board.enabled = false;
  const after = pos.play(m);
  board.set(after, { last: [m.from, m.to], arrows: [] });
  v.busy = true;
  v.note = `<div class="hd">The coach is looking at <b class="mono">${esc(san)}</b>…</div>`;
  playPaintNote(v);
  const id = run;
  let r;
  try { r = await api("/api/play/check", { fen: pos.fen(), uci: uciOf(m) }); }
  catch (e) { v.busy = false; v.note = `<div class="msg bad">${esc(e.message)}</div>`; playPaint(v); return; }
  if (id !== run || view !== v) return;
  v.busy = false;
  const pun = v.punish && v.punish.ply === ply ? v.punish : null;
  if (PLAY_BAD.has(r.label)) {
    v.pending = { m, san, r, ply, after };
    const why = r.why || [];
    v.note = `<div class="hd">${lbl(r.label)}<span class="lc-${r.label}">${esc(san)} ${SAY[r.label]}</span></div>
      <div>You'd lose ${r.loss}% win chance.</div>${why.length ? `<ul>${why.map(t => `<li>${esc(t)}</li>`).join("")}</ul>` : ""}
      ${pun ? `<div class="small" style="margin-top:4px">Remember: Stockfish's ${esc(pun.san)} gave you a chance to punish it.</div>` : ""}
      <div class="small">Find something better, or keep it and play on.</div>`;
    playPaint(v, { pos: after, last: [m.from, m.to], arrows: arrowsOf(r.arrows || []), badge: { s: m.to, kind: r.label, text: LABEL[r.label][0] } });
    const pend = v.pending;
    const facts = why.map(t => { const x = t.match(/^Stockfish's answer: (\S+)[^,]*(,.*)?$/); return x ? `After it, the opponent (Stockfish) would answer ${x[1]}${x[2] || "."}` : t; });
    coachSay(panel.querySelector(".bubble"), [`The player's move ${san} ${SAY[r.label]}: it would lose ${r.loss}% win chance.`, ...facts,
      "Do not suggest any other move; the player must find a better one."], t => { if (v.pending === pend) v.note = `<div class="pl-say">${esc(t)}</div>` + v.note; },
      { fens: [pos.fen(), after.fen()] });
    return;
  }
  playAccept(v, m, san, r, ply);
}
function playPaintNote(v) { const b = panel.querySelector(".bubble"); if (b) b.innerHTML = v.note; }
function playAccept(v, m, san, r, ply) {
  const pos = playPos(v);
  v.hist.push({ pos: pos.play(m), m, san });
  v.g.labels[ply] = r.label;
  playSave(v);
  const good = { best: "Best move.", great: "Great move!", brilliant: "Brilliant!", excellent: "Excellent.", good: "Good." }[r.label];
  const pun = v.punish && v.punish.ply === ply ? v.punish : null;
  v.punish = null;
  const punished = pun && (uciOf(m) === pun.best_uci || r.label === "best" || r.label === "great" || r.label === "brilliant");
  v.note = punished
    ? `<div class="hd">${lbl(r.label)}<span class="lc-best">${esc(san)}: you punished Stockfish's ${esc(pun.san)}${pun.shown ? "" : " yourself"}!</span></div>`
    : good
    ? `<div class="hd">${lbl(r.label)}<span class="lc-${r.label}">${esc(san)}: ${good}</span></div>
       ${pun ? `<div class="small">Stockfish's ${esc(pun.san)} could have been punished harder with <b class="mono">${esc(pun.best_san)}</b>.</div>` : ""}`
    : `<div class="hd">${lbl(r.label)}<span class="lc-${r.label}">You kept ${esc(san)}.</span></div>`;
  v.keep = `<div class="rp-prev">${v.note}</div>`;
  playPaint(v, { badge: { s: m.to, kind: r.label, text: LABEL[r.label][0] } });
  playTurn(v);
}
async function playEnd(v, outcome, how) {
  const gm = v.g;
  gm.over = { outcome, how };
  save();
  v.busy = false; v.pending = null;
  v.hideAsk = false;
  const res = outcome === "win" ? "You won" : outcome === "loss" ? "Stockfish won" : "Draw";
  v.note = `<div class="hd">${res} by ${esc(how)}.</div><div>The coach is going over the game…</div><div class="progress"><i id="plProg" style="width:5%"></i></div>`;
  playPaint(v);
  const ucis = v.hist.slice(1).map(h => uciOf(h.m));
  if (ucis.length < 2) { v.note = `<div class="hd">${res} by ${esc(how)}.</div>`; playPaint(v); return; }
  let id, s0;
  const body = { user: CC().user, moves: ucis, you_white: v.you, elo: gm.elo, outcome, how, mode: gm.mode };
  try { s0 = await api("/api/play/finish", body); id = s0.id; }
  catch (e) { v.note += `<div class="msg bad">${esc(e.message)}</div>`; playPaint(v); return; }
  gm.review = id; save();
  const runId = run;
  for (let k = 0; s0.inline && s0.current && k < 30; k++) {
    if (runId !== run || view !== v) return;
    const el = $("plProg"); if (el) el.style.width = `${Math.round(100 * s0.current.done / Math.max(1, s0.current.total))}%`;
    try { s0 = await api("/api/play/finish", Object.assign({ id }, body)); } catch (e) { if (!/took too long|busy/.test(e.message)) { v.note += `<div class="msg bad">${esc(e.message)}</div>`; playPaint(v); return; } }
  }
  if (s0.inline && s0.errors && s0.errors[id]) { v.note += `<div class="msg bad">${esc(s0.errors[id])}</div>`; playPaint(v); return; }
  for (let k = 0; !s0.inline && k < 600; k++) {
    await new Promise(r => setTimeout(r, 700));
    if (runId !== run || view !== v) return;
    let s; try { s = await (await fetch("/api/analyse/status")).json(); } catch (e) { continue; }
    if (s.errors && s.errors[id]) { v.note += `<div class="msg bad">${esc(s.errors[id])}</div>`; playPaint(v); return; }
    const cur = s.current && s.current.id === id ? s.current : null;
    const el = $("plProg"); if (el && cur) el.style.width = `${Math.round(100 * cur.done / Math.max(1, cur.total))}%`;
    if (!cur && !s.queued.includes(id)) break;
  }
  let r;
  try { r = await api("/api/game_review", { user: CC().user, id }); } catch (e) { v.note += `<div class="msg bad">${esc(e.message)}</div>`; playPaint(v); return; }
  if (runId !== run || view !== v) return;
  G.reviews[id] = r;
  playRecap(v, r, res, how);
}
function playRecap(v, r, res, how) {
  v.page = "recap"; v.r = r;
  const mine = r.moves.filter(m => m.color === r.you);
  v.g.labels = {}; r.moves.forEach(m => { v.g.labels[m.ply] = m.label; });
  v.theirs = r.moves.filter(m => m.color !== r.you && PLAY_BAD.has(m.label) && r.moves[m.ply + 1])
    .sort((a, b) => b.loss - a.loss).slice(0, 4).sort((a, b) => a.ply - b.ply)
    .map(m => { const my = r.moves[m.ply + 1]; return { their: m, my, punished: my.is_best || ["best", "great", "brilliant"].includes(my.label) }; });
  const bad = mine.filter(m => PLAY_BAD.has(m.label)).sort((a, b) => b.loss - a.loss).slice(0, 5).sort((a, b) => a.ply - b.ply);
  const s = r.stats.you;
  const counts = ["best", "excellent", "good", "inaccuracy", "mistake", "blunder"].map(k => s.counts[k] ? `${lbl(k)} ${s.counts[k]}` : "").join(" ");
  v.moments = bad;
  const items = bad.map((m, i) => `<button class="pl-moment" data-g="pl-moment" data-i="${i}">${lbl(m.label)}
      <span><b class="mono">${moveNo(m.ply)} ${esc(m.san)}</b> <span class="small">−${m.loss}%</span><br>
      <span class="small">Better: <b class="mono">${esc(m.best_san)}</b></span></span></button>`).join("");
  v.note = `<div class="hd">${res} by ${esc(how)}. Accuracy ${pc1(s.accuracy)}.</div>
    <div>${counts}</div>
    <div style="margin-top:6px">${bad.length ? `Here ${bad.length === 1 ? "is the moment" : `are the ${bad.length} moments`} that cost you the most. Click one to see what went wrong and what to play instead.` : "No real mistakes. Well played."}</div>`;
  playPaint(v);
  const foot = panel.querySelector(".rv-foot");
  const theirs = v.theirs.map((t, i) => `<button class="pl-moment" data-g="pl-their" data-i="${i}">${lbl(t.their.label)}
      <span>Stockfish's <b class="mono">${moveNo(t.their.ply)} ${esc(t.their.san)}</b><br>
      <span class="small">${t.punished ? `You punished it: <b class="mono">${esc(t.my.san)}</b> ✓` : `Punish with <b class="mono">${esc(t.my.best_san)}</b> (you played ${esc(t.my.san)})`}</span></span></button>`).join("");
  foot.insertAdjacentHTML("beforebegin", `<div class="pl-moments">${items}</div>
    ${theirs ? `<h3 class="rp-h">Stockfish's mistakes</h3><div class="pl-moments">${theirs}</div>` : ""}`);
  foot.insertAdjacentHTML("afterbegin", `<button class="btn main big" data-g="pl-full">Open the full review</button>`);
}
function playMoment(v, i) {
  const m = v.moments[i];
  const before = v.hist[m.ply].pos, mv = before.find(m.uci), best = before.find(m.best_uci);
  const arrows = arrowsOf(m.arrows || []).filter(a => a[2] !== "g");
  arrows.push([mv.from, mv.to, "r"], [best.from, best.to, "g"]);
  board.set(before, { last: v.hist[m.ply].m ? [v.hist[m.ply].m.from, v.hist[m.ply].m.to] : null, arrows });
  board.enabled = false;
  evalSide(m.white_cp);
  const why = (m.why || []).map(t => `<li>${esc(t)}</li>`).join("");
  const b = panel.querySelector(".bubble");
  b.innerHTML = `<div class="hd">${lbl(m.label)}<span class="lc-${m.label}">${moveNo(m.ply)} ${esc(m.san)} ${SAY[m.label]}</span></div>
    <div>You lost ${m.loss}% win chance (red arrow).</div>${why ? `<ul>${why}</ul>` : ""}
    <div style="margin-top:6px"><b>Instead:</b> ${lbl("best")} <b class="mono">${esc(m.best_san)}</b> (green arrow)<br><span class="small mono">${esc(m.best_line)}</span></div>`;
  panel.querySelectorAll(".pl-moment").forEach(x => x.classList.toggle("on", x.dataset.g === "pl-moment" && +x.dataset.i === i));
  coachSay(b, [`The player's move ${moveNo(m.ply)} ${m.san} ${SAY[m.label]}: it lost ${m.loss}% win chance.`, ...(m.why || []),
               `Better was ${m.best_san}. Stockfish's line: ${m.best_line}.`]);
}
function playTheir(v, i) {
  const t = v.theirs[i], my = t.my;
  const before = v.hist[my.ply].pos, best = before.find(my.best_uci), mv = before.find(my.uci);
  const arrows = [[best.from, best.to, "g"]];
  if (!t.punished) arrows.push([mv.from, mv.to, "r"]);
  board.set(before, { last: [v.hist[my.ply].m.from, v.hist[my.ply].m.to], arrows, badge: { s: v.hist[my.ply].m.to, kind: t.their.label, text: LABEL[t.their.label][0] } });
  board.enabled = false;
  evalSide(t.their.white_cp);
  const b = panel.querySelector(".bubble");
  b.innerHTML = `<div class="hd">${lbl(t.their.label)}<span class="lc-${t.their.label}">Stockfish's ${moveNo(t.their.ply)} ${esc(t.their.san)} ${SAY[t.their.label]}</span></div>
    <div>It gave away ${t.their.loss}% win chance.</div>
    <div style="margin-top:6px">${t.punished ? `${lbl(my.label)} You punished it with <b class="mono">${esc(my.san)}</b>.`
      : `<b>Punish it with</b> ${lbl("best")} <b class="mono">${esc(my.best_san)}</b> (green arrow). You played ${esc(my.san)} (red arrow).`}
      <br><span class="small mono">${esc(my.best_line)}</span></div>`;
  panel.querySelectorAll(".pl-moment").forEach(x => x.classList.toggle("on", x.dataset.g === "pl-their" && +x.dataset.i === i));
  coachSay(b, [`The opponent (Stockfish) played ${moveNo(t.their.ply)} ${t.their.san}, which ${SAY[t.their.label]} and gave away ${t.their.loss}% win chance.`,
               t.punished ? `The player punished it with ${my.san}.` : `The player could punish it with ${my.best_san} but played ${my.san}.`,
               `Stockfish's line after the punishing move: ${my.best_line}.`]);
}
const SAY_CACHE = new Map();
const SAY_LS = "dx.say";
try { for (const [k, d] of JSON.parse(localStorage.getItem(SAY_LS) || "[]")) SAY_CACHE.set(k, d); } catch (e) {}
function sayKeep(key, d) {
  SAY_CACHE.set(key, d);
  if (!key.startsWith("rv")) return;
  try {
    const all = [...SAY_CACHE].filter(([k]) => k.startsWith("rv")).slice(-400);
    localStorage.setItem(SAY_LS, JSON.stringify(all));
  } catch (e) {}
}
async function sayFetch(facts, opts = {}) {
  if (opts.cache && SAY_CACHE.has(opts.cache)) return SAY_CACHE.get(opts.cache);
  const d = await api("/api/coach/say", { facts, fens: opts.fens || [board.pos.fen()], lines: opts.lines || null, style: opts.style || null,
    model: ($("askModel") && $("askModel").value) || null });
  if (opts.cache && d && d.text) sayKeep(opts.cache, d);
  return d;
}
async function coachSay(el, facts, keep, opts = {}) {
  if (!el || !groqKey()) return;
  const id = run, tag = String(Math.random()), pos0 = board.pos;
  el.dataset.say = tag;
  const old = el.querySelector(".pl-say:not(.pl-tpl)"); if (old) old.remove();
  const show = d => {
    const s = el.querySelector(".pl-say:not(.pl-tpl)");
    if (!s) return;
    if (!d || !d.text) { s.remove(); return; }
    s.className = "pl-say"; s.innerHTML = esc(d.text);
    if (d.arrows && d.arrows.length && board.pos === pos0) {
      const add = arrowsOf(d.arrows);
      board.arrowsList = board.arrowsList.filter(a => !add.some(b => a[0] === b[0] && a[1] === b[1])).concat(add);
      board.paint();
    }
    if (keep) keep(d.text);
  };
  el.insertAdjacentHTML("afterbegin", `<div class="pl-say small">…</div>`);
  if (opts.cache && SAY_CACHE.has(opts.cache)) { show(SAY_CACHE.get(opts.cache)); return; }
  if (opts.delay) {
    await new Promise(r => setTimeout(r, opts.delay));
    if (id !== run || el.dataset.say !== tag || !el.isConnected) return;
  }
  let d;
  try { d = await sayFetch(facts, opts); } catch (e) { d = null; }
  if (id !== run || el.dataset.say !== tag || !el.isConnected) return;
  show(d);
}
function playUndo(v) {
  run++;
  v.busy = false; v.pending = null; v.punish = null;
  do { v.hist.pop(); } while (v.hist.length > 1 && playPos(v).white !== v.you);
  Object.keys(v.g.labels).forEach(k => { if (+k >= v.hist.length - 1) delete v.g.labels[k]; });
  playSave(v);
  v.note = `<div class="hd">Took back.</div>`;
  playTurn(v);
}
function playClick(b) {
  const g = b.dataset.g, v = view;
  if (!g || !g.startsWith("pl-")) return false;
  const ps = playStore();
  if (g === "pl-side") { ps.side = b.dataset.s; save(); playSetup(v); }
  else if (g === "pl-mode") { ps.mode = b.dataset.m; save(); playSetup(v); }
  else if (g === "pl-elo") { $("plElo").value = b.dataset.e; }
  else if (g === "pl-start") playNew(v);
  else if (g === "pl-retry") { const p = v.pending; v.pending = null; v.note = `<div class="hd">Try another move.</div><div class="small">${esc(p.san)} is still possible if you change your mind.</div>`; playPaint(v); }
  else if (g === "pl-keep") { const p = v.pending; v.pending = null; playAccept(v, p.m, p.san, p.r, p.ply); }
  else if (g === "pl-undo") playUndo(v);
  else if (g === "pl-resign") { run++; playEnd(v, "loss", "resignation"); }
  else if (g === "pl-again") { ps.game = null; save(); playNew(v); }
  else if (g === "pl-setup") { ps.game = null; save(); playSetup(v); }
  else if (g === "pl-moment") playMoment(v, +b.dataset.i);
  else if (g === "pl-their") playTheir(v, +b.dataset.i);
  else if (g === "pl-phint") { if (v.punish) board.hint(sqOf(v.punish.best_uci.slice(0, 2))); }
  else if (g === "pl-pshow") { if (v.punish) playPunishShow(v); }
  else if (g === "pl-full") { CC().lastReview = v.g.review; ps.game = null; save(); setMode("review"); }
  else return false;
  return true;
}
MODES.play = startPlay;
