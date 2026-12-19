"use strict";
const report = (msg) => { try { fetch("/api/log", { method: "POST", body: String(msg).slice(0, 3000) }); } catch (e) { /* server gone */ } };
window.addEventListener("error", (e) => report(`${e.message} @ ${e.filename}:${e.lineno}`));
window.addEventListener("unhandledrejection", (e) => report("promise: " + (e.reason && (e.reason.stack || e.reason))));
function fatal(msg) { // never hang silently: show the reason on the start screen
  $("loading").style.display = "flex"; startTips(); $("lstep").className = "bad"; $("lstep").textContent = msg;
}
// Eldenmuni: map + status, synced live from the running game via /api/state.

const MAP_PX = 10496;
// painted part of each map; the rest of the tile grid is flat filler the game never scrolls to (measured from the tiles)
const MAP_BOUNDS = { M00: [0, 0, 9644, 9118] };
const bounds = (m) => MAP_BOUNDS[m] || [0, 0, MAP_PX, MAP_PX];
const MASTER_NAMES = { M00: "The Lands Between", M01: "Underground", M10: "Realm of Shadow" };
const CAT_COLOR = { 1: "#e8d49a", 2: "#d9893f", 3: "#8fb4d9", 4: "#c77fd6", 5: "#7fd6b4" };
const ALL = 0xFFFFFFFF;
const ICON_ALIAS = { 3: "Church", 15: "Ungro" }; // map icon ids whose sprite has a name instead of a number

const cv = document.getElementById("map");
const ctx = cv.getContext("2d");
const $ = (id) => document.getElementById(id);

const ui = Object.assign({
  master: "M00", layers: { graces: true, points: true, items: true, bosses: true, notes: true },
  view: "all", reveal: false, follow: true, cx: 5200, cy: 5200, scale: 0.12, followName: null, trail: true,
  tab: "status", invCat: "all", itemFilter: "all", fog: false, jr: "bosses", jrHide: false,
}, JSON.parse(localStorage.getItem("erc-ui") || "{}"));
ui.layers = Object.assign({ npcs: true, enemies: true }, ui.layers); // layers added after a save keep their default
const trails = new Map(); // name -> [[m, x, y], ...] recent path
const saveUi = () => localStorage.setItem("erc-ui", JSON.stringify(ui));
let notes = JSON.parse(localStorage.getItem("erc-notes") || "[]");

let markers = null, names = null, meta = null, tips = {};
// caves, catacombs, tunnels ...: own floor-plan map (key "m31_02_00"); on the world map only their entrance badge
const DUNG = {}; // key -> {kind: "dungeon", key, name, b, m, x, y (entrance on the world map), list, mesh}
const isDung = (m) => !!m && m[0] === "m";
const onMap = (m) => m.m === "M00" || m.m === "M01" || (m.m === "M10" && meta.dlc) || !!DUNG[m.m]; // DLC content needs the DLC
const mapName = (m) => MASTER_NAMES[m] || (DUNG[m] && DUNG[m].name) || "";
const posOn = (m, master) => { // where a marker sits on this map: itself, or the entrance of its dungeon
  if (m.m === master) return m;
  const d = DUNG[m.m];
  return d && d.m === master ? d : null;
};
let live = { connected: false, players: null, stats: null, owned: {} };
let flagSet = new Set(), flagsT = 0, inventory = [], deaths = { stain: null, partners: {} };
let dirty = true, selected = null;

// ---------------------------------------------------------------- sprites / images
const imgCache = new Map();
function img(src) {
  let e = imgCache.get(src);
  if (!e) {
    e = new Image();
    e.onload = () => { dirty = true; };
    e.onerror = () => { e.bad = true; };
    e.src = src;
    imgCache.set(src, e);
    if (imgCache.size > 1500) { // drop oldest tiles
      for (const k of imgCache.keys()) { if (k.startsWith("/pyr/")) { imgCache.delete(k); break; } }
    }
  }
  return e;
}
const ready = (i) => i && i.complete && !i.bad && i.naturalWidth > 0;
const sprite = (n) => img("sprites/" + n + ".png");

// ---------------------------------------------------------------- data
// loading screen tips, shown the way the game shows its own: a title and a few lines
const TIPS = [
  ["Follow", "The map follows you on its own. Press F to stop it, or click your co-op partner to follow them instead."],
  ["Open and done", "Press V to switch between everything, only what you still have to find, and only what you've already done."],
  ["Item filter", "Looking for Golden Seeds or Smithing Stones? Pick one kind of item above the map and only those stay on it."],
  ["Caves", "Caves, catacombs and tunnels have no map in the game. Walk in and Eldenmuni switches to the cave's floor plan."],
  ["Journal", "Every boss by region with a level to aim for, and every cave with how many of its items you have."],
  ["Lost runes", "After a death the bloodstain shows up on the map, with the runes in it and how far away it is."],
  ["Notes", "Right-click the map to leave a mark. Right-click it again to take it away."],
  ["Explored", "Turn on Explored and everything this character has never set foot in gets darker."],
  ["Phone", "The Phone button at the top of the side panel puts the map on a phone or tablet in the same Wi-Fi."],
];
let tipTimer = null;
function startTips() {
  if (tipTimer) return;
  let i = Math.floor(Math.random() * TIPS.length);
  const show = () => {
    const box = document.querySelector("#loading .ltip");
    box.classList.add("fade");
    setTimeout(() => { $("ltipt").textContent = TIPS[i][0]; $("ltipd").textContent = TIPS[i][1]; box.classList.remove("fade"); i = (i + 1) % TIPS.length; }, tipTimer ? 800 : 0);
  };
  show(); tipTimer = setInterval(show, 9000);
}
async function boot() {
  startTips();
  let waited = false;
  for (;;) {
    try {
      const s = await (await fetch("/api/state", { signal: AbortSignal.timeout(15000) })).json();
      if (s.setup && s.setup.ready) break;
      waited = true;
      $("loading").style.display = "flex"; startTips();
      $("lstep").textContent = (s.setup && s.setup.step) || "Starting…";
      $("lstep").className = s.setup && s.setup.error ? "bad" : "";
    } catch (e) {
      fatal(e.name === "TimeoutError"
        ? "The Eldenmuni server does not answer. Close Eldenmuni.exe, end every “Python” process in Task Manager and start it again."
        : "Waiting for the Eldenmuni server… (" + e.message + ")");
      report("boot: " + e.message);
    }
    await new Promise((r) => setTimeout(r, 700));
  }
  if (waited) { location.reload(); return; } // first start: reload so every icon is there
  $("loading").style.display = "none"; clearInterval(tipTimer);
  load().catch((e) => { fatal("Loading failed: " + e.message); report("load: " + (e.stack || e)); });
}
async function load() {
  [markers, names, meta] = await Promise.all(
    ["data/markers.json", "data/names.json", "data/meta.json"].map((u) => fetch(u).then((r) => r.json())));
  tips = await fetch("bosstips.json").then((r) => r.json()).catch(() => ({}));
  markers.npcs = markers.npcs || [];
  for (const k of ["graces", "points", "items", "bosses", "labels", "npcs"]) for (const m of markers[k]) m.kind = k;
  for (const m of markers.items) m.tags = new Set(ITEM_FILTERS.filter((f) => f[2] && (m.ids || []).some(([c, id]) => f[2](c, id))).map((f) => f[0]));
  if (!ITEM_FILTERS.some((f) => f[0] === ui.itemFilter)) ui.itemFilter = "all";
  for (const d of markers.dungeons || []) {
    DUNG[d.key] = Object.assign(d, { kind: "dungeon", list: [] }, d.ow ? { m: d.ow[0], x: d.ow[1], y: d.ow[2] } : {});
  }
  for (const k of ["graces", "items", "bosses"]) for (const m of markers[k]) if (DUNG[m.m]) DUNG[m.m].list.push(m);
  if (isDung(ui.master) && !DUNG[ui.master]) ui.master = "M00";
  buildMasters();
  buildToggles();
  buildItemFilter();
  buildJournal();
  dirty = true;
  poll();
  requestAnimationFrame(frame);
}

function buildMasters() {
  const box = $("masters");
  box.innerHTML = "";
  for (const m of ["M00", "M01", "M10"]) {
    if (m === "M10" && !meta.dlc) continue;
    const b = document.createElement("button");
    b.textContent = MASTER_NAMES[m];
    b.onclick = () => { setMaster(m); ui.follow = false; syncToggles(); };
    b.dataset.master = m;
    box.appendChild(b);
  }
  const d = document.createElement("button"); // the dungeon you are in / looking at
  d.id = "dungbtn"; d.style.display = "none";
  d.onclick = () => { const k = d.dataset.master, me = myPlayer(); setMaster(k); ui.follow = !!me && me.m === k; syncToggles(); };
  box.appendChild(d);
  syncToggles();
}
function syncDungBtn(me) {
  const k = isDung(ui.master) ? ui.master : me && isDung(me.m) ? me.m : null, b = $("dungbtn");
  if (!b) return;
  b.style.display = k ? "" : "none";
  if (k && b.dataset.master !== k) { b.dataset.master = k; b.textContent = mapName(k); syncToggles(); }
}
function setMaster(m) {
  if (ui.master === m) return;
  const wasDung = isDung(ui.master);
  ui.master = m; dirty = true;
  if (isDung(m) && DUNG[m]) { // into a dungeon: remember the world zoom, fit the floor plan
    if (!wasDung) ui.scaleOw = ui.scale;
    const [x0, y0, x1, y1] = DUNG[m].b;
    ui.cx = (x0 + x1) / 2; ui.cy = (y0 + y1) / 2;
    ui.scale = Math.max(0.3, Math.min(4, 0.85 * Math.min(W / (x1 - x0 + 1), H / (y1 - y0 + 1))));
  } else if (wasDung && ui.scaleOw) ui.scale = ui.scaleOw;
  syncDungBtn(myPlayer()); syncToggles(); saveUi();
}

function buildToggles() {
  document.querySelectorAll("[data-layer]").forEach((b) => b.onclick = () => {
    ui.layers[b.dataset.layer] = !ui.layers[b.dataset.layer]; syncToggles(); dirty = true; saveUi();
  });
  document.querySelectorAll("[data-opt]").forEach((b) => b.onclick = () => {
    ui[b.dataset.opt] = !ui[b.dataset.opt]; syncToggles(); dirty = true; saveUi();
  });
  document.querySelectorAll("[data-view]").forEach((b) => b.onclick = () => {
    ui.view = b.dataset.view; syncToggles(); updateNext(); dirty = true; saveUi();
  });
}
function syncToggles() {
  document.querySelectorAll("[data-layer]").forEach((b) => b.classList.toggle("on", !!ui.layers[b.dataset.layer]));
  document.querySelectorAll("[data-opt]").forEach((b) => b.classList.toggle("on", !!ui[b.dataset.opt]));
  document.querySelectorAll("[data-view]").forEach((b) => b.classList.toggle("on", b.dataset.view === ui.view));
  document.querySelectorAll("[data-master]").forEach((b) => b.classList.toggle("on", b.dataset.master === ui.master));
}

// ---------------------------------------------------------------- live polling
async function poll() {
  try {
    const r = await fetch("/api/state", { headers: { "X-Flags-Since": String(flagsT) } });
    const s = await r.json();
    if (s.flags) { flagSet = new Set(s.flags); flagsT = s.flagsT; updateProgress(); updateItemFilter(); renderJournal(); }
    if (s.inventory) { inventory = s.inventory; renderInventory(); updateFlasks(); }
    if (s.deaths) { deaths = s.deaths; updateStain(); }
    updateBossCard(s.bossesLive || []);
    live = s;
    if (s.stats) updateChar(s.stats);
    trackSession(s);
    updateParty();
    updateCoopCards();
    const me = myPlayer();
    syncDungBtn(me);
    syncFog(s.explored);
    if (s.lan) syncLan(s.lan);
    for (const p of s.players || []) {
      const t = trails.get(p.name) || []; const l = t[t.length - 1];
      if (!l || l[0] !== p.m || Math.hypot(l[1] - p.x, l[2] - p.y) > 4) { t.push([p.m, p.x, p.y]); if (t.length > 600) t.shift(); }
      trails.set(p.name, t);
    }
    const tgt = (ui.followName && (s.players || []).find((p) => p.name === ui.followName)) || me;
    if (tgt && ui.follow) {
      if (tgt.m !== ui.master) setMaster(tgt.m);
      ui.cx = tgt.x; ui.cy = tgt.y;
    }
    const c = $("conn");
    if (!s.connected) {
      c.textContent = {
        eac: "Easy Anti-Cheat is running – Eldenmuni reads nothing (ban protection). Start the game with EAC disabled.",
        access: "No access to the game – does Elden Ring run as administrator? Then run Eldenmuni as administrator too.",
        version: "Game is still loading – or this game version is not supported",
      }[s.reason] || "Game not found – start Elden Ring";
      c.className = "bad";
    }
    else if (!me) { c.textContent = "Connected – loading screen / menu"; c.className = ""; }
    else { c.textContent = "Live"; c.className = "ok"; }
    updateNext();
    $("coords").textContent = me ? `${areaName(me)}  ·  height ${me.h.toFixed(0)}` + (ui.followName && ui.follow ? `  ·  following ${ui.followName}` : "") : "";
    dirty = true;
  } catch (e) {
    $("conn").textContent = "Eldenmuni server not reachable (" + e.message + ")"; $("conn").className = "bad";
    if (!poll.reported) { poll.reported = true; report("poll: " + (e.stack || e)); }
  }
  setTimeout(poll, 120);
}
const myPlayer = () => (live.players || []).find((p) => p.me);
const near = (list, p, f = () => true) => {
  let best = null, bd = 1e12;
  for (const m of list) { if (m.m !== p.m || !m.name || !f(m)) continue; const d = (m.x - p.x) ** 2 + (m.y - p.y) ** 2; if (d < bd) { bd = d; best = m; } }
  return best;
};
function areaName(p) { // region name + closest grace, like the in-game location text
  const gr = near(markers.graces, p);
  return [isDung(p.m) ? mapName(p.m) : regionOf(p), gr && "Grace: " + gr.name].filter(Boolean).join("  ·  ") || mapName(p.m);
}
// region = heading of the closest grace in the game's own grace list; a dungeon takes it from its entrance
function regionOf(m) {
  if (m.region !== undefined && m.kind !== "graces") return m.region;
  let r = m.kind === "graces" ? m.region : null;
  if (!r) {
    const at = isDung(m.m) ? (near(markers.graces, m, (g) => !!g.region) || DUNG[m.m]) : m;
    const g = at && (at.kind === "graces" ? at : near(markers.graces, at, (x) => !!x.region));
    r = (g && g.region) || mapName(m.m);
  }
  if (m.kind !== "graces" && m.kind !== "player" && m.m) m.region = r;
  return r;
}

// ---------------------------------------------------------------- status panel
function runeCost(lvl) { // runes to go from lvl to lvl+1
  const l = lvl + 1, x = Math.max(0, ((l + 81) - 92) * 0.02);
  return Math.floor((x + 0.1) * Math.pow(l + 81, 2)) + 1;
}
const fmt = (n) => n == null ? "–" : n.toLocaleString("en-US");
function levelCalc(level, runes) { // how far the runes you carry go at the grace
  let n = 0, left = runes;
  while (level + n < 713 && left >= runeCost(level + n)) { left -= runeCost(level + n); n++; }
  return { n, to: level + n, need: runeCost(level + n) - left };
}
function bar(id, cur, max) {
  $("b" + id).style.width = (max > 0 ? Math.max(0, Math.min(1, cur / max)) * 100 : 0) + "%";
  $("t" + id).textContent = `${cur} / ${max}`;
}
let lastEquipKey = "";
function updateChar(s) {
  $("cname").textContent = s.name || "–";
  $("clevel").textContent = s.level;
  $("crunes").textContent = fmt(s.runes);
  const need = runeCost(s.level);
  $("cnext").textContent = fmt(need) + (s.runes >= need ? "  ✓" : "");
  const lc = levelCalc(s.level, s.runes);
  $("lvcalc").innerHTML = lc.n
    ? `Enough runes for <b>${lc.n}</b> level${lc.n > 1 ? "s" : ""}, up to <b>${lc.to}</b> · <b>${fmt(lc.need)}</b> more for level ${lc.to + 1}`
    : `<b>${fmt(lc.need)}</b> runes missing for level ${lc.to + 1}`;
  bar("hp", s.hp[0], s.hp[1]); bar("fp", s.fp[0], s.fp[1]); bar("st", s.stamina[0], s.stamina[1]);
  $("attrs").innerHTML = Object.entries(s.attrs).map(([k, v]) => `<div><span>${k}</span><b>${v}</b></div>`).join("");
  const key = JSON.stringify([s.equip, s.slotL, s.slotR]);
  if (key !== lastEquipKey) { lastEquipKey = key; renderEquip(s); }
}
function itemInfo(table, id) {
  if (id == null || id < 0) return null;
  const t = names[table] || {};
  if (t[id]) return { name: t[id][0], icon: t[id][1], up: 0 };
  if (table === "WeaponName") {
    const base = id - (id % 100), e = t[base];
    if (e) return { name: e[0], icon: e[1], up: id % 100 };
  }
  return null;
}
function slotEl(table, id, active, count) {
  const d = document.createElement("div");
  d.className = "slot" + (active ? " active" : "");
  const it = itemInfo(table, id);
  if (!it || id === 110000) { d.classList.add("empty"); d.title = "Empty"; }
  else {
    if (it.icon != null) { const i = document.createElement("img"); i.src = "icons/" + it.icon + ".webp"; d.appendChild(i); }
    if (it.up) { const u = document.createElement("span"); u.className = "up"; u.textContent = "+" + it.up; d.appendChild(u); }
    if (count > 1) { const u = document.createElement("span"); u.className = "up"; u.textContent = "×" + count; d.appendChild(u); }
    const label = it.name + (it.up ? " +" + it.up : "") + (count > 1 ? "  ×" + count : "");
    d.onmouseenter = () => { for (const id of ["eqname", "invname"]) $(id).textContent = label; };
    d.onmouseleave = () => { for (const id of ["eqname", "invname"]) $(id).textContent = ""; };
    d.title = label;
  }
  return d;
}
function renderEquip(s) {
  const e = s.equip;
  const fill = (id, list) => { const box = $(id); box.innerHTML = ""; list.forEach((x) => box.appendChild(x)); };
  fill("eqR", [1, 2, 3].map((i) => slotEl("WeaponName", e["R" + i], s.slotR === i - 1)));
  fill("eqL", [1, 2, 3].map((i) => slotEl("WeaponName", e["L" + i], s.slotL === i - 1)));
  fill("eqA", ["Arrow1", "Arrow2", "Bolt1", "Bolt2"].map((k) => slotEl("WeaponName", e[k])));
  fill("eqP", ["Head", "Chest", "Hands", "Legs"].map((k) => slotEl("ProtectorName", e[k])));
  fill("eqT", [1, 2, 3, 4].map((i) => slotEl("AccessoryName", e["Talisman" + i])));
}
// ---------------------------------------------------------------- inventory / flasks / lost runes / coop cards
const INV_CATS = [
  ["all", "All", () => true],
  ["use", "Consumables", (c, t) => c === 4 && [0, 9, 10, 11].includes(t)],
  ["mat", "Materials", (c, t) => c === 4 && [2, 14].includes(t)],
  ["key", "Key items", (c, t) => c === 4 && [1, 3, 12, 15].includes(t)],
  ["spell", "Spells", (c, t) => c === 4 && [5, 16, 17, 18].includes(t)],
  ["ash", "Spirit Ashes", (c, t) => c === 4 && [7, 8].includes(t)],
  ["wpn", "Weapons", (c) => c === 0],
  ["arm", "Armor", (c) => c === 1],
  ["tal", "Talismans", (c) => c === 2],
  ["aow", "Ashes of War", (c) => c === 8],
];
const CAT_TABLE = { 0: "WeaponName", 1: "ProtectorName", 2: "AccessoryName", 4: "GoodsName", 8: "GemName" };
const goodsType = (id) => ((names.GoodsName || {})[id] || [])[2] || 0;
let invKey = "";
function renderInventory() {
  if (!names) return;
  const q = $("invq").value.trim().toLowerCase();
  const key = JSON.stringify([inventory.length, inventory.reduce((a, e) => a + e[1] * 7 + e[2], 0), q, ui.invCat]);
  if (key === invKey) return;
  invKey = key;
  const counts = {};
  const rows = inventory.filter(([c, id]) => CAT_TABLE[c] && !(c === 0 && id === 110000) && itemInfo(CAT_TABLE[c], id)); // 110000 = "unarmed" filler
  for (const [k, , f] of INV_CATS) counts[k] = rows.filter(([c, id]) => f(c, goodsType(id))).length;
  $("invcats").innerHTML = "";
  for (const [k, label] of INV_CATS) {
    const b = document.createElement("button");
    b.innerHTML = `${label} <small>${counts[k]}</small>`;
    b.className = ui.invCat === k ? "on" : "";
    b.onclick = () => { ui.invCat = k; saveUi(); renderInventory(); };
    $("invcats").appendChild(b);
  }
  const f = INV_CATS.find((c) => c[0] === ui.invCat)[2];
  const list = rows.filter(([c, id]) => f(c, goodsType(id)) && (!q || itemInfo(CAT_TABLE[c], id).name.toLowerCase().includes(q)))
    .sort((a, b) => a[0] - b[0] || goodsType(a[1]) - goodsType(b[1]) || a[1] - b[1]);
  const g = $("invgrid"); g.innerHTML = "";
  for (const [c, id, n] of list) g.appendChild(slotEl(CAT_TABLE[c], id, false, n));
  if (!list.length) g.innerHTML = '<div class="muted">Nothing found</div>';
}
$("invq").addEventListener("input", renderInventory);
function updateFlasks() {
  const fl = inventory.filter(([c, id]) => c === 4 && ((id >= 1000 && id < 1100) || goodsType(id) === 9));
  $("flasks").innerHTML = fl.map(([c, id, n]) => {
    const it = itemInfo("GoodsName", id);
    return it ? `<span title="${esc(it.name)}">${it.icon != null ? `<img src="icons/${it.icon}.webp">` : ""}<b>${n}</b> ${esc(it.name.replace(/^Flask of /, ""))}</span>` : "";
  }).join("");
}
function updateStain() {
  const st = mineStain(), el = $("stain"), me = myPlayer();
  if (!st) { el.style.display = "none"; return; }
  const dist = me && me.m === st.m ? ` · ${Math.round(Math.hypot(me.x - st.x, me.y - st.y))} m away` : ` · ${mapName(st.m)}`;
  el.innerHTML = `<img src="sprites/MENU_MAP_DropSoul.png">Lost runes: <b>${fmt(st.runes)}</b>${dist}` +
    `<span class="x" title="Already picked up – hide">×</span>`;
  el.querySelector(".x").onclick = (e) => {
    e.stopPropagation(); deaths.stain = null; el.style.display = "none"; dirty = true;
    fetch("/api/stain-clear", { method: "POST" });
  };
  el.style.display = "flex";
  el.onclick = () => { ui.follow = false; syncToggles(); setMaster(st.m); ui.cx = st.x; ui.cy = st.y; ui.scale = Math.max(ui.scale, 0.8); dirty = true; };
}
function gearRow(table, ids) {
  const box = document.createElement("div"); box.className = "slots";
  ids.forEach((id) => box.appendChild(slotEl(table, id)));
  return box;
}
let coopKey = "";
function updateCoopCards() {
  const others = (live.players || []).filter((p) => !p.me);
  const box = $("coopcards"), me = myPlayer();
  const key = JSON.stringify(others.map((p) => [p.name, p.level, p.attrs, p.equip]));
  if (key !== coopKey) {
    coopKey = key;
    box.innerHTML = others.length ? "" : '<div class="muted">No co-op partner connected.</div>';
    for (const p of others) {
      const c = document.createElement("div"); c.className = "card"; c.dataset.name = p.name;
      c.innerHTML = `<div class="hd"><img src="sprites/MENU_MAP_Coop_01.png"><div><div class="n">${esc(p.name)}</div><div class="d">Level ${p.level} · <span class="dist"></span></div></div></div>
        <div class="bar hp"><i></i><span></span></div>`;
      c.querySelector(".hd").onclick = () => { ui.followName = p.name; ui.follow = true; syncToggles(); saveUi(); dirty = true; };
      if (p.attrs) {
        const a = document.createElement("div"); a.className = "attrs";
        a.innerHTML = Object.entries(p.attrs).map(([k, v]) => `<div><span>${k}</span><b>${v}</b></div>`).join("");
        c.appendChild(a);
      }
      const e = p.equip || {};
      if (p.equip) {
        for (const [lbl, table, ids] of [["Right hand", "WeaponName", [e.R1, e.R2, e.R3]], ["Left hand", "WeaponName", [e.L1, e.L2, e.L3]],
          ["Armor", "ProtectorName", [e.Head, e.Chest, e.Hands, e.Legs]],
          ["Talismans", "AccessoryName", [e.Talisman1, e.Talisman2, e.Talisman3, e.Talisman4]]]) {
          const l = document.createElement("div"); l.className = "lbl"; l.textContent = lbl; c.appendChild(l);
          c.appendChild(gearRow(table, ids));
        }
      }
      const n = document.createElement("div"); n.id = ""; n.className = "eqhover"; c.appendChild(n);
      box.appendChild(c);
    }
  }
  for (const p of others) { // live part
    const c = box.querySelector(`.card[data-name="${CSS.escape(p.name)}"]`); if (!c) continue;
    if (p.hp) { c.querySelector(".bar i").style.width = Math.min(100, p.hp[0] / p.hp[1] * 100) + "%"; c.querySelector(".bar span").textContent = `${p.hp[0]} / ${p.hp[1]}`; }
    c.querySelector(".dist").textContent = me && me.m === p.m ? Math.round(Math.hypot(p.x - me.x, p.y - me.y)) + " m away" : mapName(p.m);
  }
}
document.querySelectorAll("#tabs button").forEach((b) => b.onclick = () => { ui.tab = b.dataset.tab; saveUi(); syncTabs(); });
function syncTabs() {
  document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === ui.tab));
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("on", t.id === "tab-" + ui.tab));
}
syncTabs();

function updateParty() {
  const pl = live.players || [];
  const me = myPlayer();
  const others = pl.filter((p) => !p.me);
  // co-op parts only exist while a partner is connected (Seamless Coop or any other co-op)
  document.querySelector('[data-tab="coop"]').style.display = others.length ? "" : "none";
  $("partysec").style.display = others.length ? "" : "none";
  if (!others.length && ui.tab === "coop") { ui.tab = "status"; syncTabs(); }
  const box = $("plist");
  if (!others.length) { box.innerHTML = ""; return; }
  box.innerHTML = "";
  for (const p of pl) {
    const d = document.createElement("div");
    d.className = "pl";
    const dist = me && !p.me ? Math.hypot(p.x - me.x, p.y - me.y) : 0;
    const hp = p.hp ? `<div class="bar hp"><i style="width:${Math.min(100, p.hp[0] / p.hp[1] * 100)}%"></i></div>` : "";
    d.innerHTML = `<img src="sprites/${p.me ? "MENU_MAP_Player_01" : "MENU_MAP_Coop_01"}.png"><div><div class="n">${esc(p.name)} <span class="d">Level ${p.level}</span></div>${hp}<div class="d">${p.me ? "You" : Math.round(dist) + " m away"}</div></div>`;
    d.className += (ui.follow && (ui.followName || myPlayer()?.name) === p.name) ? " on" : "";
    d.title = "Click: map follows " + (p.me ? "you" : p.name);
    d.onclick = () => { ui.followName = p.me ? null : p.name; ui.follow = true; syncToggles(); saveUi(); dirty = true; };
    box.appendChild(d);
  }
}
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

function updateProgress() {
  if (!markers) return;
  const cnt = (list, f = () => true) => { const l = list.filter(f); return [l.filter((m) => flagSet.has(m.flag)).length, l.length]; };
  const rows = [
    ["Sites of Grace discovered", cnt(markers.graces, onMap)],
    ["Items picked up", cnt(markers.items, (m) => m.flag && onMap(m))],
    ["Bosses defeated", cnt(markers.bosses, onMap)],
  ];
  let frag = 0, fragAll = 0;
  for (const [m, bits] of Object.entries(meta.pieces)) {
    if (m === "M10" && !meta.dlc) continue;
    for (const [bit, flag] of Object.entries(bits)) { if (+bit > 15 && m === "M00") continue; fragAll++; if (flagSet.has(+flag)) frag++; }
  }
  rows.push(["Map fragments", [frag, fragAll]]);
  $("prog").innerHTML = rows.map(([k, [a, b]]) => `<div><span>${k}</span><b>${a} / ${b}</b></div>`).join("");
}

// ---------------------------------------------------------------- this session (window open = session)
let sess = null;
function trackSession(s) {
  const st = s.stats, me = myPlayer();
  if (!st || !me || !me.hp) return;
  if (!sess || sess.who !== st.name) sess = { who: st.name, t0: Date.now(), deaths: 0, gained: 0, lost: 0, runes: st.runes, alive: true, base: null };
  const alive = me.hp[0] > 0;
  if (sess.alive && !alive) { sess.deaths++; sess.lost += sess.runes; sess.stain = sess.runes; }
  else if (alive && st.runes > sess.runes) { // level-ups (spending) are not losses; picking the stain back up is no income
    const g = st.runes - sess.runes;
    if (sess.stain && Math.abs(g - sess.stain) <= Math.max(1, sess.stain * 0.005)) { sess.lost -= sess.stain; sess.stain = 0; }
    else sess.gained += g;
  }
  if (alive) sess.runes = st.runes;
  sess.alive = alive;
  if (!sess.base && flagsT) sess.base = new Set(flagSet);
  const key = [Math.floor((Date.now() - sess.t0) / 60000), sess.deaths, sess.gained, flagsT].join("|");
  if (key !== sess.key) { sess.key = key; renderSession(); }
}
function renderSession() {
  if (!sess || !markers) return;
  const fresh = (k) => sess.base ? markers[k].filter((m) => m.flag && flagSet.has(m.flag) && !sess.base.has(m.flag)) : [];
  const min = Math.floor((Date.now() - sess.t0) / 60000), bosses = fresh("bosses");
  const rows = [["Playing for", min < 60 ? min + " min" : Math.floor(min / 60) + " h " + (min % 60) + " min"],
    ["Deaths", sess.deaths], ["Runes earned", fmt(sess.gained)], ["Runes dropped on death", fmt(sess.lost)],
    ["Bosses defeated", bosses.length], ["Items picked up", fresh("items").length], ["Graces discovered", fresh("graces").length]];
  $("sess").innerHTML = rows.map(([k, v]) => `<div><span>${k}</span><b>${v}</b></div>`).join("") +
    bosses.map((b) => `<div><span>✓ ${esc(b.name)}</span><b>${b.runes ? "+" + fmt(b.runes) : ""}</b></div>`).join("");
}

// ---------------------------------------------------------------- view math
let W = 0, H = 0, DPR = 1;
function resize() {
  DPR = window.devicePixelRatio || 1;
  W = cv.clientWidth; H = cv.clientHeight;
  cv.width = Math.round(W * DPR); cv.height = Math.round(H * DPR);
  dirty = true;
}
window.addEventListener("resize", resize);
const toScreen = (x, y) => [(x - ui.cx) * ui.scale + W / 2, (y - ui.cy) * ui.scale + H / 2];
const toMap = (sx, sy) => [(sx - W / 2) / ui.scale + ui.cx, (sy - H / 2) / ui.scale + ui.cy];

// ---------------------------------------------------------------- drawing
function ownedMask() {
  if (ui.reveal) return "ffffffff";
  return (live.owned && live.owned[ui.master]) || "00000000";
}
// own pyramid: z=0 is the game's level 0 (1 map px = 1 tile px), z=k halves resolution k times
function drawPyr(z) {
  const size = 256 << z, mask = ownedMask(), n = Math.ceil(MAP_PX / size);
  const [x0, y0] = toMap(0, 0), [x1, y1] = toMap(W, H);
  const c0 = Math.max(0, Math.floor(x0 / size)), c1 = Math.min(n - 1, Math.floor(x1 / size));
  const r0 = Math.max(0, Math.floor(y0 / size)), r1 = Math.min(n - 1, Math.floor(y1 / size));
  let missing = false;
  for (let c = c0; c <= c1; c++) for (let r = r0; r <= r1; r++) {
    const im = img(`/pyr/${ui.master}/${z}/${c}_${r}/${mask}.webp`);
    if (!ready(im)) { if (!im.bad) missing = true; continue; }
    const [sx, sy] = toScreen(c * size, r * size);
    ctx.drawImage(im, sx, sy, size * ui.scale + 0.6, size * ui.scale + 0.6);
  }
  return missing;
}
function pickZ() {
  const z = Math.floor(Math.log2(1 / (ui.scale * DPR)));
  return Math.max(0, Math.min(6, z));
}

const isDone = (m) => !!(m.flag && flagSet.has(m.flag)); // grace discovered / boss defeated / item picked up
function visible(m) {
  if (m.m !== ui.master || !ui.layers[m.kind]) return false;
  if (m.kind === "items" && !itemOk(m)) return false;
  if (m.kind === "npcs") return ui.view !== "done" && (m.role === "merchant" || ui.scale > 0.25 || isDung(m.m));
  if (m.kind === "points" && !m.flag) return true; // plain map points: always shown (orientation)
  return ui.view === "all" || (ui.view === "done") === isDone(m);
}
// one done/open look for every marker kind: open = vivid + glow, done = grey + gold check
function check(sx, sy, s) {
  ctx.globalAlpha = 1; ctx.filter = "none";
  const x = sx + s * 0.36, y = sy - s * 0.36, r = Math.max(5, s * 0.2);
  ctx.fillStyle = "#1c170e"; ctx.strokeStyle = "#c9a95c"; ctx.lineWidth = 1.5;
  ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fill(); ctx.stroke();
  ctx.strokeStyle = "#ffe7a0"; ctx.lineWidth = Math.max(1.5, r * 0.32);
  ctx.beginPath(); ctx.moveTo(x - r * 0.5, y); ctx.lineTo(x - r * 0.1, y + r * 0.45); ctx.lineTo(x + r * 0.55, y - r * 0.45); ctx.stroke();
}
function glow(sx, sy, r, rgb, a) {
  const g = ctx.createRadialGradient(sx, sy, 0, sx, sy, r);
  g.addColorStop(0, `rgba(${rgb},${a})`); g.addColorStop(1, `rgba(${rgb},0)`);
  ctx.fillStyle = g; ctx.beginPath(); ctx.arc(sx, sy, r, 0, 7); ctx.fill();
}
const GREY = "grayscale(1) brightness(.75)";
let drawn = []; // hit-test list [sx, sy, r, marker]
function drawMarker(m, sx, sy, z) {
  const done = isDone(m);
  let r = 0;
  if (m.kind === "graces") { // discovered: warm glow; not yet: grey ghost with a dashed ring
    const s = Math.max(14, Math.min(40, 80 * z));
    const im = sprite("MENU_MAP_01_Bonfire");
    if (done) glow(sx, sy, s * 0.9, "255,190,80", 0.45);
    else {
      ctx.filter = GREY; ctx.globalAlpha = 0.6;
      ctx.setLineDash([3, 3]); ctx.strokeStyle = "rgba(200,190,170,.7)"; ctx.lineWidth = 1.2;
      ctx.beginPath(); ctx.arc(sx, sy, s * 0.55, 0, 7); ctx.stroke(); ctx.setLineDash([]);
    }
    if (ready(im)) ctx.drawImage(im, sx - s / 2, sy - s / 2, s, s);
    r = s / 2;
  } else if (m.kind === "points") {
    const im = m.icon ? sprite("MENU_MAP_" + (ICON_ALIAS[m.icon] || String(m.icon).padStart(2, "0"))) : null;
    const s = Math.max(18, Math.min(60, 120 * z));
    ctx.globalAlpha = 1;
    if (m.flag && !done) { ctx.filter = GREY; ctx.globalAlpha = 0.6; }
    if (im && ready(im)) {
      const k = s / Math.max(im.naturalWidth, im.naturalHeight);
      ctx.drawImage(im, sx - im.naturalWidth * k / 2, sy - im.naturalHeight * k / 2, im.naturalWidth * k, im.naturalHeight * k);
    } else return; // churches/wells have no icon in the game either (painted into the map art)
    r = s / 2;
  } else if (m.kind === "items") { // lying there: sparkle like in the game; picked up: grey hollow / grey icon
    const big = z > 0.6 || ui.itemFilter !== "all", col = CAT_COLOR[m.cat] || "#e8d49a";
    if (big && m.icon != null) {
      const s = z > 0.6 ? 30 : 24, im = img("icons/" + m.icon + ".webp");
      if (!done) glow(sx, sy, s, "255,236,170", 0.5);
      ctx.fillStyle = "rgba(0,0,0,.55)"; ctx.beginPath(); ctx.arc(sx, sy, s / 2 + 2, 0, 7); ctx.fill();
      if (done) { ctx.filter = GREY; ctx.globalAlpha = 0.5; }
      if (ready(im)) ctx.drawImage(im, sx - s / 2, sy - s / 2, s, s);
      if (done) check(sx, sy, s);
      r = s / 2;
    } else if (done) {
      const s = z > 0.25 ? 4 : 3;
      ctx.globalAlpha = 0.55; ctx.strokeStyle = "#8a8478"; ctx.lineWidth = 1.2;
      ctx.beginPath(); ctx.arc(sx, sy, s, 0, 7); ctx.stroke();
      r = 6;
    } else {
      const s = z > 0.25 ? 6 : 4;
      glow(sx, sy, s * 2.6, "255,236,170", 0.35);
      ctx.fillStyle = col; ctx.strokeStyle = "#000"; ctx.lineWidth = 1.2;
      ctx.beginPath(); ctx.arc(sx, sy, s, 0, 7); ctx.fill(); ctx.stroke();
      r = Math.max(s, 7);
    }
  } else if (m.kind === "npcs") { // merchants gold, other characters muted silver (their spot depends on the quest)
    const merch = m.role === "merchant", s = merch ? Math.max(22, Math.min(34, 60 * z)) : Math.max(16, Math.min(26, 46 * z));
    const im = sprite("MENU_MAP_80");
    if (merch) glow(sx, sy, s * 0.95, "255,200,110", 0.32);
    ctx.fillStyle = "rgba(10,8,5,.7)"; ctx.strokeStyle = merch ? "#c9a95c" : "#9fb3c8"; ctx.lineWidth = 1.5; // ring: tells people from places
    ctx.beginPath(); ctx.arc(sx, sy, s * 0.62, 0, 7); ctx.fill(); ctx.stroke();
    if (!merch) { ctx.filter = "grayscale(.6) brightness(1.2)"; ctx.globalAlpha = 0.9; }
    if (ready(im)) ctx.drawImage(im, sx - s * 0.42, sy - s * 0.42, s * 0.84, s * 0.84);
    ctx.filter = "none"; ctx.globalAlpha = 1;
    if (merch && z > 0.5) {
      ctx.font = "13px Georgia"; ctx.textAlign = "center"; ctx.textBaseline = "top";
      ctx.lineWidth = 3.5; ctx.strokeStyle = "rgba(0,0,0,.85)"; ctx.strokeText(m.name, sx, sy + s / 2 + 1);
      ctx.fillStyle = "#e8d49a"; ctx.fillText(m.name, sx, sy + s / 2 + 1);
    }
    r = s / 2;
  } else if (m.kind === "bosses") { // alive: blood-red aura; defeated: grey skull + gold check
    const s = Math.max(18, Math.min(46, 90 * z));
    const im = sprite("MENU_MAP_Enemy_00");
    if (!done) {
      const pulse = 0.35 + 0.15 * Math.sin(performance.now() / 400);
      glow(sx, sy, s * 1.1, "220,40,30", pulse);
    } else { ctx.filter = GREY; ctx.globalAlpha = 0.55; }
    if (ready(im)) ctx.drawImage(im, sx - s / 2, sy - s / 2, s, s);
    if (done) check(sx, sy, s);
    r = s / 3;
  }
  ctx.globalAlpha = 1; ctx.filter = "none";
  if (m === selected) { // the marker the popup / journal points at
    ctx.strokeStyle = "rgba(0,0,0,.6)"; ctx.lineWidth = 4; ctx.beginPath(); ctx.arc(sx, sy, r + 7, 0, 7); ctx.stroke();
    ctx.strokeStyle = "#ffcf6a"; ctx.lineWidth = 2; ctx.stroke();
  }
  drawn.push([sx, sy, r, m]);
}
const arrow = (m, me) => "↑↗→↘↓↙←↖"[Math.round((Math.atan2(m.x - me.x, me.y - m.y) / (Math.PI / 4) + 8)) % 8];
const dist = (d) => d < 1000 ? Math.round(d) + " m" : (d / 1000).toFixed(1) + " km";
let nearbyKey = "";
function updateNearby(me) { // "what is still missing around me": open graces/bosses/items within 1 km, closest first
  const box = $("nearby");
  const key = me ? `${me.m}|${Math.round(me.x / 15)}|${Math.round(me.y / 15)}|${flagsT}|${ui.itemFilter}` : "";
  if (key === nearbyKey) return;
  nearbyKey = key;
  if (!me || !markers) { box.innerHTML = '<div class="none">No character loaded</div>'; return; }
  const list = [];
  for (const k of ["graces", "bosses", "items"]) for (const m of markers[k]) {
    const p = !isDone(m) && m.flag && (k !== "items" || itemOk(m)) && posOn(m, me.m);
    if (!p) continue;
    const d = Math.hypot(p.x - me.x, p.y - me.y);
    if (d < 1000) list.push([d, m, p]);
  }
  list.sort((a, b) => a[0] - b[0]);
  box.innerHTML = list.length ? "" : '<div class="none">Everything around here is done ✓</div>';
  for (const [d, m, p] of list.slice(0, 40)) {
    const row = document.createElement("div");
    const ic = m.kind === "graces" ? "sprites/MENU_MAP_01_Bonfire.png" : m.kind === "bosses" ? "sprites/MENU_MAP_Enemy_00.png"
      : m.icon != null ? "icons/" + m.icon + ".webp" : "";
    row.innerHTML = `${ic ? `<img src="${ic}" alt="">` : ""}<span></span><b>${arrow(p, me)} ${dist(d)}</b>`;
    row.querySelector("span").textContent = (m.name || kindName(m)) + (p !== m ? "  (in " + p.name + ")" : "");
    row.onclick = () => focusMarker(m);
    box.appendChild(row);
  }
  if (list.length > 40) box.insertAdjacentHTML("beforeend", `<div class="none">… and ${list.length - 40} more</div>`);
}
let next = []; // [kind, marker, dist]
const NEXT_KINDS = [["graces", "Grace"], ["bosses", "Boss"], ["items", "Item"]];
function updateNext() {
  const me = myPlayer(), box = $("next");
  updateNearby(me);
  next = [];
  if (me && markers && ui.view !== "done") for (const [k] of NEXT_KINDS) {
    if (!ui.layers[k]) continue;
    let best = null, bd = Infinity;
    for (const m of markers[k]) {
      const p = !isDone(m) && (k !== "items" || itemOk(m)) && posOn(m, me.m);
      if (!p) continue;
      const d = Math.hypot(p.x - me.x, p.y - me.y);
      if (d < bd) { bd = d; best = m; }
    }
    if (best) next.push([k, best, bd]);
  }
  box.innerHTML = next.length ? "<b>Next open:</b>" : "";
  for (const [k, m, d] of next) {
    const s = document.createElement("span");
    const p = posOn(m, me.m);
    s.textContent = `${NEXT_KINDS.find((n) => n[0] === k)[1]} ${arrow(p, me)} ${dist(d)}` + (p !== m ? " (" + p.name + ")" : "");
    s.title = m.name || "";
    s.onclick = () => focusMarker(m);
    box.appendChild(s);
  }
}
function drawNext() { // dashed golden guide line + ring to each nearest open target
  const me = myPlayer();
  if (!me || me.m !== ui.master || ui.view !== "open") return;
  const [px, py] = toScreen(me.x, me.y), t = performance.now() / 600;
  for (const [, m] of next) {
    const p = posOn(m, ui.master);
    if (!p) continue;
    const [sx, sy] = toScreen(p.x, p.y);
    ctx.beginPath(); ctx.moveTo(px, py); ctx.lineTo(sx, sy);
    ctx.strokeStyle = "rgba(0,0,0,.55)"; ctx.lineWidth = 4; ctx.stroke(); // dark under-stroke: readable on snow too
    ctx.setLineDash([8, 6]); ctx.lineDashOffset = -t * 6;
    ctx.strokeStyle = "rgba(255,207,106,.95)"; ctx.lineWidth = 2; ctx.stroke();
    ctx.setLineDash([]);
    ctx.beginPath(); ctx.arc(sx, sy, 16 + 3 * Math.sin(t), 0, 7);
    ctx.strokeStyle = "rgba(0,0,0,.6)"; ctx.lineWidth = 4.5; ctx.stroke();
    ctx.strokeStyle = "#ffcf6a"; ctx.lineWidth = 2.5; ctx.stroke();
  }
}
function focusMarker(m) {
  ui.follow = false; syncToggles(); setMaster(m.m); ui.cx = m.x; ui.cy = m.y; ui.scale = Math.max(ui.scale, 0.8);
  selected = m; dirty = true;
}
function drawLabels(z) {
  if (z > 0.35) return;
  ctx.font = `${z < 0.1 ? 15 : 18}px Georgia`;
  ctx.textAlign = "center"; ctx.textBaseline = "middle";
  for (const m of markers.labels) { // the big region names of the in-game map
    if (m.m !== ui.master || !m.name || m.m === "M10" && !meta.dlc) continue;
    const [sx, sy] = toScreen(m.x, m.y);
    if (sx < -200 || sy < -50 || sx > W + 200 || sy > H + 50) continue;
    const t = m.name.toUpperCase();
    ctx.font = `${z < 0.1 ? 17 : 21}px Georgia`;
    ctx.lineWidth = 5; ctx.strokeStyle = "rgba(0,0,0,.75)"; ctx.strokeText(t, sx, sy);
    ctx.fillStyle = "#efdcaa"; ctx.fillText(t, sx, sy);
  }
}
function drawPlayers() {
  for (const p of live.players || []) {
    if (p.m !== ui.master) continue;
    const [sx, sy] = toScreen(p.x, p.y);
    const im = sprite(p.me ? "MENU_MAP_Player_01" : "MENU_MAP_Coop_01");
    const s = 54;
    ctx.save();
    ctx.translate(sx, sy);
    if (p.me) {
      const glow = ctx.createRadialGradient(0, 0, 2, 0, 0, 30);
      glow.addColorStop(0, "rgba(255,220,120,.55)"); glow.addColorStop(1, "rgba(255,220,120,0)");
      ctx.fillStyle = glow; ctx.beginPath(); ctx.arc(0, 0, 30, 0, 7); ctx.fill();
    }
    ctx.rotate(p.a || 0);
    if (ready(im)) {
      const k = s / im.naturalHeight;
      ctx.drawImage(im, -im.naturalWidth * k / 2, -s / 2, im.naturalWidth * k, s);
    }
    ctx.restore();
    if (!p.me) {
      ctx.font = "16px Georgia"; ctx.textAlign = "center"; ctx.textBaseline = "top";
      ctx.lineWidth = 4; ctx.strokeStyle = "rgba(0,0,0,.85)"; ctx.strokeText(p.name, sx, sy + 26);
      ctx.fillStyle = "#cfe3ff"; ctx.fillText(p.name, sx, sy + 26);
    }
    drawn.push([sx, sy, 20, { kind: "player", p }]);
  }
}
function drawTrails() {
  if (!ui.trail) return;
  ctx.lineWidth = 3; ctx.lineCap = "round"; ctx.setLineDash([2, 7]);
  for (const p of live.players || []) {
    const t = trails.get(p.name); if (!t || t.length < 2) continue;
    ctx.strokeStyle = p.me ? "rgba(255,214,120,.75)" : "rgba(140,195,255,.75)";
    ctx.beginPath(); let on = false;
    for (const [m, x, y] of t) {
      if (m !== ui.master) { on = false; continue; }
      const [sx, sy] = toScreen(x, y);
      if (on) ctx.lineTo(sx, sy); else { ctx.moveTo(sx, sy); on = true; }
    }
    ctx.stroke();
  }
  ctx.setLineDash([]);
}
function drawOffscreen() { // partner outside the view: arrow at the edge with name + distance
  const me = myPlayer();
  for (const p of live.players || []) {
    if (p.me) continue;
    const [sx, sy] = toScreen(p.x, p.y);
    const other = p.m !== ui.master;
    if (!other && sx > 30 && sy > 70 && sx < W - 30 && sy < H - 40) continue;
    const ang = other ? Math.PI : Math.atan2(sy - H / 2, sx - W / 2);
    const m = 46, ex = Math.max(m, Math.min(W - m, W / 2 + Math.cos(ang) * W)), ey = Math.max(m + 40, Math.min(H - m, H / 2 + Math.sin(ang) * H));
    ctx.save(); ctx.translate(ex, ey); ctx.rotate(ang);
    ctx.fillStyle = "rgba(140,195,255,.95)"; ctx.strokeStyle = "#000"; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.moveTo(18, 0); ctx.lineTo(-10, -12); ctx.lineTo(-4, 0); ctx.lineTo(-10, 12); ctx.closePath(); ctx.fill(); ctx.stroke();
    ctx.restore();
    const dist = me && !other ? ` · ${Math.round(Math.hypot(p.x - me.x, p.y - me.y))} m` : ` · ${mapName(p.m)}`;
    ctx.font = "15px Georgia"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
    const ty = ey + (ey > H / 2 ? -26 : 26);
    ctx.lineWidth = 4; ctx.strokeStyle = "rgba(0,0,0,.85)"; ctx.strokeText(p.name + dist, ex, ty);
    ctx.fillStyle = "#cfe3ff"; ctx.fillText(p.name + dist, ex, ty);
    drawn.push([ex, ey, 22, { kind: "player", p }]);
  }
}
function mineStain() { // stain of the character that is loaded right now
  const st = deaths.stain, name = live.stats && live.stats.name;
  return st && (!st.who || !name || st.who === name) ? st : null;
}
function drawDeaths() {
  const st = mineStain(), t = performance.now() / 1000;
  const put = (m, x, y, text, color, big) => {
    if (m !== ui.master) return;
    const [sx, sy] = toScreen(x, y), im = sprite("MENU_MAP_DropSoul"), s = big ? 44 : 30;
    const glow = ctx.createRadialGradient(sx, sy, 2, sx, sy, s);
    glow.addColorStop(0, `rgba(255,90,50,${0.35 + 0.25 * Math.sin(t * 3)})`); glow.addColorStop(1, "rgba(255,90,50,0)");
    ctx.fillStyle = glow; ctx.beginPath(); ctx.arc(sx, sy, s, 0, 7); ctx.fill();
    if (ready(im)) ctx.drawImage(im, sx - s / 2, sy - s / 2, s, s);
    ctx.font = "15px Georgia"; ctx.textAlign = "center"; ctx.textBaseline = "top";
    ctx.lineWidth = 4; ctx.strokeStyle = "rgba(0,0,0,.85)"; ctx.strokeText(text, sx, sy + s / 2);
    ctx.fillStyle = color; ctx.fillText(text, sx, sy + s / 2);
    drawn.push([sx, sy, s / 2, { kind: "death", text }]);
  };
  if (st) put(st.m, st.x, st.y, fmt(st.runes) + " runes", "#ffb48a", true);
  for (const [n, d] of Object.entries(deaths.partners || {})) put(d.m, d.x, d.y, n + " died", "#cfe3ff", false);
}
function drawNotes() {
  if (!ui.layers.notes) return;
  for (const n of notes) {
    if (n.m !== ui.master) continue;
    const [sx, sy] = toScreen(n.x, n.y);
    const im = sprite("MENU_MAP_memo_" + n.icon);
    if (ready(im)) ctx.drawImage(im, sx - 18, sy - 18, 36, 36);
    drawn.push([sx, sy, 18, { kind: "note", n }]);
  }
}

// ---------------------------------------------------------------- dungeons
function loadMesh(d) { // navmesh floor plan: one Path2D per 2 m height band (faces come sorted low -> high)
  d.loading = true;
  fetch(`data/dun_${d.key}.json`).then((r) => r.json()).then((j) => {
    const v = j.v, bands = new Map();
    for (const f of j.f) {
      let h = 0;
      for (const i of f) h += v[i * 3 + 2];
      const k = Math.round(h / f.length / 2) * 2;
      let p = bands.get(k);
      if (!p) bands.set(k, p = new Path2D());
      p.moveTo(v[f[0] * 3], v[f[0] * 3 + 1]);
      for (let n = 1; n < f.length; n++) p.lineTo(v[f[n] * 3], v[f[n] * 3 + 1]);
      p.closePath();
    }
    const list = [...bands.entries()].sort((a, b) => a[0] - b[0]);
    d.mesh = { bands: list, lo: list[0][0], hi: list[list.length - 1][0] };
    dirty = true;
  }).catch((e) => { d.loading = false; report("dungeon " + d.key + ": " + e); });
}
function drawDungeon() { // own floor bright, floors below darker, floors above see-through
  const d = DUNG[ui.master];
  if (!d) return;
  if (!d.mesh) { if (!d.loading) loadMesh(d); return; }
  const me = myPlayer(), ref = me && me.m === ui.master ? me.h : null;
  ctx.save();
  ctx.setTransform(DPR * ui.scale, 0, 0, DPR * ui.scale, DPR * (W / 2 - ui.cx * ui.scale), DPR * (H / 2 - ui.cy * ui.scale));
  ctx.lineJoin = "round";
  ctx.strokeStyle = "rgba(0,0,0,.6)"; ctx.lineWidth = 2.5; // soft wall edge
  for (const [, p] of d.mesh.bands) ctx.stroke(p);
  ctx.lineWidth = 0.4; // closes the hairline seams between faces
  for (const [h, p] of d.mesh.bands) {
    let c, a = 1;
    if (ref == null) { const t = (h - d.mesh.lo) / Math.max(1, d.mesh.hi - d.mesh.lo); c = [110 + 95 * t, 96 + 82 * t, 70 + 60 * t]; }
    else if (h - ref > 4) { c = [225, 210, 175]; a = 0.16; }
    else { const t = Math.max(0, Math.min(1, (ref - h - 3) / 30)); c = [204 - 110 * t, 184 - 100 * t, 136 - 74 * t]; }
    ctx.fillStyle = ctx.strokeStyle = `rgba(${c.map(Math.round).join(",")},${a})`;
    ctx.fill(p); if (a === 1) ctx.stroke(p);
  }
  ctx.restore();
}
function dungeonState(d) {
  const open = (k) => d.list.filter((m) => m.kind === k && m.flag && !isDone(m));
  return { bosses: open("bosses"), items: open("items"), graces: open("graces"),
    allBosses: d.list.filter((m) => m.kind === "bosses"), allItems: d.list.filter((m) => m.kind === "items" && m.flag) };
}
function drawDungeonBadges(z) { // world map: what is still waiting inside each cave, at its entrance
  if (isDung(ui.master) || z < 0.045) return;
  for (const d of Object.values(DUNG)) {
    if (d.m !== ui.master) continue;
    const st = dungeonState(d), boss = ui.layers.bosses && st.bosses.length, items = ui.layers.items ? st.items.filter(itemOk).length : 0;
    const open = boss || items;
    if ((ui.view === "open" && !open) || (ui.view === "done" && open)) continue;
    const [sx, sy] = toScreen(d.x, d.y);
    if (sx < -40 || sy < -40 || sx > W + 40 || sy > H + 40) continue;
    let x = sx + 13;
    const y = sy - 15;
    if (boss) {
      glow(x, y, 16, "220,40,30", 0.35 + 0.15 * Math.sin(performance.now() / 400));
      const im = sprite("MENU_MAP_Enemy_00");
      if (ready(im)) ctx.drawImage(im, x - 10, y - 10, 20, 20);
      x += 16;
    }
    if (items) {
      const t = String(items);
      ctx.font = "bold 12px Georgia"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
      const w = Math.max(18, ctx.measureText(t).width + 10);
      ctx.fillStyle = "rgba(20,16,10,.9)"; ctx.strokeStyle = "#e8d49a"; ctx.lineWidth = 1.2;
      ctx.beginPath(); ctx.roundRect(x - 2, y - 9, w, 18, 9); ctx.fill(); ctx.stroke();
      ctx.fillStyle = "#ffe7a0"; ctx.fillText(t, x - 2 + w / 2, y + 1);
    }
    if (!open && (st.allBosses.length || st.allItems.length)) check(sx, sy, 24);
    drawn.push([sx, sy, 18, d]);
  }
}

function frame() {
  if (dirty && markers) {
    dirty = false;
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    ctx.fillStyle = "#0d0b08"; ctx.fillRect(0, 0, W, H);
    ctx.imageSmoothingQuality = "high";
    drawn = [];
    if (isDung(ui.master)) drawDungeon();
    else {
      const [bx0, by0, bx1, by1] = bounds(ui.master);
      ui.cx = Math.max(bx0, Math.min(bx1, ui.cx)); ui.cy = Math.max(by0, Math.min(by1, ui.cy)); // no panning into the void
      const [sx0, sy0] = toScreen(bx0, by0), [sx1, sy1] = toScreen(bx1, by1);
      ctx.save(); ctx.beginPath(); ctx.rect(sx0, sy0, sx1 - sx0, sy1 - sy0); ctx.clip();
      const zz = pickZ();
      drawPyr(6); // whole-map base, always cached
      if (zz < 6) { if (zz < 4) drawPyr(Math.min(6, zz + 2)); drawPyr(zz); }
      ctx.restore();
    }
    const z = ui.scale;
    const pad = 40;
    drawFog();
    for (const k of ["points", "npcs", "graces", "bosses", "items"]) {
      for (const m of markers[k]) {
        if (!visible(m)) continue;
        const [sx, sy] = toScreen(m.x, m.y);
        if (sx < -pad || sy < -pad || sx > W + pad || sy > H + pad) continue;
        if (k === "items" && z < 0.12 && ui.itemFilter === "all") continue; // too dense when zoomed far out
        drawMarker(m, sx, sy, z);
      }
    }
    drawDungeonBadges(z);
    drawLabels(z);
    drawNext();
    drawNotes();
    drawTrails();
    drawEnemies();
    drawDeaths();
    drawPlayers();
    drawOffscreen();
    if (selected) placePopup();
  }
  requestAnimationFrame(frame);
}

// ---------------------------------------------------------------- interaction
let drag = null;
cv.addEventListener("mousedown", (e) => {
  if (e.button !== 0) return;
  drag = { x: e.clientX, y: e.clientY, cx: ui.cx, cy: ui.cy, moved: false };
  cv.classList.add("drag");
});
window.addEventListener("mousemove", (e) => {
  if (drag) {
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 3) {
      drag.moved = true;
      if (ui.follow) { ui.follow = false; syncToggles(); }
    }
    ui.cx = drag.cx - dx / ui.scale; ui.cy = drag.cy - dy / ui.scale; dirty = true;
    return;
  }
  if (e.target !== cv) { $("tooltip").style.display = "none"; return; }
  const h = hit(e.offsetX, e.offsetY), tt = $("tooltip");
  if (h) {
    tt.textContent = label(h); tt.style.display = "block";
    tt.style.left = (e.offsetX + 16) + "px"; tt.style.top = (e.offsetY + 12) + "px";
    cv.style.cursor = "pointer";
  } else { tt.style.display = "none"; cv.style.cursor = ""; }
});
window.addEventListener("mouseup", (e) => {
  if (!drag) return;
  const was = drag; drag = null; cv.classList.remove("drag");
  if (!was.moved && e.target === cv) clickAt(e.offsetX, e.offsetY);
  saveUi();
});
function clickAt(x, y) {
  const h = hit(x, y);
  if (h && h.kind === "player") { ui.followName = h.p.me ? null : h.p.name; ui.follow = true; syncToggles(); }
  selected = h && !["player", "death", "enemy"].includes(h.kind) ? h : null;
  if (!selected) $("popup").style.display = "none";
  dirty = true;
}
// touch (phone / tablet over LAN): one finger pans, two fingers zoom, a tap selects
let pinch = null;
const touchXY = (t) => { const r = cv.getBoundingClientRect(); return [t.clientX - r.left, t.clientY - r.top]; };
cv.addEventListener("touchstart", (e) => {
  e.preventDefault();
  if (e.touches.length === 2) {
    const [a, b] = e.touches;
    pinch = { d: Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY), s: ui.scale }; drag = null;
  } else if (e.touches.length === 1 && !pinch) {
    const t = e.touches[0];
    drag = { x: t.clientX, y: t.clientY, cx: ui.cx, cy: ui.cy, moved: false, at: touchXY(t) };
  }
}, { passive: false });
cv.addEventListener("touchmove", (e) => {
  e.preventDefault();
  if (pinch && e.touches.length === 2) {
    const [a, b] = e.touches;
    ui.scale = Math.max(0.03, Math.min(4, pinch.s * Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY) / pinch.d));
    dirty = true;
  } else if (drag && e.touches.length === 1) {
    const t = e.touches[0], dx = t.clientX - drag.x, dy = t.clientY - drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 8) { drag.moved = true; if (ui.follow) { ui.follow = false; syncToggles(); } }
    if (drag.moved) { ui.cx = drag.cx - dx / ui.scale; ui.cy = drag.cy - dy / ui.scale; dirty = true; }
  }
}, { passive: false });
cv.addEventListener("touchend", (e) => {
  e.preventDefault();
  if (e.touches.length < 2) pinch = null;
  if (!e.touches.length) { if (drag && !drag.moved) clickAt(...drag.at); drag = null; saveUi(); }
}, { passive: false });
cv.addEventListener("wheel", (e) => {
  e.preventDefault();
  const [mx, my] = toMap(e.offsetX, e.offsetY);
  const f = Math.exp(-e.deltaY * 0.0015);
  ui.scale = Math.max(0.03, Math.min(4, ui.scale * f));
  if (!ui.follow) { ui.cx = mx - (e.offsetX - W / 2) / ui.scale; ui.cy = my - (e.offsetY - H / 2) / ui.scale; }
  dirty = true; saveUi();
}, { passive: false });
cv.addEventListener("dblclick", (e) => {
  const [mx, my] = toMap(e.offsetX, e.offsetY);
  ui.scale = Math.min(4, ui.scale * 2); ui.cx = mx; ui.cy = my; ui.follow = false; syncToggles(); dirty = true;
});
cv.addEventListener("contextmenu", (e) => { // own map notes like the in-game stamps
  e.preventDefault();
  const h = hit(e.offsetX, e.offsetY);
  if (h && h.kind === "note") notes = notes.filter((n) => n !== h.n);
  else {
    const [x, y] = toMap(e.offsetX, e.offsetY);
    const icon = String(20 + (notes.length % 10));
    notes.push({ m: ui.master, x, y, icon });
  }
  localStorage.setItem("erc-notes", JSON.stringify(notes));
  dirty = true;
});
window.addEventListener("keydown", (e) => {
  if (e.target.tagName === "INPUT") return;
  if (e.key === "v" || e.key === "V") { // cycle All -> Open -> Done
    ui.view = { all: "open", open: "done", done: "all" }[ui.view] || "all"; syncToggles(); updateNext(); dirty = true; saveUi();
  }
  if (e.key === "f" || e.key === "F") { ui.follow = !ui.follow; ui.followName = null; syncToggles(); dirty = true; saveUi(); }
  if (e.key === "+") { ui.scale = Math.min(4, ui.scale * 1.4); dirty = true; }
  if (e.key === "-") { ui.scale = Math.max(0.03, ui.scale / 1.4); dirty = true; }
});

function hit(sx, sy) {
  let best = null, bd = 1e9;
  for (let i = drawn.length - 1; i >= 0; i--) {
    const [x, y, r, m] = drawn[i];
    const d = Math.hypot(x - sx, y - sy);
    if (d <= Math.max(r, 8) && d < bd) { bd = d; best = m; }
  }
  return best;
}
function label(m) {
  if (m.kind === "player") return `${m.p.name} (level ${m.p.level}) – click: map follows`;
  if (m.kind === "note") return "Note – right-click removes it";
  if (m.kind === "death") return m.text;
  if (m.kind === "enemy") return `${m.name} · ${fmt(m.e.hp)} / ${fmt(m.e.max)} HP`;
  if (m.kind === "dungeon") {
    const st = dungeonState(m), bits = [];
    if (st.bosses.length) bits.push(st.bosses.map((b) => b.name).join(", ") + " alive");
    if (st.items.length) bits.push(st.items.length + " items left");
    return m.name + (bits.length ? ": " + bits.join(", ") : st.allBosses.length || st.allItems.length ? ": all done ✓" : "") + " – click for details";
  }
  return m.name || kindName(m);
}
// ---------------------------------------------------------------- bosses
const DMG = ["Standard", "Slash", "Strike", "Pierce", "Magic", "Fire", "Lightning", "Holy"];
const STATUS = ["Poison", "Scarlet Rot", "Bleed", "Death", "Frost", "Sleep", "Madness"];
// level hint from the boss's area-scaling tier (its HP multiplier); anchors: Margit 1.656 ~ 25, Morgott 4.125 ~ 85, Malenia 7.42 ~ 140
const TIER_LV = [[1, 1], [1.141, 10], [1.281, 15], [1.656, 25], [1.813, 30], [2.266, 40], [2.688, 55], [3.25, 65],
  [3.703, 75], [4.125, 85], [4.844, 100], [5.484, 110], [6.688, 125], [7.203, 135], [7.5, 145]];
function recLevel(t) {
  if (!t) return null;
  for (let i = 1; i < TIER_LV.length; i++) {
    const [a, la] = TIER_LV[i - 1], [b, lb] = TIER_LV[i];
    if (t <= b) return Math.round(la + (lb - la) * Math.max(0, (t - a) / (b - a)));
  }
  return 150;
}
const tipFor = (m) => tips["e" + m.flag] || (m.npc && tips["m" + Math.floor(m.npc / 10000)]) || null;
function bossInfo(m, lb) { // lb = live boss {hp, max} or null (map popup)
  let h = '<div class="binfo">';
  if (lb) {
    const pct = Math.max(0, lb.hp / lb.max);
    h += `<div class="bhp"><div style="width:${(pct * 100).toFixed(1)}%"></div><span>${fmt(lb.hp)} / ${fmt(lb.max)} · ${Math.round(pct * 100)} %</span></div>`;
  }
  const lv = recLevel(m.tier), me = myPlayer(), others = (live.players || []).filter((p) => !p.me);
  const info = [];
  if (m.runes) info.push(`<b>${fmt(m.runes)}</b> runes`);
  if (m.hp && !lb) info.push(`<b>${fmt(m.hp)}</b> HP (solo)`);
  if (lv) {
    const lvls = [me, ...others].filter(Boolean).map((p) => `<span class="${p.level < lv - 10 ? "lo" : "ok"}">${esc(p.name)} ${p.level}</span>`);
    info.push(`recommended level about <b>${Math.max(1, lv - 10)}–${lv + 10}</b>` + (lvls.length ? ` · ${lvls.join(" · ")}` : ""));
  }
  if (info.length) h += `<div class="bmeta">${info.join(" · ")}</div>`;
  if (others.length && lb) h += `<div class="bmeta">In co-op the boss has more HP than solo.</div>`;
  if (m.cut) {
    const top = Math.max(...m.cut), low = Math.min(...m.cut);
    h += '<div class="blabel">DAMAGE TAKEN</div><div class="bchips">' + m.cut.map((c, i) => {
      const cls = c >= 1.05 && c === top ? "weak" : c <= 0.75 || (c === low && c < 0.95) ? "res" : "";
      return `<span class="${cls}">${DMG[i]} ${Math.round(c * 100)} %</span>`;
    }).join("") + "</div>";
  }
  if (m.res) {
    const open = m.res.filter((r) => r < 999), best = open.length ? Math.min(...open) : null;
    h += '<div class="blabel">STATUS EFFECTS</div><div class="bchips">' + m.res.map((r, i) => {
      if (r >= 999) return `<span class="imm">${STATUS[i]} immune</span>`;
      const cls = r === best && r < 400 ? "weak" : r >= 400 ? "res" : "";
      return `<span class="${cls}">${STATUS[i]} ${r < 200 ? "easy" : r < 400 ? "medium" : "hard"}</span>`;
    }).join("") + "</div>";
  } else if (m.human) h += '<div class="bmeta">Human enemy: values depend on their equipment.</div>';
  const t = tipFor(m);
  if (t) {
    if (t.p) h += `<div class="blabel">PHASES</div><div class="btext">${esc(t.p)}</div>`;
    if (t.t) h += `<div class="blabel">TACTICS</div><div class="btext">${esc(t.t)}</div>`;
  }
  return h + "</div>";
}
let bossShown = null, bossWon = null, bossSmall = false, bossHidden = null;
function bossFor(eid) { // live entity -> boss marker (multi-part fights use the next entity ids)
  return markers.bosses.find((b) => b.flag === eid) || markers.bosses.find((b) => eid - b.flag > 0 && eid - b.flag < 4);
}
function updateBossCard(list) {
  const card = $("bosscard"), now = performance.now();
  const ppl = (live.players || []);
  let best = null, bd = Infinity;
  for (const lb of list) {
    if (lb.hp <= 0) continue;
    const m = bossFor(lb.id);
    if (!m) continue;
    const d = Math.min(...ppl.filter((p) => p.m === lb.m).map((p) => Math.hypot(p.x - lb.x, p.y - lb.y)), Infinity);
    const engaged = d < 70 || (lb.hp < lb.max && d < 200); // standing at it, or already fighting it
    if (engaged && d < bd) { bd = d; best = { lb, m }; }
  }
  // the boss we showed just died: short victory banner
  if (bossShown && (!best || best.m !== bossShown.m)) {
    const dead = list.find((x) => bossFor(x.id) === bossShown.m && x.hp <= 0);
    if (dead || (bossShown.m.flag && flagSet.has(bossShown.m.flag))) bossWon = { m: bossShown.m, until: now + 9000 };
    bossShown = null;
  }
  if (best) {
    bossShown = best; bossWon = null;
    // stats/tips of the character actually fought (helpers in multi-enemy fights have their own NpcParam)
    const st = (markers.bossNpc || {})[best.lb.npc];
    const shown = st ? Object.assign({}, best.m, st, { npc: best.lb.npc, name: st.name || best.m.name,
      flag: best.lb.id === best.m.flag ? best.m.flag : -1, runes: best.m.runes }) : best.m;
    if (bossHidden === best.m.flag) { card.style.display = "none"; return; }
    card.className = bossSmall ? "small" : "";
    card.innerHTML = `<span class="x" title="Small / large (click) · right-click: hide">${bossSmall ? "▼" : "▲"}</span>` +
      `<div class="bhead"><span class="bn">${esc(shown.name || "Boss")}</span><span class="bs">${Math.round(bd)} m</span></div>` +
      bossInfo(shown, best.lb);
    const x = card.querySelector(".x");
    x.onclick = () => { bossSmall = !bossSmall; updateBossCard(list); };
    x.oncontextmenu = (e) => { e.preventDefault(); bossHidden = best.m.flag; card.style.display = "none"; };
    card.style.display = "block";
    return;
  }
  if (bossWon && now < bossWon.until) {
    card.className = "won";
    card.innerHTML = `<div class="bhead" style="justify-content:center"><span class="bn">Defeated: ${esc(bossWon.m.name)}</span></div>` +
      (bossWon.m.runes ? `<div class="bmeta"><b>+${fmt(bossWon.m.runes)}</b> runes</div>` : "");
    card.style.display = "block";
    return;
  }
  card.style.display = "none";
}
const kindName = (m) => m.kind === "npcs" ? (m.role === "merchant" ? "Merchant" : m.role === "service" ? "Service" : "Character")
  : ({ graces: "Site of Grace", points: "Place", items: "Item", bosses: "Boss", dungeon: "Dungeon" }[m.kind] || "");
const DUNG_BY_NAME = () => DUNG_BY_NAME.m || (DUNG_BY_NAME.m = Object.fromEntries(Object.values(DUNG).map((d) => [d.name, d])));
function dungeonInfo(d) {
  const st = dungeonState(d), me = myPlayer();
  let h = '<div class="dinfo">';
  for (const b of st.allBosses) h += `<div class="${isDone(b) ? "done" : "open"}">${esc(b.name)}: ${isDone(b) ? "defeated" : "alive"}</div>`;
  if (st.allItems.length) h += `<div class="${st.items.length ? "open" : "done"}">Items: ${st.allItems.length - st.items.length} of ${st.allItems.length} picked up</div>`;
  const gr = d.list.filter((m) => m.kind === "graces");
  if (gr.length) h += `<div class="${st.graces.length ? "open" : "done"}">Grace: ${st.graces.length ? "not discovered yet" : "discovered"}</div>`;
  return h + `<button data-dung="${esc(d.key)}">${me && me.m === d.key ? "Back to the floor plan" : "Open floor plan"}</button></div>`;
}
$("popup").addEventListener("click", (e) => { // the popup is redrawn often: delegate instead of binding per render
  const k = e.target.dataset && e.target.dataset.dung;
  if (k) { selected = null; $("popup").style.display = "none"; ui.follow = false; setMaster(k); syncToggles(); }
});
function placePopup() {
  const m = selected, p = $("popup");
  if (!m || m.kind === "note" || m.m !== ui.master) { p.style.display = "none"; return; }
  const dg = m.kind === "dungeon" ? m : m.kind === "points" && DUNG_BY_NAME()[m.name];
  const [sx, sy] = toScreen(m.x, m.y);
  const done = m.flag && flagSet.has(m.flag);
  const state = { graces: done ? "Discovered" : "Not discovered yet", items: done ? "Picked up" : "Not picked up yet",
    bosses: done ? "Defeated" : "Not defeated yet", points: "" }[m.kind];
  const icon = m.kind === "items" && m.icon != null ? `<img class="ic" src="icons/${m.icon}.webp">` : "";
  const html = `${icon}<div class="t">${esc(m.name || kindName(m))}</div><div class="k">${kindName(m)}</div>` +
    (state ? `<div class="${done ? "done" : "open"}">${state}</div>` : "") +
    (m.kind === "npcs" ? `<div class="k">${esc(regionOf(m))}</div>` + (m.role === "npc" ? '<div class="k">One of the spots this character can stand at, depending on their quest.</div>' : "")
      : m.kind === "dungeon" ? "" : `<div class="k">Height ${m.h != null ? Math.round(m.h) : "–"} · Flag ${m.flag || "–"}</div>`) +
    (m.kind === "bosses" ? bossInfo(m, null) : "") + (dg ? dungeonInfo(dg) : "");
  if (html !== p.dataset.html) { p.innerHTML = html; p.dataset.html = html; } // rebuilding every frame swallows clicks
  p.style.display = "block";
  const w = p.offsetWidth, h = p.offsetHeight;
  p.style.left = Math.max(8, Math.min(W - w - 8, sx - w / 2)) + "px";
  p.style.top = Math.max(60, sy - h - 24) + "px";
}

// ---------------------------------------------------------------- item filter (one kind of item, open ones first)
const gname = (id) => ((names.GoodsName || {})[id] || [])[0] || "";
const GN = (re) => (c, id) => c === 1 && re.test(gname(id)); // item lot category 1 = goods
const GT = (...t) => (c, id) => c === 1 && t.includes(goodsType(id));
const ITEM_FILTERS = [
  ["all", "All items"],
  ["seed", "Golden Seeds", GN(/^Golden Seed$/)],
  ["tear", "Sacred Tears", GN(/^Sacred Tear$/)],
  ["smith", "Smithing Stones", GN(/^(Ancient Dragon )?Smithing Stone/)],
  ["somber", "Somber Smithing Stones", GN(/^Somber/)],
  ["glove", "Gloveworts", GN(/^(Great )?(Grave|Ghost) Glovewort/)],
  ["bell", "Bell Bearings", GN(/Bell Bearing/)],
  ["ash", "Spirit Ashes", GT(7, 8)],
  ["crystal", "Crystal Tears", GT(10)],
  ["spell", "Sorceries and Incantations", GT(5, 16, 17, 18)],
  ["tal", "Talismans", (c) => c === 4],
  ["wpn", "Weapons", (c) => c === 2],
  ["arm", "Armor", (c) => c === 3],
  ["aow", "Ashes of War", (c) => c === 5],
  ["key", "Stonesword Keys", GN(/^Stonesword Key$/)],
  ["larva", "Larval Tears", GN(/^Larval Tear$/)],
  ["up", "Memory Stones and Talisman Pouches", GN(/^(Memory Stone|Talisman Pouch)$/)],
  ["cook", "Cookbooks", GN(/Cookbook/)],
  ["scroll", "Prayerbooks and Scrolls", GN(/Prayerbook|Scroll$|Codex|Principia/)],
  ["whet", "Whetblades", GN(/Whetblade$/)],
  ["map", "Map Fragments", GN(/^Map: /)],
];
const itemOk = (m) => ui.itemFilter === "all" || (m.tags && m.tags.has(ui.itemFilter));
function buildItemFilter() {
  $("ifbtn").onclick = (e) => { e.stopPropagation(); $("ifmenu").classList.toggle("on"); updateItemFilter(); };
  document.addEventListener("click", (e) => { if (!$("ifwrap").contains(e.target)) $("ifmenu").classList.remove("on"); });
  updateItemFilter();
}
let ifKey = "";
function updateItemFilter() {
  if (!markers) return;
  const f = ITEM_FILTERS.find((x) => x[0] === ui.itemFilter);
  $("ifbtn").innerHTML = ui.itemFilter === "all" ? "Items: all" : `Items: <b>${esc(f[1])}</b>`;
  $("ifbtn").classList.toggle("on", ui.itemFilter !== "all");
  const key = flagsT + "|" + ui.itemFilter;
  if (key === ifKey || !$("ifmenu").classList.contains("on")) return;
  ifKey = key;
  const rows = ITEM_FILTERS.map(([k, label]) => {
    const list = markers.items.filter((m) => m.flag && onMap(m) && (k === "all" || m.tags.has(k)));
    const open = list.filter((m) => !isDone(m)).length, first = list.find((m) => m.icon != null);
    if (!list.length) return "";
    return `<div class="ifrow${k === ui.itemFilter ? " on" : ""}" data-if="${k}">` +
      `<span class="ic">${first && k !== "all" ? `<img src="icons/${first.icon}.webp" alt="">` : ""}</span>` +
      `<span class="nm">${esc(label)}</span><span class="ct">${open ? `<b>${open}</b> left` : "all found"} · ${list.length}</span></div>`;
  });
  $("ifmenu").innerHTML = '<div class="ifcap">Show on the map</div>' + rows.join("");
  $("ifmenu").querySelectorAll("[data-if]").forEach((r) => r.onclick = () => {
    ui.itemFilter = r.dataset.if; ui.layers.items = true; saveUi(); syncToggles();
    $("ifmenu").classList.remove("on"); ifKey = ""; nearbyKey = ""; updateItemFilter(); updateNext(); dirty = true;
  });
}

// ---------------------------------------------------------------- journal: bosses / dungeons / NPCs by region
function buildJournal() {
  document.querySelectorAll("[data-jr]").forEach((b) => b.onclick = () => { ui.jr = b.dataset.jr; saveUi(); renderJournal(true); });
  $("jrdone").onclick = () => { ui.jrHide = !ui.jrHide; saveUi(); renderJournal(true); };
  document.querySelector('[data-tab="jr"]').addEventListener("click", () => renderJournal(true));
  $("jrlist").addEventListener("click", (e) => {
    const r = e.target.closest("[data-i]");
    if (!r) return;
    let m = jrRows[+r.dataset.i];
    if (Array.isArray(m)) { // a character with several spots: each click shows the next one
      const i = (m.i = ((m.i ?? -1) + 1) % m.length);
      r.querySelector(".lv").textContent = `${i + 1} of ${m.length} · ${regionOf(m[i])}`;
      m = m[i];
    }
    if (m.kind === "dungeon") { selected = null; ui.follow = false; setMaster(m.key); syncToggles(); }
    else focusMarker(m);
    setSheet(false);
  });
}
let jrRows = [], jrKey = "";
function groupByRegion(list) { // [[region, [markers]]] in the order you meet the regions (lowest level first)
  const g = new Map();
  for (const m of list) { const r = regionOf(m); if (!g.has(r)) g.set(r, []); g.get(r).push(m); }
  return [...g.entries()];
}
function renderJournal(force) {
  if (!markers || ui.tab !== "jr") return;
  const key = [flagsT, ui.jr, ui.jrHide].join("|");
  if (!force && key === jrKey) return;
  jrKey = key;
  document.querySelectorAll("[data-jr]").forEach((b) => b.classList.toggle("on", b.dataset.jr === ui.jr));
  $("jrdone").classList.toggle("on", ui.jrHide);
  $("jrdone").style.display = ui.jr === "npcs" ? "none" : "";
  jrRows = [];
  const row = (m, html, done) => { jrRows.push(m); return `<div class="jrrow${done ? " done" : ""}" data-i="${jrRows.length - 1}">${html}</div>`; };
  const head = (name, a, b) => `<div class="jrreg"><span>${esc(name)}</span>${b != null ? `<b>${a} / ${b}</b>` : ""}</div>`;
  let html = "", sum = "";
  if (ui.jr === "bosses") {
    const all = markers.bosses.filter((m) => onMap(m) && m.flag);
    const seen = new Set(), list = all.filter((m) => !seen.has(m.flag) && seen.add(m.flag)); // one row per fight
    const groups = groupByRegion(list).map(([r, l]) => [r, l, Math.min(...l.map((m) => recLevel(m.tier) || 999))]).sort((a, b) => a[2] - b[2]);
    const done = list.filter(isDone).length;
    sum = `<b>${done}</b> of ${list.length} bosses defeated`;
    for (const [r, l] of groups) {
      const d = l.filter(isDone).length;
      if (ui.jrHide && d === l.length) continue;
      html += head(r, d, l.length);
      for (const m of l.sort((a, b) => (recLevel(a.tier) || 999) - (recLevel(b.tier) || 999))) {
        if (ui.jrHide && isDone(m)) continue;
        const lv = recLevel(m.tier), where = isDung(m.m) ? mapName(m.m) : "";
        html += row(m, `<img src="sprites/MENU_MAP_Enemy_00.png" alt=""><span class="nm">${esc(m.name)}${where ? `<small>${esc(where)}</small>` : ""}</span>` +
          `<span class="lv">${lv ? "Lv " + Math.max(1, lv - 10) + "–" + (lv + 10) : ""}</span><span class="rn">${m.runes ? fmt(m.runes) : ""}</span>`, isDone(m));
      }
    }
  } else if (ui.jr === "dungeons") {
    const list = Object.values(DUNG).filter((d) => d.m && (d.m !== "M10" || meta.dlc) && (d.list.length));
    let full = 0;
    const groups = groupByRegion(list).sort((a, b) => a[0].localeCompare(b[0]));
    const rowsOf = (d) => {
      const st = dungeonState(d), done = !st.bosses.length && !st.items.length && !st.graces.length;
      return { st, done };
    };
    for (const d of list) if (rowsOf(d).done) full++;
    sum = `<b>${full}</b> of ${list.length} dungeons cleared`;
    for (const [r, l] of groups) {
      const d0 = l.filter((d) => rowsOf(d).done).length;
      if (ui.jrHide && d0 === l.length) continue;
      html += head(r, d0, l.length);
      for (const d of l.sort((a, b) => a.name.localeCompare(b.name))) {
        const { st, done } = rowsOf(d);
        if (ui.jrHide && done) continue;
        const it = st.allItems.length, got = it - st.items.length;
        const boss = st.allBosses.length ? `<span class="bs ${st.bosses.length ? "open" : "ok"}" title="${esc(st.allBosses.map((b) => b.name).join(", "))}"></span>` : '<span class="bs none"></span>';
        html += row(d, `${boss}<span class="nm">${esc(d.name)}</span><span class="it${it && got === it ? " ok" : ""}">${it ? got + " / " + it : ""}</span>`, done);
      }
    }
  } else {
    const list = markers.npcs.filter(onMap);
    sum = "Every spot a character can stand at. Most characters move as their quest goes on.";
    const merch = list.filter((m) => m.role !== "npc").sort((a, b) => a.name.localeCompare(b.name));
    html += head("Merchants and services");
    for (const m of merch) html += row(m, `<img src="sprites/MENU_MAP_80.png" alt=""><span class="nm">${esc(m.name)}</span><span class="lv">${esc(regionOf(m))}</span>`);
    const byName = new Map();
    for (const m of list.filter((m) => m.role === "npc")) { if (!byName.has(m.name)) byName.set(m.name, []); byName.get(m.name).push(m); }
    html += head("Characters");
    for (const [n, l] of [...byName.entries()].sort((a, b) => a[0].localeCompare(b[0]))) {
      const regs = [...new Set(l.map(regionOf))];
      html += row(l.length > 1 ? l : l[0], `<img class="dim" src="sprites/MENU_MAP_80.png" alt=""><span class="nm">${esc(n)}</span>` +
        `<span class="lv" title="${esc(regs.join(", "))}">${l.length > 1 ? l.length + " spots" : esc(regs[0])}</span>`);
    }
  }
  $("jrsum").innerHTML = sum;
  $("jrlist").innerHTML = html || '<div class="muted">Nothing left here.</div>';
}

// ---------------------------------------------------------------- explored ground (recorded by the server, per character)
const FOG_R = 3; // brush radius in cells
let fogWho = null, fog = {};
const fogCell = (m) => isDung(m) ? 4 : 16; // metres per cell, same as tools/explored.py
function fogMap(m) {
  if (fog[m]) return fog[m];
  let ox = 0, oy = 0, w = MAP_PX, h = MAP_PX;
  if (isDung(m)) { const d = DUNG[m]; if (!d) return null; [ox, oy] = [d.b[0] - 40, d.b[1] - 40]; w = d.b[2] - d.b[0] + 80; h = d.b[3] - d.b[1] + 80; }
  const c = fogCell(m), cv2 = document.createElement("canvas");
  cv2.width = Math.ceil(w / c); cv2.height = Math.ceil(h / c);
  return (fog[m] = { n: 0, busy: false, cv: cv2, ox, oy, c, seeded: new Set() });
}
const BRUSH = (() => {
  const b = document.createElement("canvas"); b.width = b.height = 32;
  const g = b.getContext("2d"), gr = g.createRadialGradient(16, 16, 0, 16, 16, 16);
  gr.addColorStop(0, "rgba(255,255,255,1)"); gr.addColorStop(0.55, "rgba(255,255,255,.8)"); gr.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = gr; g.fillRect(0, 0, 32, 32); return b;
})();
function fogPaint(f, k) {
  const cx = Math.floor(k / 65536) - 32768, cy = (k % 65536) - 32768;
  f.cv.getContext("2d").drawImage(BRUSH, cx - f.ox / f.c - FOG_R, cy - f.oy / f.c - FOG_R, FOG_R * 2 + 1, FOG_R * 2 + 1);
}
// a character played before Eldenmuni: what the game's flags say you found counts as explored too
const SEED_R = { graces: 140, bosses: 70, items: 35 }; // metres
function fogSeed(f, m) {
  const g = f.cv.getContext("2d");
  for (const k of ["graces", "bosses", "items"]) for (const x of markers[k]) {
    if (x.m !== m || !x.flag || f.seeded.has(x.flag) || !flagSet.has(x.flag)) continue;
    f.seeded.add(x.flag);
    const r = SEED_R[k] / f.c;
    g.drawImage(BRUSH, (x.x - f.ox) / f.c - r, (x.y - f.oy) / f.c - r, 2 * r, 2 * r);
  }
}
function syncFog(ex) { // fetch only the cells added since the last fetch, for the map on screen
  if (!ex || !ui.fog) return;
  if (ex.who !== fogWho) { fogWho = ex.who; fog = {}; }
  const m = ui.master, f = fogMap(m), n = ex.n[m] || 0;
  if (f && f.seedT !== flagsT) { f.seedT = flagsT; fogSeed(f, m); dirty = true; }
  if (!f || f.busy || n <= f.n) return;
  f.busy = true;
  fetch(`/api/explored?who=${encodeURIComponent(fogWho)}&m=${encodeURIComponent(m)}&from=${f.n}`).then((r) => r.json()).then((cells) => {
    if (fog[m] !== f) return; // character changed meanwhile
    for (const k of cells) fogPaint(f, k);
    f.n += cells.length; dirty = true;
  }).catch((e) => report("explored: " + e)).finally(() => { f.busy = false; });
}
let fogTmp = null;
function drawFog() { // dim everything this character has not walked through; the walked part stays clear with soft edges
  if (!ui.fog || !fogWho) return;
  if (!fogTmp || fogTmp.width !== cv.width || fogTmp.height !== cv.height) {
    fogTmp = document.createElement("canvas"); fogTmp.width = cv.width; fogTmp.height = cv.height;
  }
  const t = fogTmp.getContext("2d"), f = fog[ui.master];
  t.globalCompositeOperation = "source-over"; t.clearRect(0, 0, fogTmp.width, fogTmp.height);
  t.fillStyle = "rgba(6,5,3,.74)"; t.fillRect(0, 0, fogTmp.width, fogTmp.height);
  if (f) {
    t.globalCompositeOperation = "destination-out"; t.imageSmoothingEnabled = true; t.imageSmoothingQuality = "high";
    const [sx, sy] = toScreen(f.ox, f.oy), k = f.c * ui.scale * DPR;
    t.drawImage(f.cv, sx * DPR, sy * DPR, f.cv.width * k, f.cv.height * k);
  }
  ctx.save(); ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.drawImage(fogTmp, 0, 0); ctx.restore();
}

// ---------------------------------------------------------------- live enemies around you
function drawEnemies() {
  if (!ui.layers.enemies || !live.enemies) return;
  const me = myPlayer(), z = ui.scale, s = Math.max(2.5, Math.min(6, 9 * z));
  for (const e of live.enemies) {
    if (e.m !== ui.master) continue;
    const [sx, sy] = toScreen(e.x, e.y);
    if (sx < -10 || sy < -10 || sx > W + 10 || sy > H + 10) continue;
    const nm = (markers.npcNames || {})[e.npc], other = me && isDung(e.m) && Math.abs(e.h - me.h) > 6; // other floor
    ctx.globalAlpha = other ? 0.35 : 1;
    ctx.fillStyle = nm ? "#d8cdb4" : "#c8402c"; ctx.strokeStyle = "#000"; ctx.lineWidth = 1.3;
    ctx.beginPath(); ctx.arc(sx, sy, s, 0, 7); ctx.fill(); ctx.stroke();
    if (e.hp < e.max && z > 0.3) { // damaged: health ring
      ctx.strokeStyle = "rgba(0,0,0,.7)"; ctx.lineWidth = 3; ctx.beginPath(); ctx.arc(sx, sy, s + 3, 0, 7); ctx.stroke();
      ctx.strokeStyle = "#e05a3c"; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(sx, sy, s + 3, -Math.PI / 2, -Math.PI / 2 + 2 * Math.PI * Math.max(0, e.hp / e.max)); ctx.stroke();
    }
    ctx.globalAlpha = 1;
    drawn.push([sx, sy, s + 3, { kind: "enemy", e, name: nm || "Enemy" }]);
  }
}

// ---------------------------------------------------------------- phone / tablet over the local network
function syncLan(l) {
  const b = $("lanbox");
  if (!b.classList.contains("on")) return;
  const key = JSON.stringify(l);
  if (b.dataset.key === key) return;
  b.dataset.key = key;
  b.innerHTML = l.on
    ? `<p>Open this address on your phone or tablet. It has to be in the same Wi-Fi as this PC.</p><div class="url">${esc(l.url)}</div>` +
      `<p class="k">Windows may ask once whether Python may use the network: allow it for private networks.</p>` +
      `<button data-lan="0">Turn off</button>`
    : `<p>Show the map on a phone or tablet in your home network. Off by default; while it is on, every device in your network can open the map (it only reads).</p>` +
      (l.error ? `<p class="bad">${esc(l.error)}</p>` : "") + `<button data-lan="1">Turn on</button>`;
}
$("lanbtn").onclick = () => { $("lanbox").classList.toggle("on"); $("lanbox").dataset.key = ""; if (live.lan) syncLan(live.lan); };
$("lanbox").addEventListener("click", (e) => {
  const v = e.target.dataset && e.target.dataset.lan;
  if (v == null) return;
  fetch("/api/lan", { method: "POST", body: v }).then((r) => r.json()).then((l) => { live.lan = l; $("lanbox").dataset.key = ""; syncLan(l); });
});
// narrow screens (phone): the side panel becomes a sheet over the map
const narrow = matchMedia("(max-width: 900px)");
const syncNarrow = () => { document.body.classList.toggle("narrow", narrow.matches); resize(); };
narrow.addEventListener("change", syncNarrow);
const setSheet = (open) => { document.body.classList.toggle("sideopen", open); $("sidebtn").textContent = open ? "Map" : "Status"; };
$("sidebtn").onclick = () => setSheet(!document.body.classList.contains("sideopen"));

// ---------------------------------------------------------------- search
$("search").addEventListener("input", () => {
  const q = $("search").value.trim().toLowerCase(), box = $("results");
  if (q.length < 2) { box.style.display = "none"; return; }
  const res = [];
  for (const k of ["graces", "bosses", "npcs", "points", "items"]) for (const m of markers[k]) {
    if (!onMap(m)) continue;
    if (m.name && m.name.toLowerCase().includes(q)) res.push(m);
    if (res.length > 80) break;
  }
  box.innerHTML = "";
  for (const m of res) {
    const d = document.createElement("div");
    const done = m.flag && flagSet.has(m.flag);
    d.innerHTML = `${esc(m.name)} <small>· ${kindName(m)} · ${mapName(m.m)}${done ? " · ✓" : ""}</small>`;
    d.onclick = () => { focusMarker(m); box.style.display = "none"; };
    box.appendChild(d);
  }
  box.style.display = res.length ? "block" : "none";
});

resize();
syncNarrow();
boot();
