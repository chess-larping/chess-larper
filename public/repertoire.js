"use strict";
const RP = { data: null, user: null };
const RP_DAYS = [0, 1, 3, 7, 14, 30];
const rpKey = (c, ch) => `${c.id}/${ch.id}`;
const rpStore = () => { const cc = CC(); return cc.rep || (cc.rep = {}); };
const rpLevel = k => (rpStore()[k] || {}).lvl || 0;
const rpDue = k => { const s = rpStore()[k]; return !!s && s.lvl > 0 && Date.now() >= (s.due || 0); };
const rpSeen = k => !!rpStore()[k];
const rpScore = s => s && s.games ? `${s.score}%` : "–";
const rpPly = i => `${Math.floor(i / 2) + 1}${i % 2 ? "…" : "."}`;
function rpBySan(pos, san) { return pos.moves().find(m => pos.san(m) === san) || null; }
function rpLinePrefix(ch, upto) {
  return ch.moves.slice(0, upto).map((m, i) => (i % 2 === 0 ? `${i / 2 + 1}.` : "") + m[0]).join(" ");
}
async function startRepertoire() {
  board.enabled = false;
  const v = { kind: "rep", page: "home", side: CC().repSide || "w", onClick: rpClick };
  view = v;
  board.set(new Pos(), { last: null, arrows: [] });
  board.flip(v.side === "w");
  if (!RP.data || RP.user !== CC().user) {
    panel.innerHTML = `<div class="rv-head"><span class="star">≡</span><span>My Openings</span></div><div class="msg">Reading your chess.com games…</div>`;
    try { RP.data = await api("/api/repertoire", { user: CC().user }); RP.user = CC().user; }
    catch (e) { panel.innerHTML = `<div class="msg bad">${esc(e.message)}</div>`; return; }
    if (view !== v) return;
  }
  rpHome(v);
}
function rpFixes(side) {
  const out = [];
  for (const c of RP.data.courses.filter(c => c.side === side))
    for (const ch of c.chapters) {
      const st = RP.data.me.chapters[rpKey(c, ch)];
      if (!st) continue;
      for (const f of st.fixes) out.push({ c, ch, f, st, weight: f.count * (1.2 - f.score / 100) });
    }
  return out.sort((a, b) => b.weight - a.weight).slice(0, 5);
}
function rpWeak(side) {
  const out = [];
  for (const c of RP.data.courses.filter(c => c.side === side))
    for (const ch of c.chapters) {
      const st = RP.data.me.chapters[rpKey(c, ch)];
      if (st && st.games >= 3 && st.score < 45) out.push({ c, ch, st });
    }
  return out.sort((a, b) => a.st.score - b.st.score);
}
function rpBar(r) {
  const n = r.games || 1;
  return `<span class="rp-wdl" title="${r.w} won, ${r.d} drawn, ${r.l} lost"><i class="w" style="width:${100 * r.w / n}%"></i><i class="d" style="width:${100 * r.d / n}%"></i><i class="l" style="width:${100 * r.l / n}%"></i></span>`;
}
function rpHome(v) {
  v.page = "home";
  board.enabled = false;
  board.flip(v.side === "w");
  board.set(new Pos(), { last: null, arrows: [] });
  players(null, null);
  const me = RP.data.me, side = v.side, fams = me.families[side] || [];
  const top = fams[0], fixes = rpFixes(side), weak = rpWeak(side);
  const courses = RP.data.courses.filter(c => c.side === side);
  const yours = courses.find(c => c.kind === "yours"), fresh = courses.find(c => c.kind === "new");
  const due = courses.reduce((n, c) => n + c.chapters.filter(ch => rpDue(rpKey(c, ch))).length, 0);
  const sideName = side === "w" ? "White" : "Black";
  const say = top
    ? `With ${sideName} you mostly play the <b>${esc(top.name)}</b> (${top.games} of ${me.totals[side]} games, ${top.score}% score).
       ${weak.length ? ` Your weakest line is <b>${esc(weak[0].ch.name)}</b>: ${weak[0].st.games} games, ${weak[0].st.score}%.` : ""}
       ${fixes.length ? ` ${fixes.length === 1 ? "One move keeps" : `${fixes.length} moves keep`} coming up where you leave the good path. Fix those first, then learn the <b>${esc(fresh.name)}</b>.` : ""}`
    : `No ${sideName} games found yet.`;
  const famRows = fams.slice(0, 8).map(r => `<tr><td>${esc(r.name)}</td><td class="c">${r.games}</td><td>${rpBar(r)} <span class="small">${r.score}%</span></td>
      <td class="c" title="${r.reviewed} reviewed">${r.acc == null ? `<span class="small">–</span>` : pc1(r.acc)}</td></tr>`).join("");
  const fixRows = fixes.map(x => `<div class="rp-fix">
      <div><span class="small mono">${esc(rpLinePrefix(x.ch, x.f.ply))}</span></div>
      <div>You played ${lbl("inaccuracy")} <b class="mono">${rpPly(x.f.ply)} ${esc(x.f.played)}</b>
        in ${x.f.count} game${x.f.count > 1 ? "s" : ""} (${x.f.score}%). Play ${lbl("best")} <b class="mono">${rpPly(x.f.ply)} ${esc(x.f.book)}</b>.</div>
      <div class="row"><button class="btn main" data-g="rp-learn" data-k="${rpKey(x.c, x.ch)}" data-at="${x.f.ply}">Learn this line</button>
        <span class="small">${esc(x.c.name)} · ${esc(x.ch.name)}</span></div></div>`).join("");
  const errs = me.errors.filter(e => e.side === side).slice(0, 4).map(e => `<li><button class="textbtn" data-g="rp-game" data-id="${e.game}" data-ply="${e.ply}">
      ${lbl(e.label)} ${rpPly(e.ply)} ${esc(e.san)}</button> <span class="small">vs ${esc(e.opp)} · ${esc(e.opening || "")} · best was ${esc(e.best)}</span></li>`).join("");
  const card = c => {
    const total = c.chapters.length, learned = c.chapters.filter(ch => rpSeen(rpKey(c, ch))).length;
    const lv = c.chapters.reduce((n, ch) => n + rpLevel(rpKey(c, ch)), 0), pct = Math.round(100 * lv / (total * 5));
    const d = c.chapters.filter(ch => rpDue(rpKey(c, ch))).length;
    return `<button class="rp-course ${c.kind}" data-g="rp-course" data-c="${c.id}">
      <span class="rp-tag">${c.kind === "yours" ? "Your opening · improve it" : "New for you · learn it"}</span>
      <b>${esc(c.name)}</b><span class="small">${esc(c.tagline)}</span>
      <span class="progress"><i style="width:${pct}%"></i></span>
      <span class="small">${learned}/${total} chapters learned · mastery ${pct}%${d ? ` · <b class="lc-inaccuracy">${d} due</b>` : ""}</span></button>`;
  };
  panel.innerHTML = `<div class="rv-head"><span class="star">≡</span><span>My Openings</span></div>
    <div class="tabs"><button class="chip ${side === "w" ? "on" : ""}" data-g="rp-side" data-s="w">As White</button><button class="chip ${side === "b" ? "on" : ""}" data-g="rp-side" data-s="b">As Black</button></div>
    <div class="coachbox"><div class="face" aria-hidden="true">!!</div><div class="bubble">${say}</div></div>
    <div class="rp-courses">${yours ? card(yours) : ""}${fresh ? card(fresh) : ""}</div>
    ${due ? `<button class="btn main big" data-g="rp-due">Practice ${due} due chapter${due > 1 ? "s" : ""}</button>` : ""}
    ${fixRows ? `<h3 class="rp-h">Fix these first</h3>${fixRows}` : ""}
    <h3 class="rp-h">What you play as ${sideName} <span class="small">(last ${me.games} games)</span></h3>
    <table class="tbl rp-tbl"><thead><tr><th>Opening</th><th class="c">Games</th><th>Result</th><th class="c" title="Your accuracy in the opening, in reviewed games">Acc.</th></tr></thead><tbody>${famRows}</tbody></table>
    ${errs ? `<h3 class="rp-h">Opening mistakes in reviewed games</h3><ul class="rp-errs">${errs}</ul>` : ""}`;
}
function rpCourse(v, cid) {
  const c = RP.data.courses.find(x => x.id === cid);
  v.page = "course"; v.c = c;
  board.enabled = false;
  board.flip(c.side === "w");
  const first = c.chapters[0], p = new Pos();
  let pos = p;
  for (const [san] of first.moves.slice(0, first.key)) { const m = rpBySan(pos, san); if (!m) break; pos = pos.play(m); }
  board.set(pos, { last: null, arrows: [] });
  players(null, null);
  const rows = c.chapters.map(ch => {
    const k = rpKey(c, ch), st = RP.data.me.chapters[k], lvl = rpLevel(k);
    const dots = [1, 2, 3, 4, 5].map(i => `<i class="${i <= lvl ? "on" : ""}"></i>`).join("");
    const mine = st && st.games ? `<span class="small">${st.games} of your games · ${rpBar(st)} ${st.score}%</span>` : `<span class="small">not in your games yet</span>`;
    const fix = st && st.fixes.length ? `<span class="small lc-mistake">you left the line ${st.fixes.reduce((n, f) => n + f.count, 0)}× (${esc(st.fixes[0].played)})</span>` : "";
    return `<div class="rp-ch ${rpDue(k) ? "due" : ""}"><div class="rp-ch-t"><b>${esc(ch.name)}</b>${mine}${fix}</div>
      <span class="rp-dots" title="Mastery ${lvl}/5">${dots}</span>
      <div class="rp-ch-b"><button class="btn ${rpSeen(k) ? "" : "main"}" data-g="rp-learn" data-k="${k}">Learn</button>
        <button class="btn ${rpSeen(k) ? "main" : ""}" data-g="rp-practice" data-k="${k}">Practice</button></div></div>`;
  }).join("");
  const due = c.chapters.filter(ch => rpDue(rpKey(c, ch))).length;
  panel.innerHTML = `<div class="rv-head"><button class="textbtn" data-g="rp-home" aria-label="Back to My Openings">‹</button><span class="star">≡</span><span>${esc(c.name)}</span></div>
    <div class="coachbox"><div class="face" aria-hidden="true">!!</div><div class="bubble">
      <div class="hd">${c.kind === "yours" ? "Your opening, made solid" : "Your new opening"}</div>
      <div>${esc(c.idea)}</div>
      ${c.transition ? `<div style="margin-top:8px"><b>How it fits with what you play:</b> ${esc(c.transition)}</div>` : ""}
      <ul class="rp-plans">${c.plans.map(p => `<li>${esc(p)}</li>`).join("")}</ul></div></div>
    <div class="rp-chs">${rows}</div>
    <div class="rv-foot"><button class="btn main big" data-g="${due ? "rp-due" : "rp-all"}" data-c="${c.id}">${due ? `Practice ${due} due` : "Practice the whole course"}</button></div>`;
}
function rpFind(k) {
  const [cid, chid] = k.split("/");
  const c = RP.data.courses.find(x => x.id === cid);
  return { c, ch: c.chapters.find(x => x.id === chid) };
}
function rpStart(v, k, mode, queue) {
  run++;
  const { c, ch } = rpFind(k);
  Object.assign(v, { page: "lesson", mode, c, ch, k, i: 0, pos: new Pos(), hist: [], you: c.side === "w", wrong: 0, mistakes: 0,
                     note: "", queue: queue || null, done: false, last: null, badge: null, arrows: [], keep: "" });
  v.hideAsk = mode === "practice";
  const st = RP.data.me.chapters[k];
  v.note = mode === "learn"
    ? `<div class="hd">${esc(ch.name)}</div><div>Watch the opponent's moves, play yours along the green arrows, and read why each move is played.</div>
       ${st && st.games ? `<div class="small" style="margin-top:4px">You reached this line in ${st.games} game${st.games > 1 ? "s" : ""} (${st.score}% score).</div>` : ""}`
    : `<div class="hd">${esc(ch.name)}</div><div>From memory now. No arrows; Hint and Show move count as a slip.</div>`;
  board.flip(v.you);
  const opp = { name: "Opponent", white: !v.you, extra: mode === "learn" ? "plays the book moves" : "" };
  const me = { name: CC().user, white: v.you };
  players(opp, me);
  v.step = d => { if (d < 0) rpUndo(v); };
  rpNext(v);
}
function rpPaint(v) {
  const ch = v.ch, n = ch.moves.length;
  board.set(v.pos, { last: v.last, arrows: v.arrows, badge: v.badge });
  const yourTurn = !v.done && v.i < n && (v.i % 2 === 0) === v.you;
  board.enabled = yourTurn;
  board.onMove = yourTurn ? m => rpMove(v, m) : null;
  const rows = [];
  v.hist.forEach((san, i) => {
    const r = Math.floor(i / 2);
    if (!rows[r]) rows[r] = { w: "", b: "" };
    rows[r][i % 2 ? "b" : "w"] = `<button class="${i === v.hist.length - 1 ? "on" : ""}">${esc(san)}</button>`;
  });
  const list = rows.map((r, j) => `<div class="mr"><span class="n">${j + 1}.</span>${r.w || "<span></span>"}${r.b || "<span></span>"}</div>`).join("");
  const pct = Math.round(100 * v.i / n);
  const mode = v.mode === "learn" ? "Learn" : "Practice";
  const tools = v.done ? "" : v.mode === "learn"
    ? `<button class="btn" data-g="rp-back1" ${v.i ? "" : "disabled"}>↶ Back</button><button class="btn" data-g="rp-restart">⟲ Restart</button>`
    : `<button class="btn" data-g="rp-hint" ${yourTurn ? "" : "disabled"}>Hint</button><button class="btn" data-g="rp-show" ${yourTurn ? "" : "disabled"}>Show move</button>`;
  panel.innerHTML = `<div class="rv-head"><button class="textbtn" data-g="rp-course" data-c="${v.c.id}" aria-label="Back to the course">‹</button>
      <span class="star">≡</span><span>${esc(v.c.name)}</span><span class="rp-mode ${v.mode}">${mode}</span></div>
    <div class="small rp-chname">${esc(ch.name)}</div>
    <div class="progress" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100"><i style="width:${pct}%"></i></div>
    <div class="coachbox"><div class="face" aria-hidden="true">!!</div><div class="bubble">${v.note}</div></div>
    <div class="gsheet" id="sheet">${list || '<div class="mr"><span class="small">The starting position.</span></div>'}</div>
    <div class="rv-foot"><div class="navbtns" style="grid-template-columns:1fr 1fr">${tools}</div>
      ${v.done ? rpEndButtons(v) : ""}</div>`;
  const on = panel.querySelector(".gsheet .on");
  if (on) { const box = panel.querySelector(".gsheet"); box.scrollTop = box.scrollHeight; }
  rpFillSay(v);
}
function rpEndButtons(v) {
  const next = v.queue && v.queue.length ? `<button class="btn main big" data-g="rp-qnext">Next chapter (${v.queue.length} left) ▶</button>` : "";
  return next || (v.mode === "learn"
    ? `<button class="btn main big" data-g="rp-practice" data-k="${v.k}">Practice it from memory ▶</button>`
    : `<button class="btn main big" data-g="rp-course" data-c="${v.c.id}">Back to the course</button>`);
}
function rpYourHabit(v) {
  const st = RP.data.me.chapters[v.k];
  const f = st && st.fixes.find(x => x.ply === v.i);
  return f ? `<div class="rp-habit">In your games you played <b class="mono">${rpPly(f.ply)} ${esc(f.played)}</b> here ${f.count}× and scored ${f.score}%.</div>` : "";
}
function rpNext(v) {
  const ch = v.ch, n = ch.moves.length;
  if (v.i >= n) { rpFinish(v); return; }
  const [san, note, arrows] = ch.moves[v.i];
  const yours = (v.i % 2 === 0) === v.you;
  if (!yours) {
    if (!v.i) { v.arrows = []; v.badge = null; }
    rpPaint(v);
    later(() => {
      const m = rpBySan(v.pos, san);
      v.pos = v.pos.play(m); v.hist.push(san); v.last = [m.from, m.to]; v.i++;
      v.arrows = mergeArrows(v.mode === "learn" ? parseArrows(arrows) : [], moveCover(v.pos, m));
      v.badge = { s: m.to, kind: "book", text: "≡" };
      const keep = v.keep || ""; v.keep = "";
      v.note = keep + (v.mode === "learn"
        ? `<div class="hd">${moveIcon("book") ? `<span class="lbl book">${moveIcon("book")}</span>` : ""}<span>They play <b class="mono">${rpPly(v.i - 1)} ${esc(san)}</b></span></div>${note ? `<div>${esc(note)}</div>` : ""}`
        : `<div class="hd">They play <b class="mono">${rpPly(v.i - 1)} ${esc(san)}</b>.</div>`);
      rpYourTurn(v);
    }, v.i === 0 ? 300 : v.mode === "learn" ? 650 : 400);
    return;
  }
  rpYourTurn(v);
}
function rpYourTurn(v) {
  const ch = v.ch;
  if (v.i >= ch.moves.length) { rpFinish(v); return; }
  if ((v.i % 2 === 0) !== v.you) { rpNext(v); return; }
  v.wrong = 0;
  const [san] = ch.moves[v.i];
  const m = rpBySan(v.pos, san);
  if (v.mode === "learn") {
    v.arrows = mergeArrows([[m.from, m.to, "g"]], v.arrows);
    v.note += `<div class="rp-ask"><b>Your move:</b> play <b class="mono">${rpPly(v.i)} ${esc(san)}</b> (the green arrow).</div>${rpYourHabit(v)}`;
  } else {
    v.note += `<div class="rp-ask"><b>Your move.</b> What does your repertoire play here?</div>`;
  }
  rpPaint(v);
}
function rpMove(v, m) {
  const [san, note, arrows] = v.ch.moves[v.i];
  const played = v.pos.san(m);
  if (played !== san) {
    v.wrong++;
    if (v.mode === "practice" && v.wrong === 1) v.mistakes++;
    const after = v.pos.play(m);
    board.set(after, { last: [m.from, m.to], arrows: [], badge: { s: m.to, kind: "mistake", text: "?" } });
    board.enabled = false;
    const good = rpBySan(v.pos, san);
    const help = v.mode === "learn" ? "Follow the green arrow."
      : v.wrong >= 3 ? `The move is <b class="mono">${esc(san)}</b> (green arrow).`
      : v.wrong === 2 ? "Hint: the highlighted piece moves." : "Not the repertoire move. Try again.";
    const base = v.note.replace(/<div class="rp-ask">[\s\S]*$/, "");
    v.note = `${base}<div class="rp-ask"><span class="lc-mistake"><b>${esc(played)}</b> isn't in your repertoire here.</span> ${help}</div>`;
    later(() => {
      v.arrows = v.mode === "learn" || v.wrong >= 3 ? [[good.from, good.to, "g"]] : [];
      rpPaint(v);
      if (v.mode === "practice" && v.wrong === 2) board.hint(good.from);
    }, 700);
    rpPaintNoteOnly(v);
    return;
  }
  v.pos = v.pos.play(m); v.hist.push(san); v.last = [m.from, m.to]; v.i++;
  v.badge = { s: m.to, kind: v.wrong ? "good" : "best", text: v.wrong ? "✓" : "★" };
  v.arrows = mergeArrows(v.mode === "learn" ? parseArrows(arrows) : [], moveCover(v.pos, m));
  const praise = v.wrong ? "That's it." : ["Correct!", "Exactly.", "Right.", "Nice."][v.i % 4];
  v.note = `<div class="hd">${lbl(v.wrong ? "good" : "best")}<span class="lc-best">${praise} <b class="mono">${rpPly(v.i - 1)} ${esc(san)}</b></span></div>
    ${v.mode === "learn" && note ? `<div>${esc(note)}</div>` : ""}${rpSayBox(v, v.i - 1)}`;
  v.keep = `<div class="rp-prev">${v.note}</div>`;
  rpPaint(v);
  rpNext(v);
}
const RP_SAY = new Map();
const rpSayKey = (v, ply) => `${v.c.id}/${v.ch.id}/${ply}/${v.mode}`;
function rpSayBox(v, ply) { return `<div class="pl-say small rp-say" data-say="${rpSayKey(v, ply)}" data-ply="${ply}">…</div>`; }
function rpFillSay(v) {
  if (view !== v || v.page !== "lesson") return;
  panel.querySelectorAll("[data-say]").forEach(el => {
    const key = el.dataset.say, d = RP_SAY.get(key);
    if (d === undefined) { rpAskSay(v, key, +el.dataset.ply); return; }
    if (d === "pending") return;
    if (!d) { el.remove(); return; }
    el.className = "pl-say rp-say"; el.textContent = d.text; el.removeAttribute("data-say");
  });
  rpSayArrows(v);
}
function rpAskSay(v, key, ply) {
  RP_SAY.set(key, "pending");
  api("/api/opening/explain", { course: v.c.id, chapter: v.ch.id, i: ply, mode: v.mode, model: ($("askModel") && $("askModel").value) || null })
    .then(d => RP_SAY.set(key, d && d.text ? d : null), () => RP_SAY.set(key, null))
    .then(() => rpFillSay(v));
}
function rpSayArrows(v) {
  if (v.mode !== "learn" || !v.i) return;
  const d = RP_SAY.get(rpSayKey(v, v.i - 1));
  if (!d || !d.arrows || !d.arrows.length) return;
  const add = arrowsOf(d.arrows).filter(a => !board.arrowsList.some(b => a[0] === b[0] && a[1] === b[1]) && !(v.last && a[0] === v.last[0] && a[1] === v.last[1]));
  if (!add.length) return;
  board.arrowsList = board.arrowsList.concat(add);
  board.paint();
}
function rpPaintNoteOnly(v) { const b = panel.querySelector(".bubble"); if (b) b.innerHTML = v.note; rpFillSay(v); }
function rpUndo(v) {
  if (v.mode !== "learn" || !v.i) return;
  run++;
  const yours = j => (j % 2 === 0) === v.you;
  let target = v.i - 1;
  while (target > 0 && !yours(target)) target--;
  if (target < 0 || !yours(target)) { rpStart(v, v.k, v.mode, v.queue); return; }
  const ch = v.ch;
  Object.assign(v, { i: 0, pos: new Pos(), hist: [], last: null, badge: null, done: false, keep: "" });
  for (let j = 0; j < target; j++) { const m = rpBySan(v.pos, ch.moves[j][0]); v.pos = v.pos.play(m); v.hist.push(ch.moves[j][0]); v.last = [m.from, m.to]; }
  v.i = target; v.note = `<div class="hd">Back to ${rpPly(target)}</div>`;
  rpYourTurn(v);
}
function rpFinish(v) {
  v.done = true;
  board.enabled = false;
  const s = rpStore(), k = v.k, old = s[k] || { lvl: 0 };
  let msg;
  if (v.mode === "learn") {
    s[k] = { lvl: Math.max(old.lvl, 0), due: old.due || Date.now(), seen: Date.now() };
    msg = `<div class="hd">${lbl("great")}<span>Chapter learned.</span></div><div>Now play it from memory. Practice is what makes it stick; each clean run spaces the next review out (1, 3, 7, 14, 30 days).</div>`;
  } else {
    const clean = v.mistakes === 0;
    const lvl = clean ? Math.min(5, old.lvl + 1) : Math.max(1, old.lvl - 1);
    s[k] = { lvl, due: Date.now() + RP_DAYS[lvl] * 864e5, seen: Date.now() };
    msg = clean
      ? `<div class="hd">${lbl("brilliant")}<span>Perfect run.</span></div><div>Mastery ${lvl}/5. Next review in ${RP_DAYS[lvl]} day${RP_DAYS[lvl] === 1 ? "" : "s"}.</div>`
      : `<div class="hd">${lbl("inaccuracy")}<span>${v.mistakes} slip${v.mistakes > 1 ? "s" : ""}.</span></div><div>Mastery ${lvl}/5. It comes back tomorrow; run it again now if you like.</div>`;
  }
  save();
  v.note += msg;
  rpPaint(v);
}
function rpQueue(cid) {
  const out = [];
  for (const c of RP.data.courses) {
    if (cid && c.id !== cid) continue;
    for (const ch of c.chapters) if (rpDue(rpKey(c, ch))) out.push(rpKey(c, ch));
  }
  return out;
}
function rpClick(b) {
  const g = b.dataset.g, v = view;
  if (!g || !g.startsWith("rp-")) return false;
  if (g === "rp-side") { CC().repSide = v.side = b.dataset.s; save(); rpHome(v); }
  else if (g === "rp-home") { run++; rpHome(v); }
  else if (g === "rp-course") { run++; rpCourse(v, b.dataset.c); }
  else if (g === "rp-learn") rpStart(v, b.dataset.k, "learn");
  else if (g === "rp-practice") rpStart(v, b.dataset.k, "practice");
  else if (g === "rp-restart") rpStart(v, v.k, v.mode, v.queue);
  else if (g === "rp-back1") rpUndo(v);
  else if (g === "rp-due") { const q = rpQueue(b.dataset.c || null).filter(k => !b.dataset.c || k.startsWith(b.dataset.c + "/")); if (q.length) rpStart(v, q.shift(), "practice", q); }
  else if (g === "rp-all") { const q = v.c.chapters.map(ch => rpKey(v.c, ch)); rpStart(v, q.shift(), "practice", q); }
  else if (g === "rp-qnext") { const q = v.queue.slice(); rpStart(v, q.shift(), "practice", q); }
  else if (g === "rp-hint") { const m = rpBySan(v.pos, v.ch.moves[v.i][0]); board.hint(m.from); if (!v.wrong) { v.wrong = 2; v.mistakes++; } }
  else if (g === "rp-show") {
    const m = rpBySan(v.pos, v.ch.moves[v.i][0]);
    if (v.wrong < 3) { if (!v.wrong) v.mistakes++; v.wrong = 3; }
    v.arrows = [[m.from, m.to, "g"]]; rpPaint(v);
  }
  else if (g === "rp-game") { CC().lastReview = b.dataset.id; save(); setMode("review"); }
  else return false;
  return true;
}
MODES.repertoire = startRepertoire;
