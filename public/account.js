"use strict";
const ACC = { user: null, pushTimer: null, syncedAt: 0, problem: "" };
function accShowName() {
  const el = $("accName");
  if (el) el.textContent = ACC.user ? ACC.user.name : "Sign in";
}
const ACC_MAX = new Set(["best", "played", "right", "runs", "n"]);
const accObj = x => x && typeof x === "object" && !Array.isArray(x);
const accStamp = x => accObj(x) ? (typeof x.seen === "number" ? x.seen : typeof x.t === "number" ? x.t : null) : null;
function accMerge(win, lose, key, parent) {
  if (win === undefined) return lose;
  if (lose === undefined) return win;
  if (accObj(win) && accObj(lose)) {
    const a = accStamp(win), b = accStamp(lose);
    if (a != null && b != null) return a >= b ? win : lose;
    const out = {};
    for (const k of new Set([...Object.keys(lose), ...Object.keys(win)])) out[k] = accMerge(win[k], lose[k], k, key);
    return out;
  }
  if (Array.isArray(win) && Array.isArray(lose)) {
    if ([...win, ...lose].every(x => x === null || typeof x !== "object")) {
      const keep = new Set(win);
      return lose.filter(x => !keep.has(x)).concat(win);
    }
    if ([...win, ...lose].every(x => accObj(x) && typeof x.t === "number")) {
      const seen = new Set(), all = [...lose, ...win].sort((x, y) => x.t - y.t);
      return all.filter(x => { const k = JSON.stringify(x); if (seen.has(k)) return false; seen.add(k); return true; }).slice(-Math.max(win.length, lose.length, 300));
    }
    return win;
  }
  if (typeof win === "number" && typeof lose === "number" && (ACC_MAX.has(key) || ACC_MAX.has(parent))) return Math.max(win, lose);
  return win;
}
function accKeep() { try { localStorage.setItem(STORE_KEY, JSON.stringify(store)); } catch (e) {} }
function accAdopt(u) {
  ACC.user = u;
  accShowName();
  if (!u) return;
  const me = u.name.toLowerCase(), acct = u.state || null, keep = { mode: store.mode, boardGrow: store.boardGrow };
  let redraw = false;
  if (acct && store._acct && store._acct !== me) {
    store = Object.assign({ openings: {}, stats: {}, seen: {} }, acct);
    redraw = true;
  } else if (acct && (store._acct !== me || (u.state_t || 0) > (store._synced || 0))) {
    const accountFirst = store._acct !== me || (u.state_t || 0) >= (store._t || 0);
    store = accountFirst ? accMerge(acct, store) : accMerge(store, acct);
    redraw = true;
  }
  Object.assign(store, keep, { _acct: me, _synced: u.state_t || 0 });
  if (!store._t || (acct && store._t < (u.state_t || 0))) store._t = u.state_t || Date.now();
  accKeep();
  ACC.syncedAt = Date.now();
  accPush(true);
  return redraw;
}
async function accPush(now, tries = 2) {
  if (!ACC.user) return;
  clearTimeout(ACC.pushTimer);
  ACC.pushTimer = null;
  const go = async () => {
    try {
      const d = await api("/api/account/state", { state: store, t: store._t || Date.now(), base: store._synced || 0 });
      if (d.conflict && d.user) {
        accAdopt(d.user);
        return;
      }
      store._synced = d.saved;
      accKeep();
      ACC.syncedAt = Date.now(); ACC.problem = "";
    } catch (e) {
      ACC.problem = e.message;
      if (tries > 1) ACC.pushTimer = setTimeout(() => accPush(true, tries - 1), 8000);
    }
  };
  if (now) await go(); else ACC.pushTimer = setTimeout(go, 2500);
}
function accFlush() {
  if (!ACC.user || !ACC.pushTimer) return;
  clearTimeout(ACC.pushTimer);
  ACC.pushTimer = null;
  try {
    fetch("/api/account/state", { method: "POST", keepalive: true, credentials: "same-origin", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ state: store, t: store._t || Date.now(), base: store._synced || 0 }) });
  } catch (e) {}
}
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") accFlush(); });
window.addEventListener("pagehide", accFlush);
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState !== "visible" || !ACC.user) return;
  api("/api/account", {}).then(d => { if (d.user && accAdopt(d.user) && view && mode !== "account") setMode(mode); }).catch(() => {});
});
window.onSaved = () => accPush(false);
async function accInit() {
  try {
    const d = await api("/api/account", {});
    if (d.user && accAdopt(d.user) && view && mode !== "account") setMode(mode);
  } catch (e) {}
  accShowName();
}
function startAccount() {
  run++;
  const v = { kind: "account", onClick: accClick, tab: "login" };
  view = v;
  board.enabled = false;
  board.set(new Pos(), { last: null, arrows: [] });
  accPaint(v);
}
function accPaint(v, msg) {
  const u = ACC.user;
  const why = `<div class="small">An account is optional. It saves your progress (puzzle rating, Puzzle Rush scores, opening mastery, drills like Finish it and
    your mistakes, your goal and plan, settings and your chess.com name) so it follows you to your other devices. Your Groq key is not saved with it: add it once on each device.</div>`;
  if (u) {
    panel.innerHTML = `<div class="rv-head"><span class="star">●</span><span>Account</span></div>
      <div class="coachbox"><div class="face" aria-hidden="true">!!</div><div class="bubble"><div class="hd">Signed in as ${esc(u.name)}</div>
        <div class="small">${ACC.problem ? `Couldn't sync: ${esc(ACC.problem)}` : ACC.syncedAt ? `Progress synced ${new Date(ACC.syncedAt).toLocaleTimeString()}.` : "Your progress syncs as you play."}</div></div></div>
      <h3 class="rp-h">Your chess.com username</h3>
      <form id="accUserForm" class="row"><input id="accUser" class="acc-in" value="${esc(CC().user || "")}" placeholder="chess.com username" aria-label="chess.com username" autocomplete="off">
        <button class="btn main" type="submit">Save</button></form>
      ${msg ? `<div class="small" role="status" style="margin-top:6px">${esc(msg)}</div>` : ""}
      <div style="margin-top:14px">${why}</div>
      <div class="rv-foot"><button class="btn" data-g="acc-sync">Sync now</button><button class="btn" data-g="acc-out">Sign out</button></div>`;
    $("accUserForm").addEventListener("submit", e => {
      e.preventDefault();
      CC().user = $("accUser").value.trim();
      save();
      accPaint(v, "Saved.");
    });
    return;
  }
  const login = v.tab === "login";
  panel.innerHTML = `<div class="rv-head"><span class="star">●</span><span>${login ? "Sign in" : "Create an account"}</span></div>
    <div class="tabs"><button class="chip ${login ? "on" : ""}" data-g="acc-tab" data-t="login">Sign in</button><button class="chip ${login ? "" : "on"}" data-g="acc-tab" data-t="new">Create account</button></div>
    <form id="accForm" style="display:grid;gap:8px;margin-top:10px">
      <input id="accN" class="acc-in" placeholder="Name" aria-label="Name" autocomplete="username" maxlength="24">
      <input id="accP" class="acc-in" type="password" placeholder="Password" aria-label="Password" autocomplete="${login ? "current-password" : "new-password"}">
      ${login ? "" : `<input id="accC" class="acc-in" placeholder="chess.com username (optional)" aria-label="chess.com username" autocomplete="off" value="${esc(CC().user || "")}">`}
      <button class="btn main big" type="submit">${login ? "Sign in" : "Create account"}</button>
    </form>
    <div id="accMsg" class="small" role="status" style="margin-top:6px">${msg ? esc(msg) : ""}</div>
    <div style="margin-top:14px">${why}</div>`;
  $("accN").focus();
  $("accForm").addEventListener("submit", async e => {
    e.preventDefault();
    const name = $("accN").value.trim(), password = $("accP").value;
    $("accMsg").textContent = login ? "Signing in…" : "Creating your account…";
    try {
      const d = await api(login ? "/api/account/login" : "/api/account/register", { name, password });
      if (!login && $("accC") && $("accC").value.trim()) { CC().user = $("accC").value.trim(); store._t = Date.now(); }
      accAdopt(d.user);
      accPaint(v, login ? "Welcome back." : "Account created. Your progress on this device is saved to it.");
    } catch (err) { $("accMsg").textContent = err.message; $("accP").select(); }
  });
}
function accClick(b) {
  const g = b.dataset.g, v = view;
  if (!g || !g.startsWith("acc-")) return false;
  if (g === "acc-tab") { v.tab = b.dataset.t; accPaint(v); }
  else if (g === "acc-sync") accPush(true).then(() => accPaint(v));
  else if (g === "acc-out") {
    api("/api/account/logout", {}).catch(() => {}).then(() => { ACC.user = null; ACC.syncedAt = 0; accShowName(); accPaint(v, "Signed out. Your progress stays in this browser too."); });
  }
  else return false;
  return true;
}
MODES.account = startAccount;
document.addEventListener("DOMContentLoaded", accInit);
