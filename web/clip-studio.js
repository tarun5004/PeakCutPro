// Derived from haziqahmedqasmi/PeakCut at 9ba57479.
// Copyright (c) 2026 PeakCut contributors. MIT, see LICENSE.
const HK_SPEED = {quick: .25, normal: .45, slow: .8};
// steps: share of the time from, to; moved from, to (px of the 1920 frame); size from, to; hidden from, to
const HK_IN = {fade: [[0, 1, 0, 0, 1, 1, 1, 0]], pop: [[0, .65, 0, 0, .3, 1.1, 1, 0], [.65, 1, 0, 0, 1.1, 1, 0, 0]], zoom: [[0, 1, 0, 0, 1.5, 1, 1, 0]],
  down: [[0, 1, -120, 0, 1, 1, 1, 0]], up: [[0, 1, 120, 0, 1, 1, 1, 0]],
  bounce: [[0, .55, -220, 0, 1, 1, 1, 0], [.55, .77, 0, -38, 1, 1, 0, 0], [.77, 1, -38, 0, 1, 1, 0, 0]]};
const HK_OUT = {fade: [[0, 1, 0, 0, 1, 1, 0, 1]], pop: [[0, .35, 0, 0, 1, 1.1, 0, 0], [.35, 1, 0, 0, 1.1, .3, 0, 1]], zoom: [[0, 1, 0, 0, 1, 1.4, 0, 1]],
  up: [[0, 1, 0, -120, 1, 1, 0, 1]], down: [[0, 1, 0, 120, 1, 1, 0, 1]]};
const hookMoves = h => !!h && ((h.in || "fade") !== "fade" && (h.in || "fade") !== "none" || (h.out || "none") !== "none");
function hookAt(h, t, dur = 10, nw = 4) {
  const base = HK_SPEED[h.speed] || HK_SPEED.quick, kind = h.in || "fade";
  const tin = kind === "none" ? 0 : kind === "bounce" ? base * 1.5 : kind === "words" ? Math.max(base, nw * base * .4) : base;
  let out = null; const at = Math.max(Number(h.after ?? 4), tin + .3);
  if ((h.out || "none") !== "none" && at + base < dur - .05) out = at;
  const step = (list, f) => { const st = list.find(x => f >= x[0] && f < x[1]) || list[list.length - 1], u = Math.min(1, Math.max(0, (f - st[0]) / ((st[1] - st[0]) || 1)));
    const l = (a, b) => a + (b - a) * u; return {dy: l(st[2], st[3]), s: l(st[4], st[5]), op: 1 - l(st[6], st[7])}; };
  let r = {dy: 0, s: 1, op: 1, words: null};
  if (out != null && t >= out) r = t - out >= base ? {dy: 0, s: 1, op: 0} : step(HK_OUT[h.out], (t - out) / base);
  else if (t < tin && kind === "words") r = {dy: 0, s: 1, op: 1, box: Math.min(1, t / (tin * .4)), words: t / (tin / nw)};
  else if (t < tin && HK_IN[kind]) r = step(HK_IN[kind], t / tin);
  return r;
}
// the preview shows it over and over: comes in, stays a while (or until it goes), goes out, a short wait
function hookLoop(h, nw) {
  const base = HK_SPEED[h.speed] || HK_SPEED.quick, kind = h.in || "fade";
  const tin = kind === "none" ? 0 : kind === "bounce" ? base * 1.5 : kind === "words" ? Math.max(base, nw * base * .4) : base;
  return (h.out || "none") !== "none" ? Math.max(Number(h.after ?? 4), tin + .3) + base + 1 : tin + 2.2;
}
function hookPlace(h) {
  const side = h.align === "left" || h.align === "right";
  return (h.align === "left" ? "left:5.9%;right:auto;text-align:left;" : h.align === "right" ? "left:auto;right:5.9%;text-align:right;" : "")
    + (side || h.rot ? `transform:translate(${side ? "0" : "-50%"},-50%)${h.rot ? ` rotate(${-h.rot}deg)` : ""};` : "")
    + (h.r != null ? `border-radius:${(h.r / 10.8).toFixed(2)}cqw;` : "");
}
// The Studio's own wheel handling is listened for only while the Studio is open
function stuWheel(fn) { (stuWheel.list ||= []).push(fn); }
(() => {
  let on = false;
  const sync = () => {
    const want = $("#app").classList.contains("studio");
    if (want === on) return;
    on = want;
    (stuWheel.list || []).forEach(fn => want ? document.addEventListener("wheel", fn, {passive: false}) : document.removeEventListener("wheel", fn, {passive: false}));
  };
  new MutationObserver(sync).observe($("#app"), {attributes: true, attributeFilter: ["class"]});
  setTimeout(sync, 0);
})();
document.addEventListener("change", e => { const k = e.target.dataset?.stugf; if (!k) return; (S.stu.gf ||= {cr: "", camp: ""})[k] = e.target.value; stuGalPaint(); });
// ================================================================ Studio
// A made clip edited further: background music for now. The clip plays as it came out of the clipper (its plain
// copy once the Studio has worked on it), the song plays beside it in the browser, and Export draws it on the server.
S.stu ||= {jid: null, cid: null, q: "", tool: "clips", sel: "video", d: null, lib: null, mtab: "library"};
const STU_M0 = {vol: 35, duck: 100, at: 0, fade_in: 0.5, fade_out: 1.5};
// the tools down the left, as an editor has them
const STU_TOOLS = [["clips", "film", "Clips"], ["text", "chat", "Text"], ["style", "palette", "Brand kit"], ["music", "radio", "Music"], ["sounds", "play", "Sounds"],
  ["effects", "eye", "Effects"], ["crop", "scissors", "Crop"], ["stickers", "plusc", "Pictures"]];
// effects: what they're called, how long they start, their colour on the timeline
const STU_FX = {zoom: ["Zoom punch", 0.8, "Grows the picture for a moment, then back"], shake: ["Shake", 0.6, "A quick camera shake"],
  flash: ["Flash", 0.3, "A white flash"], slow: ["Slow motion", 1.5, "Plays at half speed"], fast: ["Speed up", 2, "Plays one and a half times as fast"]};
// colour looks: the browser's version of what the server draws (studio/clipstudio.py LOOKS)
const STU_LOOKS = [["none", "None", ""], ["warm", "Warm", "sepia(.18) saturate(1.15) hue-rotate(-8deg)"], ["cool", "Cool", "saturate(1.05) hue-rotate(12deg) brightness(1.02)"],
  ["bw", "Black & white", "grayscale(1) contrast(1.08)"], ["vivid", "Vivid", "saturate(1.45) contrast(1.06)"], ["vintage", "Vintage", "sepia(.75) saturate(.85) contrast(.95)"],
  ["punchy", "Punchy", "contrast(1.18) saturate(1.2) brightness(.98)"]];
const stuLookCss = k => (STU_LOOKS.find(x => x[0] === k) || STU_LOOKS[0])[2];
function stuClips() {
  const out = [];
  for (const j of S.jobs) for (const c of j.clips || []) if (c.file && ["done", "rendering", "queued"].includes(c.status)) out.push([j, c]);
  return out.sort((a, b) => (b[1].made_at || b[0].created || 0) - (a[1].made_at || a[0].created || 0));
}
function stuCur() {
  const j = jobOf(S.stu.jid), c = j?.clips.find(x => x.id === S.stu.cid);
  return c ? [j, c] : [null, null];
}
const stuHasSong = c => !!(c?.studio?.music_file || c?.studio?.music_lib);
// what's being edited: the clip's Studio settings as saved (and its captions and heading, once its layers are
// here), changed here until Save
const stuLayerKey = (jid, c) => `${jid}/${c?.id}:${c?.version}`;
const stuLayOk = c => S.stu.lay?.key === stuLayerKey(S.stu.jid, c) && S.stu.lay.state === "ready";
function stuDraft(c) {
  const st = c?.studio || {}, L = S.stu.lay, ok = stuLayOk(c), lk = stuLook(c), over = !!(st.over && st.words);
  const D = {music: stuHasSong(c) ? {...STU_M0, ...(st.music || {})} : null, sounds: (st.sounds || []).map(x => ({...x})),
          effects: (st.effects || []).map(x => ({...x})), look: st.look || "none",
          own: st.own?.vol ?? st.music?.duck ?? 100, cuts: (st.cuts || []).map(x => [...x]), gaps: (st.gaps || []).map(x => [...x]),
          range: st.range && st.range[1] - st.range[0] >= 1 ? [...st.range] : null, frame: {s: 1, x: 0, y: 0, bg: "000000", ...(lk?.frame || {})},
          game_src: lk?.game_src ? {...lk.game_src} : null, splits: [], images: (st.images || []).map(x => ({...x})), after: (st.after || []).map(x => ({...x})),
          texts: (st.texts || []).map(x => ({...x})), capst: lk?.cap ? {...lk.cap} : null, hookst: lk?.hook ? {...lk.hook} : null};
  if (ok) {          // the captions and heading: layers of their own, on the finished clip's clock (moved there from the video's)
    const m = stuMap(c, D), kept = x => m.pieces.some(q => x >= q.a - 0.01 && x < q.b);
    D.words = over ? st.words.map(w => ({...w})) : L.words.filter(w => kept(w.s)).map(w => ({...w, s: +stuOut(m, w.s).toFixed(3), e: +stuOut(m, w.e, true).toFixed(3)}));
    D.hook = over ? st.hook?.text || "" : c.hook || "";
    D.hook_at = over ? st.hook?.at || 0 : +stuOut(m, L.hook_edit?.at || 0).toFixed(2);
    D.hook_after = over ? st.hook?.after ?? 4 : L.hook_edit?.after ?? lk?.hook?.after ?? 4;
    if (!over) {     // the campaign's logo and line: layers here too
      const cp = L.campaign || {};
      if (cp.logo) D.images.push(stuCampLogo(cp.logo, m.total));
      if (cp.note) D.texts.push(stuCampNote(cp.note, m.total, cp.note_box));
      if (cp.watermark) D.texts.push(stuCampWm(cp.watermark, m.total));
    }
  }
  return D;
}
// the campaign's logo where the clip has it (its corner and size), and its line under the heading
const STU_LOGO_BOX = {s: [220, 70], m: [320, 100], l: [420, 130]};
function stuCampLogo(lg, total) {
  const dur = +Math.max(0.5, total).toFixed(2);
  if (lg.box) return {file: "campaign", camp: true, at: 0, dur, x: lg.box.x, y: lg.box.y, w: lg.box.w};     // placed by hand on the campaign
  if (lg.pos === "full") return {file: "campaign", camp: true, at: 0, dur, x: 50, y: 50, w: 100};
  const [bw, bh] = STU_LOGO_BOX[lg.size] || STU_LOGO_BOX.m, q = lg.pos || "tl";
  const x = q[1] === "l" ? 44 + bw / 2 : q[1] === "r" ? 1080 - 44 - bw / 2 : 540, y = q[0] === "t" ? 56 + bh / 2 : 1920 - 300 - bh / 2;
  return {file: "campaign", camp: true, at: 0, dur, x: +(x / 10.8).toFixed(2), y: +(y / 19.2).toFixed(2), w: +(bw / 10.8).toFixed(2)};
}
function stuCampNote(note, total, box) {
  const y = box ? box.y : (((S.stu.lay || {}).hook_y || 300) + 150) / 19.2;
  return {text: String(note).slice(0, 80), camp: true, at: 0, dur: +Math.max(0.5, total).toFixed(2), x: box ? box.x : 50, y: +Math.max(5, Math.min(95, y)).toFixed(1), font: "Poppins ExtraBold",
          size: box ? box.size : 44, color: "FFFFFF", bg: false, bgc: "FFFFFF", outline: 4, upper: false, in: "fade", out: "none", speed: "normal"};
}
// the campaign's watermark: a text layer that moves as the campaign says (drifting, bouncing, jumping corners)
function stuCampWm(wm, total) {
  const {text, ...rest} = wm;
  return {text: String(text).slice(0, 40), camp: true, wm: rest, at: 0, dur: +Math.max(0.5, total).toFixed(2), x: Math.max(5, Math.min(95, wm.x)), y: Math.max(5, Math.min(95, wm.y)),
          font: wm.font, size: Math.max(60, Math.min(160, wm.size)), color: wm.color, bg: false, bgc: "FFFFFF", outline: 2, upper: false, in: "none", out: "none", speed: "normal"};
}
const stuImgUrl = x => x.file === "campaign" ? `/api/jobs/${encodeURIComponent(S.stu.jid)}/clips/${encodeURIComponent(S.stu.cid)}/campaign-logo` : `/media/${encodeURIComponent(S.stu.jid)}/${esc(x.file)}`;
const stuSaved = c => { const d = stuDraft(c); if (!c?.studio?.music) d.music = null; return d; };
const stuCmp = d => JSON.stringify({...d, splits: undefined});
const stuDirty = c => stuCmp(S.stu.d) !== stuCmp(stuSaved(c));
// the look the clip is drawn with (for its captions and heading, drawn here over its picture)
// the look as it's being edited here: the clip's, with its captions and heading as changed in the Studio
function stuLookD(c) {
  const lk = stuLook(c), D = S.stu.d; if (!lk) return null;
  return {...lk, cap: D?.capst || lk.cap, hook: D?.hookst || lk.hook};
}
function stuLook(c) {
  if (c?.look?.cap) return c.look;
  if (!S.tpl?.own) return null;
  return tplOf(c?.template)?.look || tplOf(S.tpl.default)?.look || tplOf("b-simple")?.look || null;
}
function stuPick(jid, cid) { S.stu.t = 0; S.stu.join = false; S.stu.sheet = null; S.stu.jid = jid; S.stu.cid = cid; S.stu.lay = null; S.stu.playing = false; S.stu.dl = false; S.stu.d = stuDraft(stuCur()[1]); S.stu.sel = "video"; stuReset(); remember("studio", jid + "/" + cid, "replace"); drawStudio(true); }
const mmss = v => `${Math.floor(v / 60)}:${String(Math.floor(v % 60)).padStart(2, "0")}`;
const stuTc = v => `${mmss(v)}.${Math.floor((v % 1) * 10)}`;
const stuLen = c => Math.max(0.1, c.end - c.start);
async function stuLib() {
  if (S.stu.lib) return S.stu.lib;
  try { S.stu.lib = await api("/api/studio/library"); } catch { S.stu.lib = {music: [], sounds: []}; }
  return S.stu.lib;
}
const stuSnd = id => (S.stu.lib?.sounds || []).find(x => x.id === id);
const stuSongUrl = (j, c) => c.studio?.music_lib ? `/api/studio/lib/music/${encodeURIComponent(c.studio.music_lib)}.mp3` : c.studio?.music_file ? `/media/${j.id}/${esc(c.studio.music_file)}` : "";
// a short listen in the panels (one at a time)
let stuHear;
function stuListen(url, btn) {
  if (stuHear) { stuHear.pause(); const was = stuHear._btn; stuHear = null; $$(".stu-hear.on").forEach(x => { x.classList.remove("on"); x.innerHTML = ic("play"); }); if (was === btn) return; }
  stuHear = new Audio(url); stuHear._btn = btn; stuHear.volume = .9; stuHear.play().catch(() => {});
  btn.classList.add("on"); btn.innerHTML = ic("pause");
  stuHear.onended = () => { btn.classList.remove("on"); btn.innerHTML = ic("play"); stuHear = null; };
}
function drawStudio(full) {
  const box = $("#stu"); if (!box) return;
  box.classList.remove("stu-locked"); box.querySelector(".stu-lockbar")?.remove();
  const [, c] = stuCur();
  if (!c) return stuGallery(box);
  box.dataset.gal = ""; box.dataset.pv = "";
  drawStudioReal(full);
}
const stuHome = () => { const back = esc(S.stuFrom && S.stuFrom !== "studio" ? S.stuFrom : "overview");
  return `<button class="stu-home" data-act="go" data-v="${back}" aria-label="Back" title="Back"><img src="/brand/favicon.svg" alt=""><span>${ic("arrowr")}</span></button>`; };
// the first screen: every clip as a gallery; pick one, then open it in the editor
function stuGallery(box) {
  stuStop();
  const g = S.stu.gf || (S.stu.gf = {cr: "", camp: ""}), list = stuClips();
  if (box.dataset.gal !== "1") {
    box.dataset.gal = "1"; box.dataset.pv = ""; box.dataset.sig = "";
    box.innerHTML = `<div class="stu"><header class="stu-top">${stuHome()}<div class="stu-tt"><b>Clip Studio</b></div><span class="grow"></span><a class="btn sm" href="/app/studio">Project Studio</a></header>
      <div class="sg"><div class="sg-bar"><label class="sg-q">${ic("search")}<input placeholder="Find a clip" value="${esc(S.stu.q || "")}" data-stugq aria-label="Find a clip"></label>
        <select data-stugf="cr" aria-label="Creator"></select><select data-stugf="camp" aria-label="Campaign"></select></div>
        <div class="sg-grid" id="sggrid"></div></div>
      <div class="sg-pick" id="sgpick" hidden></div></div>`;
  }
  const crs = [...new Set(list.map(([j]) => j.creator).filter(Boolean))].map(id => [id, S.creators.find(x => x.id === id)?.name || "Creator"]);
  const camps = [...new Set(list.map(([j]) => j.campaign).filter(Boolean))].map(k => { const e = (S.mc?.list || []).find(x => x.key === k); return [k, e?.name || e?.title || "Campaign"]; });
  const opt = (k, all, rows) => { const el = $(`[data-stugf="${k}"]`, box); if (!el) return;
    if (!rows.some(([v]) => v === g[k])) g[k] = "";
    const h = `<option value="">${all}</option>` + rows.map(([v, n]) => `<option value="${esc(v)}"${v === g[k] ? " selected" : ""}>${esc(n)}</option>`).join("");
    if (el.dataset.h !== h) { el.dataset.h = h; el.innerHTML = h; } el.hidden = !rows.length; };
  opt("cr", "All creators", crs); opt("camp", "All campaigns", camps);
  stuGalPaint(list);
}
function stuGalPaint(list = stuClips()) {
  const el = $("#sggrid"); if (!el) return;
  const g = S.stu.gf || {}, q = (S.stu.q || "").trim().toLowerCase(), sel = S.stu.gsel || [];
  const rows = list.filter(([j, c]) => (!g.cr || j.creator === g.cr) && (!g.camp || j.campaign === g.camp) &&
    (!q || (c.title + " " + c.hook + " " + j.title + " " + (j.uploader || "")).toLowerCase().includes(q)));
  const html = !list.length ? `<div class="stu-nothing">${ic("film")}<b>No clips yet</b><span>Make clips from a video or a stream, then edit them here.</span></div>`
    : !rows.length ? `<p class="stu-none">No clips match.</p>`
    : rows.map(([j, c]) => `<button type="button" class="sg-it${sel[0] === j.id && sel[1] === c.id ? " on" : ""}" data-act="stugsel" data-j="${esc(j.id)}" data-c="${esc(c.id)}">
        <span class="sg-th"><img src="/media/${j.id}/${esc(c.cover)}?v=${c.version}" alt="" loading="lazy" onerror="this.remove()"><em>${fmt(c.end - c.start)}</em></span>
        <b>${esc(c.title || c.hook || "Untitled clip")}</b><small>${stuHasWork(c) ? "Edited · " : ""}${esc(j.uploader || j.title || "")}</small></button>`).join("");
  if (el.dataset.h !== html) { el.dataset.h = html; el.innerHTML = html; }
  const pk = $("#sgpick"), it = sel[0] && list.find(([j, c]) => j.id === sel[0] && c.id === sel[1]);
  if (!pk) return;
  pk.hidden = !it;
  if (it) { const h = `<span class="sg-pt">${esc(it[1].title || it[1].hook || "Untitled clip")}</span><button type="button" class="btn primary" data-act="stuopen">${ic("arrowr")}Edit this clip</button>`;
    if (pk.dataset.h !== h) { pk.dataset.h = h; pk.innerHTML = h; } }
}
function drawStudioReal(full) {
  const box = $("#stu"); if (!box) return;
  const list = stuClips();
  const [j, c] = stuCur();
  if (c && !S.stu.d) S.stu.d = stuDraft(c);
  const back = esc(S.stuFrom && S.stuFrom !== "studio" ? S.stuFrom : "overview");
  const home = `<button class="stu-home" data-act="go" data-v="${back}" aria-label="Back" title="Back"><img src="/brand/favicon.svg" alt=""><span>${ic("arrowr")}</span></button>`;
  if (!c && !list.length) { box.dataset.sig = ""; box.innerHTML = `<div class="stu"><header class="stu-top">${home}<div class="stu-tt"><b>Studio</b></div></header>
    <div class="stu-nothing">${ic("film")}<b>No clips yet</b><span>Make clips from a video or a stream, then edit them here.</span></div></div>`; return; }
  if (!S.stu.lib) stuLib().then(() => { if (S.view === "studio") { stuSide(); stuTl(); } });
  if (!$("#stu .stu-body")) {                 // the frame, once: it comes in with the sidebar going out
    box.innerHTML = `<div class="stu">
      <header class="stu-top">${home}<button type="button" class="stu-ib stu-galb" data-act="stugal" title="All clips" aria-label="All clips">${ic("film")}</button><div class="stu-tt"><b id="stutitle"></b></div><span class="stu-chip" id="stuchip"></span>
        <div class="stu-ur"><button type="button" class="stu-ib" data-act="stuundo" id="stuundo" title="Undo (Ctrl+Z)" aria-label="Undo"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 7 4 12l5 5M4 12h11a5 5 0 0 1 0 10h-3" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg></button><button type="button" class="stu-ib" data-act="sturedo" id="sturedo" title="Redo (Ctrl+Shift+Z)" aria-label="Redo"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m15 7 5 5-5 5M20 12H9a5 5 0 0 0 0 10h3" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg></button></div>
        <span class="grow"></span><span class="stu-state" id="stustate"></span>
        <button class="btn" data-act="stuexport" data-dl="1" id="stuexpdl" title="Save, then download the finished clip">${ic("down")}Export</button>
        <button class="btn primary" data-act="stuexport" id="stuexp" title="Put the changes on the clip (it replaces the clip everywhere)">${ic("check")}Save</button></header>
      <div class="stu-body">
        <nav class="stu-rail" aria-label="Tools">${STU_TOOLS.map(([k, i, l, soon]) => `<button type="button" class="stu-tool${S.stu.tool === k ? " on" : ""}" data-act="stutool" data-k="${k}" title="${l}${soon ? " (coming next)" : ""}" aria-label="${l}">${ic(i)}<span>${l}</span></button>`).join("")}</nav>
        <aside class="stu-side" id="stuside"></aside>
        <section class="stu-view"><div class="stu-stage" id="stustage"></div>
          <div class="stu-ctl"><span class="stu-tc"><b id="stutc">0:00.0</b> / <span id="stulen"></span></span><span class="grow"></span>
            <button type="button" class="stu-ib bk" data-act="stuback5" aria-label="Back 5 seconds" title="Back 5 s">${ic("caret")}</button>
            <button type="button" class="stu-pp" data-act="stuplay" id="stupp" aria-label="Play">${ic("play")}</button>
            <button type="button" class="stu-ib fw" data-act="stufwd5" aria-label="Forward 5 seconds" title="Forward 5 s">${ic("caret")}</button>
            <span class="grow"></span><span class="stu-ratio">9:16</span>
            <button type="button" class="stu-ib" data-act="stufs" aria-label="Full screen" title="Full screen"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg></button></div></section>
        <aside class="stu-props" id="stuprops"></aside>
        <section class="stu-time" id="stutime"></section>
        <button type="button" class="stu-scrim" data-act="stusheet" aria-label="Close the panel" tabindex="-1"></button>
      </div></div>`;
    box.dataset.sig = "";
  }
  if (!c) {                                   // nothing picked yet: the Studio as it is, the first step on its empty canvas
    stuStop(); box.dataset.sig = ""; S.stu.tool = "clips";
    $$(".stu-tool").forEach(x => x.classList.toggle("on", x.dataset.k === "clips"));
    const sd = $("#stuside"); sd.dataset.tool = "clips";
    sd.innerHTML = `<div class="stu-ph"><b>Clips</b></div><input class="stu-q" placeholder="Find a clip" value="${esc(S.stu.q || "")}" data-stuq><div id="stulist" class="stu-scroll"></div>`;
    stuListPaint(list);
    $("#stutitle").textContent = "Studio"; $("#stuchip").innerHTML = ""; $("#stulen").textContent = "0:00.0"; $("#stutc").textContent = "0:00.0";
    $("#stustage").innerHTML = `<div class="stu-first"><span>1</span><b>Pick a clip to start</b><small>Choose one from the Clips list. Its video, captions, heading and the rest open here, each on its own layer.</small></div>`;
    $("#stuprops").innerHTML = `<div class="stu-ph"><b>Clip</b></div><div class="stu-scroll"><p class="stu-note">Pick a clip first. Its settings show here.</p></div>`;
    $("#stutime").innerHTML = `<div class="stu-tprep"><span>The clip's layers show here once it's picked.</span></div>`;
    ["#stuexp", "#stuexpdl", "#stuundo", "#sturedo"].forEach(q => { const b = $(q); if (b) b.disabled = true; });
    const ss = $("#stustate"); if (ss) ss.textContent = "";
    return;
  }
  ["#stuexp", "#stuexpdl"].forEach(q => { const b = $(q); if (b) b.disabled = false; });
  const sig = [j.id, c.id, c.status, c.version, c.studio?.music_file, c.studio?.music_lib, JSON.stringify(stuSaved(c)), c.template].join("|");
  if (!full && box.dataset.sig === sig) {
    stuListPaint(list);
    const pb = $("#stustage .stu-busy:not(.stu-lay)");      // being made: its bar moves on
    if (pb && c.prog) { const i = $(".stu-bar0 i", pb); if (i) i.style.width = Math.round(Math.max(0.02, c.prog.p || 0) * 100) + "%";
      const t = $("b", pb); if (t) t.textContent = c.prog.step || "Being made"; const sm = $("small", pb); if (sm) sm.textContent = Math.round((c.prog.p || 0) * 100) + "%"; }
    return;
  }
  const same = box.dataset.sig.split("|").slice(0, 4).join("|") === sig.split("|").slice(0, 4).join("|");
  if (box.dataset.sig && !same) { S.stu.d = stuDraft(c); stuReset(); }   // made again, or another clip: start from what's saved
  if (S.stu.last == null) stuReset();
  if (S.stu.dl && same === false && c.status === "done" && box.dataset.sig) stuDownload(j, c);
  box.dataset.sig = sig;
  $("#stutitle").textContent = c.title || c.hook || "Untitled clip"; $("#stutitle").title = c.title || c.hook || "";
  $("#stuchip").innerHTML = `${ic("clock")}${fmt(stuLen(c))}`; $("#stulen").textContent = stuTc(stuLen(c));
  const m = `/media/${j.id}/`, busy = c.status !== "done";
  const lay = stuLayOk(c) ? S.stu.lay : null;
  const src = lay ? `${m}${esc(lay.file)}?v=${c.version}` : `${m}${stuHasWork(c) ? c.id + ".base.mp4" : esc(c.file)}?v=${c.version}`, song = stuSongUrl(j, c);
  const st = $("#stustage"), was = $("#stuv", st);
  if (!same || !was || was.dataset.src !== src || (st.dataset.song || "") !== song) {   // another clip (or its video changed): just the player
    stuStop();
    st.dataset.song = song;
    st.innerHTML = `<div class="stu-frame" id="stuframe"><div class="stu-inr" id="stuin"><video id="stuv" data-src="${src}" src="${src}" poster="${m}${esc(c.cover)}?v=${c.version}" playsinline preload="auto"></video>
      ${lay ? `<div class="stu-ov" id="stuov"><div class="stu-cap" id="stucap"></div><div id="stuhk"></div><div id="stutx"></div></div>` : ""}<div class="stu-ims" id="stuim"></div></div><i class="stu-flash" id="stuflash"></i><div class="stu-guides" id="stuguides"></div><div class="stu-selb" id="stusel" hidden><i data-rz="1" title="Drag to resize"></i></div></div>${song ? `<audio id="stua" src="${song}" preload="auto"></audio>` : ""}`;
    $("#stupp").innerHTML = ic("play");
    stuWire();
  }
  $(".stu-busy", st)?.remove();
  if (busy) st.insertAdjacentHTML("beforeend", `<div class="stu-busy stu-pbar">${stuBar(c.prog?.step || "Being made", c.prog?.p)}</div>`);
  if (!busy && !stuLayOk(c)) stuLayers(j, c);

  stuSide(); stuProps(); stuTl(); stuState();
}
function stuDownload(j, c) {            // Export: the finished clip, downloaded
  S.stu.dl = false;
  const a = document.createElement("a"); a.href = `/media/${j.id}/${encodeURIComponent(c.file)}?download=1&v=${c.version}`; a.download = ""; document.body.append(a); a.click(); a.remove();
  toast("Exported. The download has started.", "ok");
}
const stuHasWork = c => { const s = c?.studio || {}; return !!(s.music || s.sounds?.length || s.effects?.length || s.look || s.cuts?.length || s.frame || s.own || s.texts?.length || s.gaps?.length || s.range || s.over || s.images?.length || s.after?.length); };
// the clip's layers (its picture without captions or heading, and its words): asked for, and waited for
async function stuLayers(j, c, retry = false) {
  const key = stuLayerKey(j.id, c);
  if (S.view !== "studio" || key !== stuLayerKey(S.stu.jid, stuCur()[1])) return;
  if (!retry && S.stu.lay?.key === key && S.stu.lay.state !== "making") return;
  if (document.hidden || S.stu.layPending === key) return;
  if (retry || S.stu.layerWait?.key !== key) S.stu.layerWait = {key, until: Date.now() + 90_000};
  const delay = S.stu.layAsk === key ? 4500 - (Date.now() - S.stu.layAt) : 0;
  if (!retry && delay > 0) {
    clearTimeout(S.stu.layerTimer);
    S.stu.layerTimer = setTimeout(() => stuLayers(j, c), delay);
    return;
  }
  S.stu.layAsk = key; S.stu.layAt = Date.now(); S.stu.layPending = key;
  let r;
  try {
    r = await api(`/api/jobs/${encodeURIComponent(j.id)}/clips/${encodeURIComponent(c.id)}/studio/layers${retry ? "?retry=true" : ""}`, {
      method: "POST", headers: {"Content-Type": "application/json"}, body: "{}", signal: AbortSignal.timeout(15_000)
    });
    if (r.state === "making" && Date.now() >= S.stu.layerWait?.until) r = {state: "waiting"};
  } catch (error) {
    r = error.name === "TimeoutError" ? {state: "waiting"} : {state: "no", error: error.message};
  } finally {
    if (S.stu.layPending === key) S.stu.layPending = null;
  }
  const [j2, c2] = stuCur();
  if (S.view !== "studio" || j2?.id !== j.id || !c2 || c2.id !== c.id || c2.version !== c.version) return;
  const was = S.stu.lay?.key === key && S.stu.lay.state === "ready";
  S.stu.lay = {...r, key};
  if (r.state === "ready" && !was) {                 // the layers are here: the draft takes in its captions and heading
    const nl = x => ({...x, words: undefined, hook: undefined, hook_at: undefined, hook_after: undefined, images: (x.images || []).filter(i => !i.camp), texts: (x.texts || []).filter(i => !i.camp)});
    const d0 = stuDraft(c2), keepDirty = S.stu.d && stuCmp(nl(S.stu.d)) !== stuCmp(nl(stuSaved(c2)));
    S.stu.d = keepDirty ? {...S.stu.d, words: d0.words, hook: d0.hook, hook_at: d0.hook_at, hook_after: d0.hook_after,
                           images: [...(S.stu.d.images || []), ...d0.images.filter(i => i.camp)], texts: [...(S.stu.d.texts || []), ...d0.texts.filter(i => i.camp)]} : d0;
    stuReset(); drawStudio(true);
  } else {
    stuTl();
    if (r.state === "making") {
      clearTimeout(S.stu.layerTimer);
      S.stu.layerTimer = setTimeout(() => stuLayers(j, c), 4500);
    }
    else stuSide();
  }
}
function stuBar(title, fraction) {
  if (!Number.isFinite(fraction)) return `<b>${esc(title)}</b><span class="tpv-spin" aria-hidden="true"></span>`;
  const percent = Math.round(Math.max(0, Math.min(1, fraction)) * 100);
  return `<b>${esc(title)}</b><span class="stu-bar0"><i style="width:${percent}%"></i></span><small>${percent}%</small>`;
}
document.addEventListener("visibilitychange", () => {
  if (document.hidden || S.view !== "studio") return;
  const [job, clip] = stuCur();
  if (job && clip?.status === "done") stuLayers(job, clip);
});
// caption groups: the words shown together, as the clip draws them (a few at a time, a new group after a pause)
function stuGroups(words, per) {     // as the clip groups them: a few words, at most 16 letters, a new one after a pause or a sentence
  const out = []; let g = [];
  for (const w of words || []) {
    if (g.length && (g.length >= per || g.reduce((n, x) => n + x.w.length, 0) + w.w.length > 16 || w.s - g[g.length - 1].e > 0.45 || /[.?!]$/.test(g[g.length - 1].w))) { out.push(g); g = []; }
    g.push(w);
  }
  if (g.length) out.push(g);
  return out.map(ws => ({ws, s: ws[0].s, e: ws[ws.length - 1].e}));
}
// The finished clip's clock. The video's own pieces (cuts, slow motion and speed-ups, gaps before a piece moved
// later) are on the video's clock; everything else on the timeline is on the finished clip's, as the server draws
// it (clipstudio.timeline). The timeline shows at least two minutes, zoomed all the way out.
const STU_TMIN = 120;
const stuSpd = e => e.kind === "slow" || e.kind === "fast";
function stuMap(c, D = S.stu.d) {
  const L = stuLen(c), keep = []; let t = 0;
  for (const [a, b] of [...(D.cuts || [])].sort((p, q) => p[0] - q[0])) { if (a > t + 0.01) keep.push([t, Math.min(a, L)]); t = Math.max(t, b); }
  if (L > t + 0.01) keep.push([t, L]);
  const bk = [...new Set([...(D.gaps || []).map(g => g[0]), ...(D.splits || [])])].sort((p, q) => p - q), pcs = [];
  for (let [a, b] of keep) { for (const x of bk) if (x > a + 0.03 && x < b - 0.03) { pcs.push([a, x]); a = x; } pcs.push([a, b]); }
  const sp = (D.effects || []).filter(stuSpd).sort((p, q) => p.at - q.at), segs = [], pieces = []; let o = 0;
  for (const [a, b] of pcs) {
    const g = (D.gaps || []).find(x => Math.abs(x[0] - a) <= 0.03)?.[1] || 0;
    if (g >= 0.05) { segs.push({gap: true, o, len: g}); o += g; }
    const o0 = o; let x = a;
    for (const e of sp) {
      const p = Math.max(x, e.at), q = Math.min(b, e.at + e.dur); if (q - p < 0.1) continue;
      if (p > x + 0.01) { segs.push({a: x, b: p, k: 1, o, len: p - x}); o += p - x; }
      const k = e.kind === "slow" ? 0.5 : 1.5; segs.push({a: p, b: q, k, o, len: (q - p) / k}); o += (q - p) / k; x = q;
    }
    if (b > x + 0.01) { segs.push({a: x, b, k: 1, o, len: b - x}); o += b - x; }
    pieces.push({a, b, o: o0, len: o - o0});
  }
  return {segs, pieces, total: o};
}
// a moment of the video on the finished clip (end: one at a piece's end belongs to it, else to the next piece)
const stuOut = (m, x, end) => { for (const s of m.segs) { if (s.gap) continue; if (x < s.a - 1e-6) return s.o; if (end ? x <= s.b + 1e-6 : x < s.b - 1e-6) return s.o + (x - s.a) / s.k; } return m.total; };
const stuSegAt = (m, t) => m.segs.find(s => t >= s.o - 1e-6 && t < s.o + s.len - 1e-6) || null;
const stuIn = (m, t) => { const s = stuSegAt(m, t); return s && !s.gap ? s.a + (t - s.o) * s.k : null; };     // and back (null: a gap)
const stuPlen = (a, b) => { let n = b - a; for (const e of S.stu.d.effects || []) if (stuSpd(e)) { const ov = Math.min(b, e.at + e.dur) - Math.max(a, e.at); if (ov >= 0.1) n += ov / (e.kind === "slow" ? 0.5 : 1.5) - ov; } return n; };
// the video's pieces put where they're wanted (in order, none overlapping): its cuts, splits and gaps from them
function stuLayout(c, P) {
  const D = S.stu.d, L = stuLen(c), r2 = x => Math.round(x * 100) / 100; P = P.filter(p => p.b - p.a > 0.04).sort((p, q) => p.a - q.a);
  const cuts = []; let t = 0;
  for (const p of P) { if (p.a > t + 0.04) cuts.push([r2(t), r2(p.a)]); t = Math.max(t, p.b); }
  if (L > t + 0.04) cuts.push([r2(t), r2(L)]);
  D.cuts = cuts;
  D.splits = P.slice(1).filter((p, i) => Math.abs(p.a - P[i].b) < 0.04).map(p => r2(p.a));
  D.gaps = []; let cur = 0;
  for (const p of P) {
    const g = (p.o ?? cur) - cur;
    if (g >= 0.05) { D.gaps.push([r2(p.a), r2(g)]); cur += r2(g); }
    cur += stuPlen(p.a, p.b);
  }
}
// how long the timeline is: two minutes, or more when there's more on it (it never shrinks while a clip is open)
function stuSpan(c, m) {
  const D = S.stu.d, ends = [m.total, D.range?.[1] || 0, ...(D.texts || []).map(x => x.at + x.dur), ...(D.images || []).map(x => x.at + x.dur), ...(D.words || []).slice(-1).map(w => w.e), (D.hook_at || 0) + 1, ...D.effects.filter(e => !stuSpd(e)).map(e => e.at + e.dur), ...D.sounds.map(x => x.at + 1)];
  const need = Math.max(STU_TMIN, Math.ceil(Math.max(...ends) * 1.25 / 10) * 10);
  if (S.stu.Tc !== c.id) { S.stu.Tc = c.id; S.stu.T = 0; }
  return S.stu.T = Math.max(S.stu.T || 0, need);
}
// clips that play after this one, and the button that adds one
function stuAfterPaint() {
  const el = $("#stuafter"), [, c] = stuCur(); if (!el) return;
  const A = S.stu.d?.after || [], html = !c ? "" : `<div class="stu-aft">${A.length ? `<h5 class="stu-h5">Plays after this clip</h5>` : ""}
    ${A.map((x, i) => `<div class="stu-ar"><span>${i + 1}</span><b title="${esc(x.title)}">${esc(x.title)}</b><small>${fmt(x.dur)}</small><button type="button" class="stu-ib" data-act="stuafterdel" data-i="${i}" aria-label="Take ${esc(x.title)} off" title="Take off">${ic("x")}</button></div>`).join("")}
    <button type="button" class="btn sm" data-act="stuafter" aria-pressed="${!!S.stu.join}"${A.length >= 10 ? " disabled" : ""}>${S.stu.join ? "Cancel" : `${ic("plus")}Add another clip`}</button>
    ${S.stu.join ? `<p class="stu-note">Pick the clip to play after this one.</p>` : A.length ? `<p class="stu-note">Joined on when you save.</p>` : ""}</div>`;
  if (el.dataset.h !== html) { el.dataset.h = html; el.innerHTML = html; }
}
function stuListPaint(list) {
  const el = $("#stulist"); if (!el) return;
  stuAfterPaint();
  if (S.stu.join) list = list.filter(([j, c]) => c.status === "done" && !(c.id === S.stu.cid && j.id === S.stu.jid));
  const q = S.stu.q.trim().toLowerCase();
  const rows = list.filter(([j, c]) => !q || (c.title + " " + c.hook + " " + j.title).toLowerCase().includes(q)).slice(0, 80);
  const html = rows.length ? rows.map(([j, c]) => `<button type="button" class="stu-it${c.id === S.stu.cid && j.id === S.stu.jid ? " on" : ""}" data-act="${S.stu.join ? "stuafteradd" : "stupick"}" data-j="${esc(j.id)}" data-c="${esc(c.id)}">
      <span class="stu-th"><img src="/media/${j.id}/${esc(c.cover)}?v=${c.version}" alt="" loading="lazy" onerror="this.remove()"><em>${fmt(c.end - c.start)}</em></span>
      <span class="stu-in"><b>${esc(c.title || c.hook || "Untitled clip")}</b><small>${stuHasWork(c) ? `${ic("scissors")}Edited · ` : ""}${esc(j.uploader || j.title || "")}</small></span></button>`).join("")
    : `<p class="stu-none">No clips match.</p>`;
  if (el.dataset.h !== html) { el.dataset.h = html; el.innerHTML = html; }
}
const stuNow = () => S.stu.t || 0;                                     // the playhead, on the finished clip's clock
const stuNowX = () => { const [, c] = stuCur(); return c && S.stu.d ? stuIn(stuMap(c), stuNow()) : null; };   // ...on the video's (null: a gap)
function stuSeek(t) {
  const [, c] = stuCur(); if (!c || !S.stu.d) return;
  S.stu.t = Math.max(0, Math.min(stuSpan(c, stuMap(c)), t)); S.stu.jump = true;
}
// narrow screens: the tool's panel and what's picked open as sheets (a phone) or a side panel (a tablet)
const stuNarrow = () => matchMedia("(max-width:1020px)").matches, stuPhone = () => matchMedia("(max-width:900px)").matches;
function stuSheet(k) {
  const el = $("#stu .stu"); if (!el) return;
  if (k === "side" && !stuPhone()) k = null;                 // (a tablet keeps the tool's panel beside the preview)
  if (k && !stuNarrow()) k = null;
  S.stu.sheet = k; el.classList.toggle("sh-side", k === "side"); el.classList.toggle("sh-props", k === "props");
}
addEventListener("resize", () => { if (S.view === "studio" && S.stu.sheet && !stuNarrow()) stuSheet(null); });
function stuPlay(on) {
  const [, c] = stuCur(); if (!c || !S.stu.d) return;
  clearTimeout(S.stu.capT);
  if (on == null) on = !S.stu.playing;
  const m = stuMap(c), rg = S.stu.d.range || [0, m.total];
  if (on && (stuNow() < rg[0] - 0.01 || stuNow() >= rg[1] - 0.05)) S.stu.t = rg[0];       // from the start of the part exported
  S.stu.playing = on; S.stu.wall = performance.now(); S.stu.jump = true;
  const pp = $("#stupp"); if (pp) pp.innerHTML = ic(on ? "pause" : "play");
  if (!on) { $("#stuv")?.pause(); $("#stua")?.pause(); }
}
// the panel beside the tools: what that tool offers
function stuSide() {
  const el = $("#stuside"), [j, c] = stuCur(); if (!el || !c) return;
  const t = STU_TOOLS.find(x => x[0] === S.stu.tool) || STU_TOOLS[0], head = (extra = "") => `<div class="stu-ph"><b>${t[2]}</b>${extra}</div>`;
  if (t[0] === "clips") {
    if (el.dataset.tool !== "clips") { el.dataset.tool = "clips"; el.innerHTML = `${head()}<input class="stu-q" placeholder="Find a clip" value="${esc(S.stu.q)}" data-stuq><div id="stuafter"></div><div id="stulist" class="stu-scroll"></div>`; }
    return stuListPaint(stuClips());
  }
  el.dataset.tool = t[0];
  if (t[0] === "style") {           // the clip's style, and every other one: one click makes the clip again with it
    if (!S.tpl?.builtin) { el.innerHTML = `${head()}<div class="stu-scroll"><p class="stu-none">Loading brand kits…</p></div>`; loadTpls().then(() => S.stu.tool === "style" && stuSide()); return; }
    const cur = tplOf(c.template), busy = c.status !== "done";
    const card = t2 => `<button type="button" class="stu-sty${t2.id === c.template ? " on" : ""}" data-act="stustyle" data-k="${esc(t2.id)}"${busy ? " disabled" : ""} title="${esc(t2.name)}">
        <span class="stu-sp">${tplPrev(t2.look, {mini: true, t: t2.id})}</span><b>${esc(t2.name)}</b>${t2.id === c.template ? `<em>In use</em>` : ""}</button>`;
    el.innerHTML = `${head()}<div class="stu-scroll"><p class="stu-note">${cur ? `This clip uses <b>${esc(cur.name)}</b>. Click another to make the clip again with it.` : "Click a brand kit to make the clip again with it."}</p>
      ${S.tpl.own.length ? `<h5 class="stu-h5">Yours</h5><div class="stu-stys">${S.tpl.own.map(card).join("")}</div>` : ""}
      <h5 class="stu-h5">Ready-made</h5><div class="stu-stys">${S.tpl.builtin.map(card).join("")}</div></div>`;
    tplWatch?.();
    return;
  }
  if (t[3]) { el.innerHTML = `${head()}<div class="stu-soon">${ic(t[1])}<b>Coming next</b><span>Emoji and stickers, placed and timed on the clip.</span></div>`; return; }
  if (t[0] === "text") {
    if (!stuLayOk(c)) {
      const message = S.stu.lay?.state === "no" ? "Editable captions are unavailable." : "Getting the captions ready…";
      el.innerHTML = `${head()}<div class="stu-scroll"><div class="stu-loading">${message}</div></div>`;
      return;
    }
    const D = S.stu.d, gs = stuGroups(D.words || [], Math.max(1, Math.min(stuLook(c)?.cap?.per || 3, 5)));
    if (el.dataset.k === S.stu.cid + ":" + gs.length && el.querySelector(":focus")) return;   // typing: leave it be
    el.dataset.k = S.stu.cid + ":" + gs.length;
    el.innerHTML = `${head()}<div class="stu-scroll"><h5 class="stu-h5">Add text</h5><p class="stu-note">Pick a look: the text goes in at the playhead for 3 seconds.</p>
      <div class="stu-txp">${HOOK_PRESETS.map(([name, v], i) => `<button type="button" class="stu-txb" data-act="stuaddtx" data-k="${i}" title="${esc(name)}"><span style="font-family:'pcf ${esc(v.font)}',sans-serif;color:#${v.color};${v.bg ? `background:#${v.bgc};` : ""}${v.outline ? `-webkit-text-stroke:${v.outline / 4}px #000;paint-order:stroke fill;` : ""}">${v.upper ? "TEXT" : "Text"}</span><b>${esc(name)}</b></button>`).join("")}</div>
      <h5 class="stu-h5">Heading</h5><input class="stu-in1" data-stuhook value="${esc(D.hook || "")}" maxlength="60" placeholder="The line on top of the clip">
      <h5 class="stu-h5">Captions</h5><button type="button" class="stu-cur" data-act="stusel" data-k="caps">${ic("chat")}<span><b>${gs.length} line${gs.length === 1 ? "" : "s"}</b><small>Edit the words and how they look</small></span></button>
      <div class="stu-card"><b>Length</b><span>To make the clip longer than it is, change where it starts and ends in the clip window. To make it shorter, trim or cut it on the timeline here.</span>
        <button class="btn sm" data-act="stuopen">${ic("scissors")}Open the clip window</button></div></div>`;
    return;
  }
  if (t[0] === "stickers") {
    const D = S.stu.d, ok = stuLayOk(c);
    el.innerHTML = head() + `<div class="stu-scroll">${ok ? `<label class="stu-up">${ic("plus")}<b>Add a picture</b><span>A sticker, a logo, a photo. PNG, JPG, WebP or GIF, up to 15 MB. It goes on at the playhead.</span><input type="file" accept="image/png,image/jpeg,image/webp,image/gif" hidden data-stuimg></label>`
      : `<p class="stu-note">Pictures can go on once the clip's layers are ready.</p>`}
      ${(D.images || []).length ? `<div class="stu-grp"><h5>On this clip</h5>${D.images.map((x, i) => `<button type="button" class="stu-lrow stu-imr${S.stu.sel === "im:" + i ? " on" : ""}" data-act="stusel" data-k="im:${i}"><img class="stu-imt" src="${stuImgUrl(x)}" alt=""><span class="stu-ln"><b>${x.camp ? "Campaign logo" : "Picture " + (i + 1)}</b><small>${stuTc(x.at)}, ${x.dur.toFixed(1)} s</small></span></button>`).join("")}</div>` : ""}</div>`;
    return;
  }
  if (t[0] === "crop") {
    const F = S.stu.d.frame || {s: 1, x: 0, y: 0, bg: "000000"}, row = (k, label, min, max, step, val, f) => `<label class="stu-f"><span>${label}<b>${f(val)}</b></span><input type="range" min="${min}" max="${max}" step="${step}" value="${val}" data-stuf="${k}"></label>`;
    const G = S.stu.d.game_src, gb = G || {x: 0, y: 0, w: 1, h: 1};
    el.innerHTML = `${head()}<div class="stu-scroll">
      <h5 class="stu-h5">Size and place</h5><p class="stu-note">Drag the video in the preview to move it, scroll on it to make it bigger or smaller. Captions and the heading stay where they are.</p>
      ${row("s", "Size", 0.2, 4, 0.01, F.s, v => Math.round(v * 100) + "%")}${row("x", "Left and right", -1, 1, 0.01, F.x, v => v == 0 ? "Middle" : Math.round(v * 100))}${row("y", "Up and down", -1, 1, 0.01, F.y, v => v == 0 ? "Middle" : Math.round(v * 100))}
      <div class="stu-f"><span>Background (when it's smaller)</span><div class="stu-sw">${TPL_COLORS.map(x => `<button type="button" class="swc${x === F.bg ? " on" : ""}" style="background:#${x}" data-act="stubg" data-v="${x}" aria-label="#${x}"></button>`).join("")}<label class="swc any" title="Any colour"><input type="color" data-stubg value="#${F.bg || "000000"}"></label></div></div>
      <button class="btn sm" data-act="stucropreset"${Math.abs(F.s - 1) < 0.002 && !F.x && !F.y ? " disabled" : ""}>Back to full size</button>
      <h5 class="stu-h5">Part of the video</h5><p class="stu-note">Only one part matters? Draw it on the video the clip comes from. It shows once you save.</p>
      <div class="seg"><button type="button" data-act="stugsrc" data-k="all" aria-pressed="${!G}">All of it</button><button type="button" data-act="stugsrc" data-k="part" aria-pressed="${!!G}">Pick a part</button></div>
      ${G ? `<div class="camf-pic tpe-src stu-src"><img src="/api/jobs/${encodeURIComponent(S.stu.jid)}/clips/${encodeURIComponent(S.stu.cid)}/source.jpg" alt="" onerror="this.closest('.stu-src').classList.add('none')"><div class="camf-box game stu-gbox" style="left:${gb.x * 100}%;top:${gb.y * 100}%;width:${gb.w * 100}%;height:${gb.h * 100}%"><b>Video</b>${RS}</div></div>` : ""}</div>`;
    return;
  }
  const lib = S.stu.lib;
  if (t[0] === "music") {
    const st = c.studio || {}, mt = S.stu.mtab;
    const tabs = `<div class="stu-seg"><button type="button" data-act="stumtab" data-k="library" aria-pressed="${mt === "library"}">Library</button><button type="button" data-act="stumtab" data-k="upload" aria-pressed="${mt === "upload"}">Upload</button></div>`;
    const now = stuHasSong(c) ? `<button type="button" class="stu-song${S.stu.sel === "music" ? " on" : ""}" data-act="stusel" data-k="music">${ic("radio")}<span><b title="${esc(st.music_name || "Song")}">${esc(st.music_name || "Song")}</b><small>${mmss(st.music_dur || 0)} · on this clip</small></span></button>` : "";
    let body;
    if (mt === "upload") body = `<label class="stu-up">${ic("up")}<b>${st.music_file ? "Replace the song" : "Upload a song"}</b><span>MP3, M4A or WAV, up to 40 MB</span><input type="file" accept="audio/*" hidden data-stumusic></label>
      <p class="stu-note">Use music you have the right to post. Platforms mute or take down clips with music they don't allow.</p>`;
    else if (!lib) body = `<p class="stu-none">Loading the library…</p>`;
    else {
      const moods = [...new Set(lib.music.map(x => x.mood))];
      body = moods.map(md => `<h5 class="stu-h5">${esc(md)}</h5>` + lib.music.filter(x => x.mood === md).map(x => `<div class="stu-lrow${st.music_lib === x.id ? " on" : ""}">
          <button type="button" class="stu-hear" data-act="stuhear" data-u="${esc(x.url)}" aria-label="Listen to ${esc(x.name)}">${ic("play")}</button>
          <span class="stu-ln"><b>${esc(x.name)}</b><small>${mmss(x.dur || 0)}</small></span>
          ${st.music_lib === x.id ? `<em>In use</em>` : `<button type="button" class="stu-use" data-act="stulibmusic" data-k="${esc(x.id)}">Use</button>`}</div>`).join("")).join("")
        + `<p class="stu-note">Free for anyone to use, even in paid work (CC0). <a href="https://opengameart.org" target="_blank" rel="noopener">From OpenGameArt</a>.</p>`;
    }
    el.innerHTML = `${head()}<div class="stu-scroll">${now}${tabs}${body}</div>`;
    return;
  }
  if (t[0] === "sounds") {
    if (!lib) { el.innerHTML = `${head()}<div class="stu-scroll"><p class="stu-none">Loading the library…</p></div>`; return; }
    const groups = [...new Set(lib.sounds.map(x => x.group))];
    el.innerHTML = `${head()}<div class="stu-scroll"><p class="stu-note">Press + to drop a sound where the playhead is. Drag it on the timeline to move it.</p>
      ${groups.map(g => `<h5 class="stu-h5">${esc(g)}</h5><div class="stu-sgrid">${lib.sounds.filter(x => x.group === g).map(x => `<div class="stu-sb">
        <button type="button" class="stu-hear" data-act="stuhear" data-u="${esc(x.url)}" aria-label="Listen to ${esc(x.name)}">${ic("play")}</button><b>${esc(x.name)}</b>
        <button type="button" class="stu-plus" data-act="stuaddsnd" data-k="${esc(x.id)}" aria-label="Add ${esc(x.name)} at the playhead" title="Add at the playhead">${ic("plus")}</button></div>`).join("")}</div>`).join("")}
      <p class="stu-note">Free for anyone to use (CC0): Kenney's packs, and sounds made for PeakCut.</p></div>`;
    return;
  }
  if (t[0] === "effects") {
    const cover = `/media/${j.id}/${esc(c.cover)}?v=${c.version}`;
    el.innerHTML = `${head()}<div class="stu-scroll"><p class="stu-note">Press + to add an effect where the playhead is. Drag it on the timeline, pull its end to make it longer.</p>
      <div class="stu-fxl">${Object.entries(STU_FX).map(([k, [name, , what]]) => `<button type="button" class="stu-fx" data-act="stuaddfx" data-k="${k}"><i class="stu-fxi fx-${k}">${ic(k === "zoom" ? "plusc" : k === "shake" ? "radio" : k === "flash" ? "bulb" : k === "slow" ? "clock" : "play")}</i>
        <span><b>${name}</b><small>${what}</small></span>${ic("plus")}</button>`).join("")}</div>
      <h5 class="stu-h5">Colour look</h5><div class="stu-looks">${STU_LOOKS.map(([k, name, css]) => `<button type="button" class="stu-look${S.stu.d.look === k ? " on" : ""}" data-act="stulook" data-k="${k}">
        <span style="background-image:url('${cover}');filter:${css || "none"}"></span><b>${name}</b></button>`).join("")}</div></div>`;
  }
}
// the settings of a caption, heading or text layer's look. which: "cap", "hook" or "tx:<i>"
function stuStyleCtl(which, o) {
  const fonts = Object.keys(S.tpl?.fonts || {"Poppins ExtraBold": 1}), id = esc(which);
  const sw = (k, label) => `<div class="stu-f"><span>${label}</span><div class="stu-sw">${TPL_COLORS.map(x => `<button type="button" class="swc${x === o[k] ? " on" : ""}" style="background:#${x}" data-act="stustc" data-w="${id}" data-k="${k}" data-v="${x}" aria-label="#${x}"></button>`).join("")}<label class="swc any" title="Any colour"><input type="color" data-stuscol="${id}" data-k="${k}" value="#${o[k] || "FFFFFF"}"></label></div></div>`;
  const rg = (k, label, min, max, step, f) => `<label class="stu-f"><span>${label}<b>${f(o[k] ?? min)}</b></span><input type="range" min="${min}" max="${max}" step="${step}" value="${o[k] ?? min}" data-stusr="${id}" data-k="${k}"></label>`;
  const tg = (k, label) => `<label class="stu-tg"><span>${label}</span><input type="checkbox" class="sw-tog" data-stust="${id}" data-k="${k}"${o[k] ? " checked" : ""}></label>`;
  const sel = (k, label, opts) => `<label class="stu-f"><span>${label}</span><select class="stu-sel" data-stusel="${id}" data-k="${k}">${opts.map(([v, l]) => `<option value="${esc(v)}"${String(o[k]) === String(v) ? " selected" : ""}>${esc(l)}</option>`).join("")}</select></label>`;
  const tiles = (k, label, opts, cls = "") => `<div class="stu-f"><span>${label}</span><div class="stu-tiles ${cls}">${opts.map(([v, l, st = ""]) => `<button type="button" class="stu-tile${String(o[k]) === String(v) ? " on" : ""}" data-act="stustc" data-w="${id}" data-k="${k}" data-v="${esc(v)}"${st ? ` style="${st}"` : ""}>${l}</button>`).join("")}</div></div>`;
  const font = tiles("font", "Font", fonts.map(f => [f, esc(f), `font-family:'pcf ${esc(f)}',sans-serif`]), "fonts");
  if (which === "cap") return `${font}${tiles("anim", "Word being said", [["pop", "Pops"], ["box", "In a box"], ["fill", "Fills in"], ["none", "Plain"]])}
    ${tiles("per", "Words at a time", [1, 2, 3, 4, 5].map(n => [n, String(n)]), "nums")}${rg("size", "Size", 60, 200, 1, v => v)}${rg("outline", "Outline", 0, 14, 1, v => v || "None")}
    ${sw("color", "Text")}${o.anim !== "none" ? sw("hi", "Word being said") : ""}${tg("upper", "Capital letters")}${tg("shadow", "Shadow")}${tg("bg", "Background behind the words")}${o.bg ? sw("bgc", "Background colour") : ""}
    ${rg("y", "Place (down the screen)", 5, 95, 1, v => v + "%")}`;
  const anim = `${tiles("in", "Comes in", [["none", "None"], ["fade", "Fade"], ["pop", "Pop"], ["zoom", "Zoom in"], ["down", "Slide down"], ["up", "Slide up"], ["bounce", "Bounce"], ["words", "Word by word"]])}
    ${tiles("out", "Goes out", [["none", which === "hook" ? "Stays" : "Fade"], ["fade", "Fade"], ["pop", "Pop out"], ["zoom", "Zoom out"], ["up", "Slide up"], ["down", "Slide down"]].filter((x, i, a) => a.findIndex(y => y[1] === x[1]) === i))}
    ${tiles("speed", "Speed", [["quick", "Quick"], ["normal", "Normal"], ["slow", "Slow"]], "nums")}`;
  return `${font}${rg("size", "Size", 60, 160, 1, v => v)}${sw("color", "Text")}${tg("bg", "Box behind it")}${o.bg ? sw("bgc", "Box colour") : ""}${rg("outline", "Outline", 0, 14, 1, v => v || "None")}
    ${tg("upper", "Capital letters")}${rg("y", "Place (down the screen)", 5, 95, 1, v => v + "%")}${anim}`;
}
const stuStyleObj = w => w === "cap" ? S.stu.d.capst : w === "hook" ? S.stu.d.hookst : w.startsWith("tx:") ? S.stu.d.texts[+w.slice(3)] : null;
function stuStyleSet(w, k, v) {
  const o = stuStyleObj(w); if (!o) return;
  if (k === "y" && o.y == null && w !== "cap" && w !== "hook") o.y = 50;
  o[k] = v; stuChanged();
  if (["bg", "anim"].includes(k)) stuProps();        // what's shown depends on it
}
// the panel on the right: the settings of what's picked on the timeline
function stuProps() {
  const el = $("#stuprops"), [j, c] = stuCur(); if (!el || !c) return;
  if (!S.tpl?.builtin && !S.stu.tplAsked) { S.stu.tplAsked = true; loadTpls().then(() => S.view === "studio" && stuProps()); }
  const D = S.stu.d, st = c.studio || {}, L = stuLen(c), sel = S.stu.sel, T = stuSpan(c, stuMap(c));
  const range = (k, label, min, max, step, val, f, on = "stum") => `<label class="stu-f"><span>${label}<b>${f(val)}</b></span><input type="range" min="${min}" max="${max}" step="${step}" value="${val}" data-${on}="${k}"></label>`;
  if (sel === "music" && stuHasSong(c) && D.music) {
    const M = D.music;
    el.innerHTML = `<div class="stu-ph"><b>Music</b><button class="stu-x" data-act="studropmusic" title="Take the music off">${ic("trash")}</button></div><div class="stu-scroll">
      <div class="stu-song">${ic("radio")}<span><b>${esc(st.music_name || "Song")}</b><small>${mmss(st.music_dur || 0)}</small></span></div>
      <div class="stu-grp"><h5>Volume</h5>${range("vol", "Music", 0, 100, 1, M.vol, v => v + "%")}${range("own", "Clip's own sound", 0, 150, 1, D.own ?? 100, v => v + "%", "stuo")}</div>
      <div class="stu-grp"><h5>Timing</h5>${range("at", "Start the song at", 0, Math.max(0, Math.floor((st.music_dur || 1) - 1)), 0.5, M.at, mmss)}${range("fade_in", "Fade in", 0, 5, 0.1, M.fade_in, v => (+v).toFixed(1) + " s")}${range("fade_out", "Fade out", 0, 5, 0.1, M.fade_out, v => (+v).toFixed(1) + " s")}</div></div>`;
    return;
  }
  if (sel === "own") {
    el.innerHTML = `<div class="stu-ph"><b>Original sound</b></div><div class="stu-scroll">
      <div class="stu-grp"><h5>The clip's own sound</h5>${range("own", "Volume", 0, 150, 1, D.own ?? 100, v => v + "%", "stuo")}
        <p class="stu-note">0% mutes it. Above 100% makes quiet talking louder.</p>
        <button class="btn sm" data-act="stumute">${ic("radio")}${(D.own ?? 100) ? "Mute it" : "Turn it back on"}</button></div></div>`;
    return;
  }
  if ((sel === "caps" || sel.startsWith("cap:")) && D.words) {
    const gs = stuGroups(D.words, Math.max(1, Math.min((D.capst || stuLook(c)?.cap)?.per || 3, 5)));
    const tab = S.stu.ctab || "text";
    if (el.dataset.k === "caps:" + tab + ":" + gs.length && el.querySelector(":focus")) return;     // typing: leave it be
    el.dataset.k = "caps:" + tab + ":" + gs.length;
    el.innerHTML = `<div class="stu-ph"><b>Captions</b><span class="stu-phn">${gs.length} line${gs.length === 1 ? "" : "s"}</span></div>
      <div class="stu-seg stu-ctabs"><button type="button" data-act="stuctab" data-k="text" aria-pressed="${tab === "text"}">Text</button><button type="button" data-act="stuctab" data-k="look" aria-pressed="${tab === "look"}">Look</button></div>
      <div class="stu-scroll">${tab === "look" ? (D.capst ? stuStyleCtl("cap", {...D.capst, y: D.capst.y ?? Math.round((S.stu.lay?.cap_y || 1380) / 19.2)}) : `<p class="stu-none">No caption style on this clip.</p>`)
        : `<p class="stu-note">Fix any word. Click a time to hear that line, drag it left or right to move the line.</p>
        <button type="button" class="btn sm stu-addl" data-act="stucapadd">${ic("plus")}Add a line at the playhead</button>
        <div class="stu-caps" id="stucapl">${gs.map((g, i) => `<div class="stu-crow" data-ci="${i}"><button type="button" class="stu-ct" data-act="stucapgo" data-k="cap:${i}">${stuTc(g.s)}</button>
          <input data-stucap="cap:${i}" value="${esc(g.ws.map(w => w.w).join(" "))}" maxlength="200"><button type="button" class="stu-plus" data-act="stucapdel" data-k="cap:${i}" title="Take this line off" aria-label="Take this line off">${ic("x")}</button></div>`).join("") || `<p class="stu-none">No words heard in this clip.</p>`}</div>`}</div>`;
    return;
  }
  if (sel === "hook" && D.words) {
    const lk = stuLookD(c), outs = lk?.hook?.out && lk.hook.out !== "none";
    el.innerHTML = `<div class="stu-ph"><b>Heading</b></div><div class="stu-scroll">
      <div class="stu-grp"><h5>Text</h5><input class="stu-in1" data-stuhook value="${esc(D.hook || "")}" maxlength="60" placeholder="The line on top of the clip"></div>
      <div class="stu-grp"><h5>Timing</h5>${range("hook_at", "Comes in at", 0, Math.max(0.1, T - 1), 0.05, D.hook_at || 0, stuTc, "stuh")}
        ${outs ? range("hook_after", "Stays for", 1, 30, 0.1, D.hook_after || 4, v => (+v).toFixed(1) + " s", "stuh") : `<p class="stu-note">It stays to the end (its brand kit keeps it on). Pick a brand kit with a heading that goes out to time how long it stays.</p>`}
        </div>${D.hookst ? `<div class="stu-grp"><h5>How it looks</h5>${stuStyleCtl("hook", {...D.hookst, y: D.hookst.y ?? Math.round((S.stu.lay?.hook_y || 300) / 19.2)})}</div>` : ""}</div>`;
    return;
  }
  if (sel.startsWith("tx:") && D.texts?.[+sel.slice(3)]?.wm) {       // the watermark: the campaign's options, for this clip
    const i = +sel.slice(3), x = D.texts[i], w = x.wm, fonts = Object.keys(S.tpl?.fonts || {"Poppins ExtraBold": 1});
    const tl = (k, label, opts, cls = "") => `<div class="stu-f"><span>${label}</span><div class="stu-tiles ${cls}">${opts.map(([v, l, st = ""]) => `<button type="button" class="stu-tile${String(w[k]) === String(v) ? " on" : ""}" data-act="stuwm" data-i="${i}" data-k="${k}" data-v="${esc(v)}" style="${st}">${l}</button>`).join("")}</div></div>`;
    const rg = (k, label, min, max, step, f) => `<label class="stu-f"><span>${label}<b>${f(w[k])}</b></span><input type="range" min="${min}" max="${max}" step="${step}" value="${w[k]}" data-stuwmf="${k}" data-i="${i}"></label>`;
    el.innerHTML = `<div class="stu-ph"><b>Watermark</b><button class="stu-x" data-act="studel" data-k="${sel}" title="Take it off this clip">${ic("trash")}</button></div><div class="stu-scroll">
      <div class="stu-grp"><h5>Text</h5><input class="stu-in1" data-stutx="${i}" value="${esc(x.text)}" maxlength="40" placeholder="@yourname"><p class="stu-note">From this video's campaign. Changes here are for this clip only. Drag it on the video to set where it starts.</p></div>
      <div class="stu-grp"><h5>How it moves</h5>${tl("motion", "Moves", [["still", "Stays put"], ["drift", "Drifts"], ["bounce", "Bounces"], ["corners", "Jumps corners"]])}
        ${w.motion !== "still" ? tl("speed", "Speed", [["slow", "Slow"], ["normal", "Normal"], ["fast", "Fast"]], "nums") : ""}
        ${tl("show", "Shows", [["always", "All the time"], ["every", "Now and then"]])}
        ${w.show === "every" ? rg("on", "For", 1, 30, 0.5, v => (+v).toFixed(1) + " s") + rg("every", "Every", 2, 60, 1, v => v + " s") : ""}</div>
      <div class="stu-grp"><h5>How it looks</h5>${rg("opacity", "Opacity", 5, 100, 1, v => v + "%")}${rg("size", "Size", 24, 160, 1, v => v)}
        <div class="stu-f"><span>Colour</span><div class="stu-sw">${["FFFFFF", "000000", "FF8B33", "FFE600", "FF2E63", "2EC4FF"].map(c => `<button type="button" class="swc${w.color === c ? " on" : ""}" style="background:#${c}" data-act="stuwm" data-i="${i}" data-k="color" data-v="${c}" aria-label="#${c}"></button>`).join("")}</div></div>
        ${tl("font", "Font", fonts.map(f => [f, esc(f), `font-family:'pcf ${esc(f)}',sans-serif`]), "fonts")}</div></div>`;
    return;
  }
  if (sel.startsWith("tx:") && D.texts?.[+sel.slice(3)]) {
    const i = +sel.slice(3), x = D.texts[i];
    el.innerHTML = `<div class="stu-ph"><b>Text</b><button class="stu-x" data-act="studel" data-k="${sel}" title="Take it off">${ic("trash")}</button></div><div class="stu-scroll">
      <div class="stu-grp"><h5>Text</h5><input class="stu-in1" data-stutx="${i}" value="${esc(x.text)}" maxlength="80" placeholder="Type your text">${x.wm ? `<p class="stu-note">The campaign's watermark. On the saved clip it ${({still: "stays where it is", drift: "drifts around the screen", bounce: "bounces off the edges", corners: "jumps between the corners"})[x.wm.motion] || "moves"}${x.wm.show === "every" ? `, ${x.wm.on} s every ${x.wm.every} s` : ""}. Changes here are for this clip only.</p>` : ""}</div>
      <div class="stu-grp"><h5>Timing</h5>${range("at", "Comes in at", 0, Math.max(0.1, T - 0.3), 0.05, x.at, stuTc, "stut")}${range("dur", "Stays for", 0.3, Math.max(0.3, Math.min(60, T - x.at)), 0.05, x.dur, v => (+v).toFixed(1) + " s", "stut")}
        <button class="btn sm" data-act="stuhere" data-k="${sel}">${ic("clock")}Move it to the playhead</button></div>
      <div class="stu-grp"><h5>How it looks</h5>${stuStyleCtl(sel, {...x, y: x.y ?? 50})}</div></div>`;
    return;
  }
  if (sel.startsWith("pc:")) {
    const m = stuMap(c), x = m.pieces[+sel.slice(3)];
    if (x) {
      el.innerHTML = `<div class="stu-ph"><b>Part of the video</b><button class="stu-x" data-act="stucutpc" data-k="${sel}" title="Delete it (Delete)">${ic("trash")}</button></div><div class="stu-scroll">
        <div class="stu-grp"><h5>${stuTc(x.o)} to ${stuTc(x.o + x.len)}</h5><p class="stu-note">${x.len.toFixed(1)} s. Drag it along the timeline to move it, or pull its ends to trim it. Its captions and heading go with it.</p>
          <button class="btn sm stu-danger" data-act="stucutpc" data-k="${sel}">${ic("trash")}Delete it</button>
          <button class="btn sm" data-act="stucutpc" data-k="${sel}" data-close="1">${ic("trash")}Delete it and close the gap</button></div>
        ${m.segs.some(g => g.gap) ? `<div class="stu-grp"><h5>Gaps</h5><p class="stu-note">The gaps between pieces show the background colour.</p><button class="btn sm" data-act="stupack">${ic("scissors")}Close all the gaps</button></div>` : ""}</div>`;
      return;
    }
  }
  if (sel.startsWith("im:") && D.images?.[+sel.slice(3)]) {
    const i = +sel.slice(3), x = D.images[i];
    el.innerHTML = `<div class="stu-ph"><b>${x.camp ? "Campaign logo" : "Picture"}</b><button class="stu-x" data-act="studel" data-k="${sel}" title="Take it off (Delete)">${ic("trash")}</button></div><div class="stu-scroll">
      <div class="stu-grp"><div class="stu-imp"><img src="${stuImgUrl(x)}" alt=""></div>${x.camp ? `<p class="stu-note">From this video's campaign. Move it, resize it or take it off: only this clip changes.</p>` : ""}</div>
      <div class="stu-grp"><h5>Timing</h5>${range("at", "Comes in at", 0, Math.max(0.1, T - 0.2), 0.05, x.at, stuTc, "stui")}${range("dur", "Stays for", 0.2, Math.max(0.2, T - x.at), 0.05, x.dur, v => (+v).toFixed(1) + " s", "stui")}
        <button class="btn sm" data-act="stuhere" data-k="${sel}">${ic("clock")}Move it to the playhead</button></div>
      <div class="stu-grp"><h5>Size</h5>${range("w", "Width", 2, 150, 0.5, x.w, v => Math.round(v) + "%", "stui")}<p class="stu-note">Drag it on the video to move it, or pull its corner.</p></div></div>`;
    return;
  }
  if (sel.startsWith("snd:") && D.sounds[+sel.slice(4)]) {
    const i = +sel.slice(4), s = D.sounds[i], it = stuSnd(s.id);
    el.innerHTML = `<div class="stu-ph"><b>${esc(it?.name || "Sound")}</b><button class="stu-x" data-act="studel" data-k="${sel}" title="Take it off">${ic("trash")}</button></div><div class="stu-scroll">
      <div class="stu-grp"><h5>Sound effect</h5>${it ? `<div class="stu-lrow on"><button type="button" class="stu-hear" data-act="stuhear" data-u="${esc(it.url)}" aria-label="Listen">${ic("play")}</button><span class="stu-ln"><b>${esc(it.name)}</b><small>${(it.dur || 0).toFixed(1)} s</small></span></div>` : ""}
        ${range("at", "Plays at", 0, Math.max(0.1, T - 0.1), 0.05, s.at, stuTc, "stus")}${range("vol", "Volume", 0, 150, 1, s.vol, v => v + "%", "stus")}
        <button class="btn sm" data-act="stuhere" data-k="${sel}">${ic("clock")}Move it to the playhead</button></div></div>`;
    return;
  }
  if (sel.startsWith("fx:") && D.effects[+sel.slice(3)]) {
    const i = +sel.slice(3), e = D.effects[i], [name, , what] = STU_FX[e.kind];
    el.innerHTML = `<div class="stu-ph"><b>${name}</b><button class="stu-x" data-act="studel" data-k="${sel}" title="Take it off">${ic("trash")}</button></div><div class="stu-scroll">
      <div class="stu-grp"><h5>Effect</h5><p class="stu-note">${what}.</p>
        ${range("at", "Starts at", 0, Math.max(0.1, (stuSpd(e) ? L : T) - 0.2), 0.05, e.at, stuTc, "stue")}${range("dur", "Lasts", 0.2, stuSpd(e) ? Math.min(10, L) : Math.min(60, T), 0.05, e.dur, v => (+v).toFixed(1) + " s", "stue")}
        ${e.kind === "zoom" ? range("amt", "How far", 5, 60, 1, e.amt ?? 20, v => v + "%", "stue") : ""}
        <button class="btn sm" data-act="stuhere" data-k="${sel}">${ic("clock")}Move it to the playhead</button></div></div>`;
    return;
  }
  el.innerHTML = `<div class="stu-ph"><b>Clip</b></div><div class="stu-scroll">
    <div class="stu-grp"><h5>Brand kit</h5><div class="stu-chipw">${S.tpl?.builtin ? tplChip("stu_tpl", c.template, {made: !tplOf(c.template)}) : `<button type="button" class="stu-cur" data-act="stutool" data-k="style">${ic("palette")}<span><b>Brand kit</b><small>Click to change it</small></span></button>`}</div></div>
    <div class="stu-grp"><h5>On the clip</h5><dl class="stu-dl"><dt>Length</dt><dd>${fmt((D.range || [0, stuMap(c).total])[1] - (D.range || [0])[0])}</dd><dt>Music</dt><dd>${D.music ? esc(st.music_name || "Song") : "None"}</dd>
      <dt>Sounds</dt><dd>${D.sounds.length || "None"}</dd><dt>Effects</dt><dd>${D.effects.length || "None"}</dd><dt>Look</dt><dd>${esc((STU_LOOKS.find(x => x[0] === D.look) || STU_LOOKS[0])[1])}</dd></dl></div>
    <div class="stu-grp"><h5>Change</h5><button class="btn sm" data-act="stuopen">${ic("scissors")}Text and length</button></div>
    <div class="stu-grp"><h5>File</h5><a class="btn sm" href="/media/${j.id}/${esc(c.file)}?download=1">${ic("down")}Download the clip</a></div></div>`;
}
// the timeline: a toolbar, the ruler, and a row for each layer; click a layer to pick it, drag it to move it
function stuTl() {
  const el = $("#stutime"), [, c] = stuCur(); if (!el || !c) return;
  if (c.status === "done" && !stuLayOk(c) && S.stu.lay?.state === "waiting") {
    el.innerHTML = `<div class="stu-tprep" role="status"><b>Editable layers are taking longer than expected</b><span>You can still play or download the finished clip.</span><button type="button" class="btn sm" data-act="stulayerretry">Check layer progress</button></div>`;
    return;
  }
  if (c.status === "done" && !stuLayOk(c) && S.stu.lay?.state !== "no") {     // the layers are being got ready: no half timeline
    const step = S.stu.lay?.step || "Preparing editable layers";
    if ($("[data-layer-step]", el)?.textContent !== step)
      el.innerHTML = `<div class="stu-tprep" role="status"><span class="tpv-spin" aria-hidden="true"></span><b data-layer-step>${esc(step)}</b><span>You can play or download the clip now.</span></div>`;
    return;
  }
  if (S.stu.lay?.error && !stuLayOk(c)) {
    el.innerHTML = `<div class="stu-tprep" role="status"><b>Couldn't prepare editable layers</b><span>${esc(S.stu.lay.error)}</span><button type="button" class="btn sm" data-act="stulayerretry">Retry layers</button></div>`;
    return;
  }
  const D = S.stu.d, M = D.music, st = c.studio || {}, m = stuMap(c), T = stuSpan(c, m), pc = x => (x / T * 100).toFixed(3) + "%";
  const O = x => stuOut(m, x), OE = x => stuOut(m, x, true), rg = D.range || [0, m.total];
  const ramp = M ? `--fi:${(M.fade_in / Math.max(0.1, rg[1]) * 100).toFixed(2)}%;--fo:${(Math.min(M.fade_out, rg[1] / 2) / Math.max(0.1, rg[1]) * 100).toFixed(2)}%;--vol:${(0.25 + M.vol / 100 * 0.75).toFixed(2)}` : "";
  const ticks = stuTicks(T);
  const layer = (k, icon, label, inner, on, n = 1) => `<div class="stu-row${on ? " on" : ""}"${n > 1 ? ` style="height:${n * 24 + 2}px"` : ""}><span class="stu-rl">${ic(icon)}${label}</span><div class="stu-track" data-seek>${inner}</div></div>`;
  const lanes = list => {                  // blocks that overlap in time go one under the other, each in a lane of its own
    const ord = list.map(([a, b], i) => [a, b, i]).sort((p, q) => p[0] - q[0]), ends = [], lane = [];
    for (const [a, b, i] of ord) { let k = ends.findIndex(e => e <= a + 0.01); if (k < 0) k = ends.push(0) - 1; ends[k] = b; lane[i] = k; }
    return {lane, n: Math.max(1, ends.length), at: i => ends.length > 1 ? `top:${2 + lane[i] * 24}px;bottom:auto;height:20px;` : ""};
  };
  const grips = k => `<i class="stu-grip l" data-grip="${k}:l"></i><i class="stu-grip" data-grip="${k}:r"></i>`;
  const fxAt = D.effects.map(e => { const a = stuSpd(e) ? O(e.at) : e.at; return [a, stuSpd(e) ? OE(e.at + e.dur) : e.at + e.dur]; }), fxL = lanes(fxAt);
  const fx = D.effects.map((e, i) => { const [a, b] = fxAt[i], w = b - a;
    return `<button type="button" class="stu-blk fx-${e.kind}${S.stu.sel === "fx:" + i ? " on" : ""}" data-act="stusel" data-k="fx:${i}" data-drag="fx:${i}" style="${fxL.at(i)}left:${pc(a)};width:${pc(w)}"><b>${STU_FX[e.kind][0]}</b>${grips("fx:" + i)}</button>`; }).join("");
  const snd = D.sounds.map((s, i) => `<button type="button" class="stu-pin${S.stu.sel === "snd:" + i ? " on" : ""}" data-act="stusel" data-k="snd:${i}" data-drag="snd:${i}" style="left:${pc(s.at)}">${ic("play")}<b>${esc(stuSnd(s.id)?.name || s.id)}</b></button>`).join("");
  const cover = `/media/${S.stu.jid}/${esc(c.cover)}?v=${c.version}`;
  const pieces = m.pieces.map((x, i) => `<button type="button" class="stu-pc${S.stu.sel === "pc:" + i ? " on" : ""}" data-act="stusel" data-k="pc:${i}" data-drag="pc:${i}" style="left:${pc(x.o)};width:${pc(x.len)};background-image:url('${cover}')">
      ${i === 0 ? `<b>${esc(c.title || c.hook || "Clip")}</b>` : ""}${grips("pc:" + i)}</button>`).join("");
  const lk = stuLook(c), lay = stuLayOk(c), capOff = (D.capst || lk?.cap)?.show === false;
  const cgs = lay && D.words?.length && !capOff ? stuGroups(D.words, Math.max(1, Math.min((D.capst || lk?.cap)?.per || 3, 5))) : [];
  const ca = cgs.length ? D.words[0].s : 0, cb = cgs.length ? D.words[D.words.length - 1].e : 0;
  const caps = cgs.length ? `<button type="button" class="stu-blk stu-capl${S.stu.sel === "caps" || S.stu.sel.startsWith("cap:") ? " on" : ""}" data-act="stusel" data-k="caps" data-drag="caps"
      style="left:${pc(ca)};width:${pc(Math.max(0.3, cb - ca))}"><b>Captions</b>${grips("caps:0")}</button>${S.stu.capi != null && cgs[S.stu.capi] ? `<i class="stu-cline" style="left:${pc(cgs[S.stu.capi].s)};width:${pc(Math.max(0.1, cgs[S.stu.capi].e - cgs[S.stu.capi].s))}"></i>` : ""}` : "";
  const hs = D.hookst || lk?.hook, outs = hs?.out && hs.out !== "none", ha = D.hook_at || 0, hb = outs ? ha + (D.hook_after || 4) : Math.max(m.total, rg[1]), hookOff = hs?.show === false;
  const ramps = (h, len) => { const sp = HK_SPEED[h?.speed] || .45, k = x => Math.min(48, x / Math.max(0.1, len) * 100).toFixed(2) + "%";   // its animation in and out
    return (h?.in && h.in !== "none" ? `<i class="stu-ramp in" style="width:${k(sp)}"></i>` : "") + (h?.out && h.out !== "none" ? `<i class="stu-ramp out" style="width:${k(sp)}"></i>` : ""); };
  const txL = lanes((D.texts || []).map(x => x.wm ? [-9, -9] : [x.at, x.at + x.dur])), imL = lanes((D.images || []).map(x => [x.at, x.at + x.dur]));
  const wms = (D.texts || []).map((x, i) => x.wm ? `<button type="button" class="stu-blk stu-wml${S.stu.sel === "tx:" + i ? " on" : ""}" data-act="stusel" data-k="tx:${i}" style="left:${pc(x.at)};width:${pc(x.dur)}"><b>${esc(x.text)} · ${({still: "stays put", drift: "drifts", bounce: "bounces", corners: "jumps corners"})[x.wm.motion] || ""}</b></button>` : "").join("");
  const txs = (D.texts || []).map((x, i) => x.wm ? "" : `<button type="button" class="stu-blk stu-txl${S.stu.sel === "tx:" + i ? " on" : ""}" data-act="stusel" data-k="tx:${i}" data-drag="tx:${i}" style="${txL.at(i)}left:${pc(x.at)};width:${pc(x.dur)}">${ramps(x, x.dur)}<b>${x.wm ? "Watermark: " : x.camp ? "Campaign: " : ""}${esc(x.text)}</b>${grips("tx:" + i)}</button>`).join("");
  const ims = (D.images || []).map((x, i) => `<button type="button" class="stu-blk stu-iml${S.stu.sel === "im:" + i ? " on" : ""}" data-act="stusel" data-k="im:${i}" data-drag="im:${i}" style="${imL.at(i)}left:${pc(x.at)};width:${pc(x.dur)}"><img src="${stuImgUrl(x)}" alt=""><b>${x.camp ? "Campaign logo" : "Picture"}</b>${grips("im:" + i)}</button>`).join("");
  const hookBlk = lay && D.hook && !hookOff ? `<button type="button" class="stu-blk stu-hkb${S.stu.sel === "hook" ? " on" : ""}" data-act="stusel" data-k="hook" data-drag="hook" style="left:${pc(ha)};width:${pc(Math.max(0.3, hb - ha))}">${ramps(hs, hb - ha)}<b>${esc(D.hook)}</b>${outs ? grips("hook:0") : `<i class="stu-grip l" data-grip="hook:0:l"></i>`}</button>` : "";
  const pcSel = S.stu.sel.startsWith("pc:") ? m.pieces[+S.stu.sel.slice(3)] : null;
  const band = `<div class="stu-band" style="left:${pc(rg[0])};width:${pc(rg[1] - rg[0])}" title="The part that's exported"><i data-band="l" title="Drag: where the finished clip starts"></i><i data-band="r" title="Drag: where the finished clip ends"></i></div>`;
  el.innerHTML = `<div class="stu-tbar"><span class="stu-tbt">Timeline</span>
      <button type="button" class="stu-tb" data-act="stusplit" title="Split the video at the playhead (S)">${ic("scissors")}Split</button>
      ${pcSel ? `<button type="button" class="stu-tb bad" data-act="stucutpc" data-k="${S.stu.sel}">${ic("trash")}Delete this part</button>` : ""}
      <i class="stu-tsep"></i>
      <button type="button" class="stu-tb" data-act="stutool" data-k="text">${ic("plus")}Text</button>
      <button type="button" class="stu-tb" data-act="stutool" data-k="effects">${ic("plus")}Effect</button><button type="button" class="stu-tb" data-act="stutool" data-k="sounds">${ic("plus")}Sound</button>
      ${stuHasSong(c) ? "" : `<button type="button" class="stu-tb" data-act="stutool" data-k="music">${ic("plus")}Music</button>`}
      <span class="grow"></span><span class="stu-tbt stu-exl">Exported: ${stuTc(rg[0])} to ${stuTc(rg[1])}</span>${D.range ? `<button type="button" class="stu-tb" data-act="sturange" title="Export the whole clip again">Whole clip</button>` : ""}
      <label class="stu-zoom" title="Zoom the timeline (Ctrl + scroll)"><button type="button" class="stu-zb" data-act="stuzoomby" data-k="-1" aria-label="Zoom out">${ic("minus")}</button>
        <input type="range" min="0" max="1" step="0.001" value="${stuZv(S.stu.zoom || 1)}" data-stuzoom aria-label="Zoom the timeline">
        <button type="button" class="stu-zb" data-act="stuzoomby" data-k="1" aria-label="Zoom in">${ic("plus")}</button></label></div>
    <div class="stu-lanes" id="stulanes"><div class="stu-lw" style="--z:${S.stu.zoom || 1}"><div class="stu-ruler" data-seek>${ticks}${band}</div>
    ${layer("video", "film", "Video", pieces, S.stu.sel === "video" || S.stu.sel.startsWith("pc:"))}
    ${lay ? layer("caps", "chat", "Captions", caps || `<span class="stu-empty">${capOff ? "Captions are off. Turn them on in Captions, Look" : "No words heard in this clip"}</span>`, S.stu.sel === "caps" || S.stu.sel.startsWith("cap:")) : ""}
    ${lay && !hookOff ? layer("hook", "sliders", "Heading", hookBlk || `<span class="stu-empty">No heading</span>`, S.stu.sel === "hook") : ""}
    ${layer("tx", "chat", "Text", txs || `<span class="stu-empty">Add your own text from Text</span>`, S.stu.sel.startsWith("tx:"), txL.n)}
    ${wms ? layer("wm", "eye", "Watermark", wms, (D.texts || []).some((x, i) => x.wm && S.stu.sel === "tx:" + i)) : ""}
    ${lay ? layer("im", "plusc", "Pictures", ims || `<span class="stu-empty">Add a picture or a sticker from Pictures</span>`, S.stu.sel.startsWith("im:"), imL.n) : ""}
    ${layer("fx", "eye", "Effects", fx || `<span class="stu-empty">Add zooms, shakes, flashes and slow motion from Effects</span>`, S.stu.sel.startsWith("fx:"), fxL.n)}
    ${layer("own", "radio", "Original", `<button type="button" class="stu-bar own" data-act="stusel" data-k="own" style="right:auto;width:${pc(m.total)}"><i class="stu-wave" style="--fi:0%;--fo:0%;--vol:${(0.2 + Math.min(150, D.own ?? 100) / 150 * 0.8).toFixed(2)}"></i><b class="stu-lab">Clip's own sound · ${D.own ?? 100}%</b></button>`, S.stu.sel === "own")}
    ${layer("music", "radio", "Music", stuHasSong(c) && M ? `<button type="button" class="stu-bar mus" data-act="stusel" data-k="music" style="right:auto;width:${pc(rg[1])};${ramp}"><i class="stu-wave"></i><b class="stu-lab">${esc(st.music_name || "Song")}</b></button>`
      : `<button type="button" class="stu-add" data-act="stutool" data-k="music">${ic("plus")}Add music</button>`, S.stu.sel === "music")}
    ${layer("snd", "play", "Sounds", snd || `<span class="stu-empty">Add booms, whooshes and dings from Sounds</span>`, S.stu.sel.startsWith("snd:"))}
    <i class="stu-shd" style="--a:0;--b:${(rg[0] / T).toFixed(5)}"></i><i class="stu-shd" style="--a:${(rg[1] / T).toFixed(5)};--b:1"></i>
    <i class="stu-snapl" id="stusnap" hidden></i><i class="stu-head" id="stuhead"><b></b></i></div></div>`;
  const ln = $("#stulanes"); if (ln && S.stu.scroll) ln.scrollLeft = S.stu.scroll;
}
const STU_STEPS = [0.1, 0.2, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60];
function stuTicks(L) {
  const ln = $("#stulanes"), rl = ln ? parseFloat(getComputedStyle(ln).getPropertyValue("--rl")) || 96 : 96, w = ((ln?.clientWidth || 900) - rl - 10) * (S.stu.zoom || 1), pps = w / L;
  const step = STU_STEPS.find(x => x * pps >= 64) || 60, lab = x => step < 1 ? `${mmss(x)}.${Math.round((x % 1) * 10) % 10}` : mmss(x);
  const out = [];
  for (let k = 0; k * step <= L + 1e-6; k++) { const x = +(k * step).toFixed(3); out.push(`<span style="left:${(x / L * 100).toFixed(3)}%"><i></i>${lab(x)}</span>`); }
  return out.join("");
}
function stuState() {
  const [, c] = stuCur(), b = $("#stuexp"), bd = $("#stuexpdl"), t = $("#stustate"); if (!c || !b) return;
  const dirty = stuDirty(c), busy = c.status !== "done";
  b.disabled = busy || !dirty;
  b.innerHTML = busy && !S.stu.dl ? `<span class="tpv-spin"></span>Saving…` : `${ic("check")}Save`;
  if (bd) { bd.disabled = busy; bd.innerHTML = busy && S.stu.dl ? `<span class="tpv-spin"></span>Exporting…` : `${ic("down")}Export`; }
  t.textContent = busy ? "" : c.studio_error ? c.studio_error : dirty ? "Not saved" : stuHasWork(c) ? "Saved" : "";
  t.className = "stu-state" + (c.studio_error ? " bad" : dirty ? " dirty" : "");
  const u = $("#stuundo"), r = $("#sturedo"); if (u) u.disabled = !S.stu.hist?.length; if (r) r.disabled = !S.stu.fut?.length;
}
function stuMark() {                       // the draft as it is now becomes the next step back
  const cur = JSON.stringify(S.stu.d);
  if (S.stu.last == null) S.stu.last = cur;
  if (cur === S.stu.last) return;
  const now = Date.now();
  if (now - (S.stu.markAt || 0) > 600 || !S.stu.hist?.length) { (S.stu.hist ||= []).push(S.stu.last); if (S.stu.hist.length > 100) S.stu.hist.shift(); }
  S.stu.markAt = now; S.stu.last = cur; S.stu.fut = [];
}
function stuReset() { S.stu.hist = []; S.stu.fut = []; S.stu.last = JSON.stringify(S.stu.d); S.stu.markAt = 0; }
function stuStep(back) {
  const from = back ? S.stu.hist : S.stu.fut, to = back ? S.stu.fut : S.stu.hist; if (!from?.length) return;
  to.push(S.stu.last); S.stu.last = from.pop(); S.stu.d = JSON.parse(S.stu.last); S.stu.markAt = 0;
  if (/^(fx|snd|tx|im):/.test(S.stu.sel)) { const [k, i] = S.stu.sel.split(":"); if (!(k === "fx" ? S.stu.d.effects : k === "tx" ? S.stu.d.texts || [] : k === "im" ? S.stu.d.images || [] : S.stu.d.sounds)[+i]) S.stu.sel = "video"; }
  if (S.stu.sel === "music" && !S.stu.d.music) S.stu.sel = "video";
  if (S.stu.sel.startsWith("pc:") && !(stuCur()[1] && stuMap(stuCur()[1]).pieces[+S.stu.sel.slice(3)])) S.stu.sel = "video";
  const tx = $("#stuside"); if (tx) tx.dataset.k = "";
  stuSide(); stuProps(); stuTl(); stuState();
}
const stuChanged = () => { stuMark(); stuTl(); stuState(); };
let stuRaf;
function stuStop() { cancelAnimationFrame(stuRaf); const a = $("#stua"); if (a) a.pause(); if (stuHear) { stuHear.pause(); stuHear = null; } }
const STU_SND = {};                 // the sound effects, loaded once, played as the playhead passes them
document.addEventListener("pointerdown", e => {
  const el = e.target.closest(".stu-gbox"); if (!el || !S.stu.d?.game_src) return;
  const g = S.stu.d.game_src, box = {x: g.x * 100, y: g.y * 100, w: g.w * 100, h: g.h * 100};
  boxDrag(e, el, el.parentElement, box, v => { S.stu.d.game_src = {x: v.x / 100, y: v.y / 100, w: v.w / 100, h: v.h / 100}; stuChanged(); }, {minW: 8, minH: 8});
}, true);
// a caption line's time, dragged: the whole line moves earlier or later (its mark on the timeline moves with it)
document.addEventListener("pointerdown", e => {
  const tb = e.target.closest("#stucapl .stu-ct"); if (!tb || !S.stu.d?.words) return;
  const [, c] = stuCur(); if (!c) return;
  const i = +tb.dataset.k.slice(4), gs = stuGroups(S.stu.d.words, Math.max(1, Math.min((S.stu.d.capst || stuLook(c)?.cap)?.per || 3, 5))), g = gs[i]; if (!g) return;
  const lo = i ? gs[i - 1].e + 0.02 : 0, hi = (gs[i + 1]?.s ?? stuSpan(c, stuMap(c))) - (g.e - g.s) - 0.02, s0 = g.s, x0 = e.clientX; let moved = false;
  const orig = g.ws.map(w => [w.s, w.e]); tb.setPointerCapture(e.pointerId);
  const mv = ev => {
    const dx = ev.clientX - x0; if (Math.abs(dx) > 3) moved = true; if (!moved) return;
    const ns = Math.max(lo, Math.min(hi, s0 + dx * 0.02)), k = ns - s0;
    g.ws.forEach((w, j) => { w.s = +(orig[j][0] + k).toFixed(3); w.e = +(orig[j][1] + k).toFixed(3); });
    tb.textContent = stuTc(ns); S.stu.capi = i; stuTl();
    stuSeek(ns);
  };
  const up = () => { tb.removeEventListener("pointermove", mv); tb.removeEventListener("pointerup", up); if (moved) { S.stu.ctDrag = Date.now(); stuChanged(); } };
  tb.addEventListener("pointermove", mv); tb.addEventListener("pointerup", up);
});
// the box round what's picked in the preview, with a corner to resize it
function stuSelBox(c, D) {
  const fr = $("#stuframe"), box = $("#stusel"); if (!fr || !box) return;
  const sel = S.stu.sel, el = sel === "caps" || sel.startsWith("cap:") ? $("#stucap") : sel === "hook" ? $("#stuhk .stu-hk") : sel.startsWith("tx:") ? $(`#stutx [data-i="${sel.slice(3)}"]`)
    : sel.startsWith("im:") ? $(`#stuim [data-i="${sel.slice(3)}"]`) : null;
  const a = fr.getBoundingClientRect();
  if (sel === "video" && !stuLayOk(c)) { box.hidden = true; return; }
  if (sel === "video") {                 // the video: its own box, clipped to the frame, with its corner to resize it
    const b = $("#stuv")?.getBoundingClientRect(); if (!b) { box.hidden = true; return; }
    const l = Math.max(0, b.left - a.left), t = Math.max(0, b.top - a.top), r = Math.min(a.width, b.right - a.left), bt = Math.min(a.height, b.bottom - a.top);
    box.hidden = false; box.classList.add("vid");
    Object.assign(box.style, {left: (l + 1) + "px", top: (t + 1) + "px", width: Math.max(10, r - l - 2) + "px", height: Math.max(10, bt - t - 2) + "px"});
    return;
  }
  box.classList.remove("vid");
  const vis = el && el.offsetWidth && parseFloat(getComputedStyle(el).opacity || 1) > 0.05 && (el.tagName === "IMG" || (el.textContent || "").trim());
  if (!vis) { box.hidden = true; return; }
  const b = el.getBoundingClientRect();
  box.hidden = false;
  Object.assign(box.style, {left: (b.left - a.left - 4) + "px", top: (b.top - a.top - 4) + "px", width: (b.width + 8) + "px", height: (b.height + 8) + "px"});
}
// what was pressed in the preview: a text layer, the heading, the captions, else the video itself
function stuHit(t) {
  const im = t.closest?.(".stu-im"); if (im) return "im:" + im.dataset.i;
  const tx = t.closest?.(".stu-tx"); if (tx) return "tx:" + tx.dataset.i;
  if (t.closest?.("#stuhk .stu-hk")) return "hook";
  if (t.closest?.("#stucap")) return "caps";
  if (t.closest?.("#stusel")) return S.stu.sel;
  return "video";
}
document.addEventListener("pointerdown", e => {
  const fr = e.target.closest?.("#stuframe"); if (!fr || e.button) return;
  const [, c] = stuCur(); if (!c || !S.stu.d) return;
  if (!stuLayOk(c)) { if (!e.target.closest(".stu-im")) S.stu.notReady = Date.now(); return; }
  const D = S.stu.d, rz = e.target.closest("[data-rz]"), hit = rz ? S.stu.sel : stuHit(e.target), a = fr.getBoundingClientRect();
  const fs = D.frame?.s || 1, x0 = e.clientX, y0 = e.clientY; let moved = false;
  if (hit.startsWith("tx:") && D.texts[+hit.slice(3)]?.wm) {          // the watermark: where it starts
    const i = +hit.slice(3), x = D.texts[i], el = e.target.closest(".stu-tx.wm"), a = fr.getBoundingClientRect(), x0 = e.clientX, y0 = e.clientY, s0 = {x: x.wm.x, y: x.wm.y};
    if (S.stu.sel !== hit) { S.stu.sel = hit; stuProps(); stuTl(); }
    e.preventDefault(); fr.setPointerCapture(e.pointerId); S.stu.wmDrag = i; let moved = false;
    const mv = ev => { const dx = (ev.clientX - x0) / a.width * 100, dy = (ev.clientY - y0) / a.height * 100; if (Math.abs(dx) + Math.abs(dy) > 0.5) moved = true;
      x.wm = {...x.wm, x: Math.round(Math.max(0, Math.min(100, s0.x + dx)) * 10) / 10, y: Math.round(Math.max(0, Math.min(100, s0.y + dy)) * 10) / 10};
      if (el) { el.style.left = x.wm.x + "%"; el.style.top = x.wm.y + "%"; el.style.opacity = (x.wm.opacity / 100).toFixed(2); } };
    const up = () => { fr.removeEventListener("pointermove", mv); fr.removeEventListener("pointerup", up); S.stu.wmDrag = null; if (moved) { S.stu.dragAt = Date.now(); stuChanged(); } };
    fr.addEventListener("pointermove", mv); fr.addEventListener("pointerup", up);
    return;
  }
  const obj = hit === "caps" ? D.capst : hit === "hook" ? D.hookst : hit.startsWith("tx:") ? D.texts[+hit.slice(3)] : hit.startsWith("im:") ? D.images[+hit.slice(3)] : null, isIm = hit.startsWith("im:");
  if (hit !== "video" && !obj) return;
  if (S.stu.sel !== hit) { S.stu.sel = hit; stuProps(); stuTl(); }
  e.preventDefault(); fr.setPointerCapture(e.pointerId);
  const L = S.stu.lay || {};
  const st = obj ? {w: obj.w, y: obj.y ?? (hit === "caps" ? Math.round((L.cap_y || 1380) / 19.2) : hit === "hook" ? Math.round((L.hook_y || 300) / 19.2) : 50), x: obj.x ?? 50, size: obj.size || (hit === "caps" ? 120 : 96)} : null;
  const f0 = {s: 1, x: 0, y: 0, bg: "000000", ...(D.frame || {})};
  const SN = 7;                                                    // snapping: within this many pixels
  const snap1 = (v, cands, px) => { let best = null; for (const [c, g] of cands) if (Math.abs(v - c) * px < SN && (!best || Math.abs(v - c) < Math.abs(v - best[0]))) best = [c, g]; return best; };
  const mv = ev => {
    const dx = ev.clientX - x0, dy = ev.clientY - y0; if (Math.abs(dx) + Math.abs(dy) > 3) moved = true; if (!moved) return;
    const gv = [], gh = [];                                        // guide lines to show: across (%), down (%)
    if (rz && obj && isIm) {               // a picture's corner: bigger or smaller, from its middle
      const k = Math.max(0.1, Math.min(6, 1 + (dx + dy) / 160)); obj.w = Math.round(Math.max(2, Math.min(150, st.w * k)) * 10) / 10;
      if (Math.abs(obj.w - 100) * a.width / 100 < SN) { obj.w = 100; gv.push(0, 100); }
    } else if (rz && obj) {                // the corner: bigger or smaller
      const k = Math.max(0.4, Math.min(2.5, 1 + (dx + dy) / 220)), lim = hit === "caps" ? [60, 200] : [60, 160];
      obj.size = Math.round(Math.max(lim[0], Math.min(lim[1], st.size * k)));
    } else if (obj) {                      // the line itself: moved anywhere; snaps to the middle, a third in, and the safe lines
      const lo = isIm ? -20 : 3, hi = isIm ? 120 : 97;
      let x = Math.max(lo, Math.min(hi, st.x + dx / a.width * 100)), y = Math.max(lo, Math.min(hi, st.y + dy / a.height * 100));
      const sx = snap1(x, [[50, 50], [33.3, 33.3], [66.7, 66.7]], a.width / 100), sy = snap1(y, [[50, 50], [15, 15], [80, 80], [33.3, 33.3], [66.7, 66.7]], a.height / 100);
      if (sx) { x = sx[0]; gv.push(sx[1]); } if (sy) { y = sy[0]; gh.push(sy[1]); }
      obj.x = Math.round(x * 10) / 10; obj.y = Math.round(y * 10) / 10;
    } else if (rz) {                       // the video's corner: bigger or smaller, around its middle; snaps to filling the frame
      const cx = a.left + a.width * (0.5 + f0.x), cy = a.top + a.height * (0.5 + f0.y);
      const d0 = Math.hypot(x0 - cx, y0 - cy) || 1, d1 = Math.hypot(ev.clientX - cx, ev.clientY - cy);
      let s = Math.max(0.2, Math.min(4, f0.s * d1 / d0));
      if (Math.abs(s - 1) * a.width < SN) { s = 1; gv.push(0, 100); gh.push(0, 100); }
      D.frame = {...f0, s: Math.round(s * 1000) / 1000};
    } else {                               // the video: moved freely; its middle and edges snap to the frame's middle and edges
      const s = f0.s, hs = s / 2;
      let x = Math.max(-1, Math.min(1, f0.x + dx / a.width)), y = Math.max(-1, Math.min(1, f0.y + dy / a.height));
      const sx = snap1(x, [[0, 50], [hs - 0.5, 0], [0.5 - hs, 100], [-hs, 50], [hs, 50]], a.width);
      const sy = snap1(y, [[0, 50], [hs - 0.5, 0], [0.5 - hs, 100], [-hs, 50], [hs, 50]], a.height);
      if (sx) { x = sx[0]; gv.push(sx[1]); } if (sy) { y = sy[0]; gh.push(sy[1]); }
      D.frame = {...f0, x: Math.round(x * 1000) / 1000, y: Math.round(y * 1000) / 1000};
    }
    const gd = $("#stuguides");
    if (gd) gd.innerHTML = gv.map(p => `<i class="v" style="left:${p}%"></i>`).join("") + gh.map(p => `<i class="h" style="top:${p}%"></i>`).join("");
  };
  const up = () => { fr.removeEventListener("pointermove", mv); fr.removeEventListener("pointerup", up); const gd = $("#stuguides"); if (gd) gd.innerHTML = "";
    if (!moved && hit !== "video" && stuNarrow()) stuSheet("props");
    if (moved) { S.stu.dragAt = Date.now(); stuChanged(); if (S.stu.tool === "crop" && hit === "video") stuSide(); if (obj) { const pr = $("#stuprops"); if (pr) pr.dataset.k = ""; stuProps(); } } };
  fr.addEventListener("pointermove", mv); fr.addEventListener("pointerup", up);
});
// the wheel over the video zooms it (a crop), around the middle; back to 100% shows all of it
stuWheel(e => {
  if (!e.target.closest?.("#stuframe") || !S.stu.d) return;
  if (!stuLayOk(stuCur()[1])) { e.preventDefault(); if (Date.now() - (S.stu.nrToast || 0) > 4000) { S.stu.nrToast = Date.now(); toast("Getting the clip's layers ready. You can move and size the video in a moment.", "warn"); } return; }
  e.preventDefault();
  const f = S.stu.d.frame || {s: 1, x: 0, y: 0, bg: "000000"}, raw = (f.s || 1) * Math.exp(-Math.max(-60, Math.min(60, e.deltaY)) * 0.004), ns = Math.abs(raw - 1) < 0.02 ? 1 : Math.max(0.2, Math.min(4, raw));
  S.stu.d.frame = {...f, s: Math.round(ns * 1000) / 1000};
  if (S.stu.sel !== "video") { S.stu.sel = "video"; stuProps(); stuTl(); }
  clearTimeout(S.stu.wheelT); S.stu.wheelT = setTimeout(() => { stuChanged(); if (S.stu.tool === "crop") stuSide(); }, 250);
});
// pictures (and the campaign's logo) over the clip, each at its moments
function stuImgs(D, t) {
  const box = $("#stuim"); if (!box) return;
  const want = (D.images || []).map(x => x.file).join("|");
  if (box.dataset.k !== want) { box.dataset.k = want; box.innerHTML = (D.images || []).map((x, i) => `<img class="stu-im" data-i="${i}" src="${stuImgUrl(x)}" alt="" draggable="false">`).join(""); }
  box.querySelectorAll(".stu-im").forEach(el => {
    const x = D.images[+el.dataset.i]; if (!x) return;
    const css = `left:${x.x}%;top:${x.y}%;width:${x.w}%;${t >= x.at && t < x.at + x.dur ? "" : "display:none"}`;
    if (el._css !== css) { el._css = css; el.style.cssText = css; }
  });
}
// a heading's lines as the clip breaks them (render._hook_events): one line, or two split where the wider is
// narrowest, never three; then smaller when still wider than 900 of the clip's 1080 pixels
const stuCtx = document.createElement("canvas").getContext("2d");
function stuFitLines(el, ovW) {
  const ws = [...el.querySelectorAll("i")]; if (!ws.length || !ovW) return;
  el.querySelectorAll("br").forEach(b => b.remove());
  const cs = getComputedStyle(el), px = parseFloat(cs.fontSize); stuCtx.font = `${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
  const w = ws.map(x => stuCtx.measureText(x.textContent).width), sp = stuCtx.measureText(" ").width;
  const line = (a, b) => w.slice(a, b).reduce((n, x) => n + x, 0) + sp * Math.max(0, b - a - 1);
  const max = ovW * 900 / 1080;
  let widest = line(0, ws.length);
  if (widest > max && ws.length > 1) {
    let best = 1, bw = 1e9;
    for (let k = 1; k < ws.length; k++) { const m = Math.max(line(0, k), line(k, ws.length)); if (m < bw) { bw = m; best = k; } }
    ws[best].before(document.createElement("br")); widest = bw;
  }
  if (widest > max) el.style.fontSize = (px * max / widest).toFixed(2) + "px";
}
if (document.fonts?.ready) document.fonts.ready.then(() => { const h = $("#stuhk"); if (h) h.dataset.k = ""; const t = $("#stutx"); if (t) t.dataset.k = ""; });
// the campaign's watermark where the clip has it at moment t (render.watermark_events: the same numbers, the same path)
const wmSeed = s => { let h = 2166136261; for (const ch of s) h = Math.imul(h ^ ch.charCodeAt(0), 16777619) >>> 0; return h; };
const wmRand = (seed, i, j) => { const a = (seed + i * 7919 + j * 104729 + 0x6D2B79F5) >>> 0; let t = Math.imul(a ^ (a >>> 15), 1 | a) >>> 0;
  t = ((t + (Math.imul(t ^ (t >>> 7), 61 | t) >>> 0)) >>> 0) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
function wmAt(wm, text, seed, t, tw) {
  const W = 1080, H = 1920, spd = {slow: .6, normal: 1, fast: 1.7}[wm.speed] || 1, sd = wmSeed(`${seed}|${text}`), R = (i, j) => wmRand(sd, i, j);
  const mx = Math.min(W / 2, tw / 2 + 36), my = wm.size / 2 + 70, cx = v => Math.max(mx, Math.min(W - mx, v)), cy = v => Math.max(my, Math.min(H - my, v));
  let x = cx(W * wm.x / 100), y = cy(H * wm.y / 100), op = 1;
  const L = 4 / spd;
  if (wm.motion === "drift") {
    const k = Math.floor(t / L), P = n => n === 0 ? [x, y] : [mx + R(n, 0) * (W - 2 * mx), my + R(n, 1) * (H - 2 * my)], a = P(k), b = P(k + 1), u = (t - k * L) / L;
    x = a[0] + (b[0] - a[0]) * u; y = a[1] + (b[1] - a[1]) * u;
  } else if (wm.motion === "bounce") {
    const ang = 0.45 + R(0, 2) * 0.65 + Math.floor(R(0, 3) * 4) * Math.PI / 2, v = 240 * spd, tri = (u, len) => { const m = ((u % (2 * len)) + 2 * len) % (2 * len); return m > len ? 2 * len - m : m; };
    x = mx + tri(x - mx + v * Math.cos(ang) * t, W - 2 * mx); y = my + tri(y - my + v * Math.sin(ang) * t, H - 2 * my);
  } else if (wm.motion === "corners") {
    const spots = [[mx, my], [W - mx, my], [mx, H - my], [W - mx, H - my]];
    let k = spots.reduce((bi, s, i) => (s[0] - x) ** 2 + (s[1] - y) ** 2 < (spots[bi][0] - x) ** 2 + (spots[bi][1] - y) ** 2 ? i : bi, 0);
    const n = Math.floor(t / L); for (let i = 1; i <= n; i++) k = [0, 1, 2, 3].filter(q => q !== k)[Math.floor(R(i, 4) * 3)];
    [x, y] = spots[k]; const ph = t - n * L; op = Math.min(1, ph / .25, (L - ph) / .25);
  }
  if (wm.show === "every") { const ph = t % wm.every; op *= ph < wm.on ? Math.min(1, ph / .25, (wm.on - ph) / .25) : 0; }
  return {x, y, op: Math.max(0, op)};
}
// the captions and heading, drawn over the clip's picture as the clip will have them
// the Studio's own text layers, each drawn like a heading at its moment
function stuTexts(c, D, t) {
  const box = $("#stutx"); if (!box) return;
  const want = (D.texts || []).map((x, i) => i + "|" + JSON.stringify(x)).join("~");
  if (box.dataset.k !== want) {
    box.dataset.k = want;
    box.innerHTML = (D.texts || []).map((x, i) => x.wm
      ? `<div class="stu-tx wm" data-i="${i}" style="font-family:'pcf ${esc(x.wm.font)}',sans-serif;font-size:${tplPx(x.wm.size * (S.tpl?.em?.[x.wm.font] || .72))};color:#${x.wm.color}">${esc(x.text)}</div>`
      : `<div class="tp9-hook stu-hk stu-tx" data-i="${i}" style="${stuHookCss(x, (x.y ?? 50) * 19.2)}left:${x.x ?? 50}%;">${(x.upper ? x.text.toUpperCase() : x.text).split(/\s+/).map(w => `<i>${esc(w)}</i>`).join(" ")}</div>`).join("");
    const ow = $("#stuov")?.clientWidth || 0; box.querySelectorAll(".stu-tx:not(.wm)").forEach(el => stuFitLines(el, ow));
  }
  const k1080 = ($("#stuov")?.clientWidth || 1080) / 1080;
  box.querySelectorAll(".stu-tx.wm").forEach(el => {        // the watermark: moving as the clip has it
    const i = +el.dataset.i, x = D.texts[i]; if (!x) return;
    const th = t - x.at; if (th < 0 || th > x.dur || S.stu.wmDrag === i) { if (S.stu.wmDrag !== i) el.style.opacity = 0; return; }
    const q = wmAt(x.wm, x.text, "tx" + i, th, el.offsetWidth / k1080);
    el.style.left = (q.x / 10.8).toFixed(2) + "%"; el.style.top = (q.y / 19.2).toFixed(2) + "%"; el.style.opacity = ((x.wm.opacity ?? 45) / 100 * q.op).toFixed(3);
  });
  box.querySelectorAll(".stu-tx:not(.wm)").forEach(el => {
    const x = D.texts[+el.dataset.i]; if (!x) return;
    const th = t - x.at, hh = {...x, out: x.out && x.out !== "none" ? x.out : "fade", after: Math.max(0.3, x.dur - (HK_SPEED[x.speed] || .25) - 0.1)};
    if (th < 0 || th > x.dur) { el.style.opacity = 0; return; }
    const ws = el.querySelectorAll("i"), r = hookAt(hh, th, x.dur + 0.01, ws.length || 4);
    el.style.transform = `translate(-50%,-50%) translateY(${(r.dy / 10.8).toFixed(2)}cqw) scale(${r.s.toFixed(3)})`;
    el.style.opacity = r.op.toFixed(3); el.style.setProperty("--hkb", r.box ?? 1);
    ws.forEach((w, k) => { w.style.opacity = r.words == null ? "" : Math.max(0, Math.min(1, r.words - k)).toFixed(2); });
  });
}
// a heading-like line's look as CSS: its font, size, colours, box and edge (as the clip draws it)
function stuHookCss(h, y) {
  const hf = h.font || "Poppins ExtraBold";
  return `top:${(y / 19.2).toFixed(2)}%;font-family:'pcf ${esc(hf)}',sans-serif;font-size:${tplPx((h.size || 96) * (S.tpl?.hk?.[hf] || 1) * (S.tpl?.em?.[hf] || .57))};color:#${h.color || "0E1014"};`
    + (h.bg === false ? "--hkbg:none;" : `--hkbg:#${h.bgc || "FFFFFF"};`)
    + ((h.outline ?? (h.bg === false ? 6 : 0)) ? `-webkit-text-stroke:${tplPx((h.outline ?? 6) * 2)} #000;paint-order:stroke fill;` : "-webkit-text-stroke:0;")
    + hookPlace(h);
}
function stuOverlay(c, D, tOut, t) {          // tOut: the finished clip's clock (text layers); t: the video's (captions, heading)
  const ov = $("#stuov"); if (!ov || !D.words) return;
  const layerY = (S.stu.lay?.cap_places || []).find(([start, end]) => t >= start && t < end)?.[2];
  const lk = stuLookD(c); if (!lk) return;
  stuTexts(c, D, tOut);
  const cap = lk.cap || {}, capEl = $("#stucap"), L = S.stu.lay || {};
  // captions: the group being said, its word being said lit
  if (capEl) {
    const gs = cap.show === false ? [] : stuGroups(D.words, Math.max(1, Math.min(cap.per || 3, 5)));
    const gEnd = i => Math.min(gs[i].e + 0.25, gs[i + 1] ? gs[i + 1].s : 1e9);              // (on screen until then, as in the clip)
    const gi = gs.findIndex((g, i) => t >= g.s && t < gEnd(i));
    const key = gi + "|" + (gi >= 0 ? gs[gi].ws.map(w => w.w).join(" ") : "") + "|" + (lk.template || "") + JSON.stringify(cap) + "|" + (cap.x ?? 50) + "|" + (cap.y == null ? layerY ?? "" : "");
    if (capEl.dataset.k !== key) {
      capEl.dataset.k = key;
      if (gi < 0) capEl.innerHTML = "";
      else {
        const em = (cap.size || 120) * (S.tpl?.em?.[cap.font] || .72);
        capEl.style.cssText = `left:${cap.x ?? 50}%;top:${((cap.y != null ? cap.y * 19.2 : layerY ?? L.cap_y ?? 1380) / 19.2).toFixed(2)}%;font-family:'pcf ${esc(cap.font || "Poppins ExtraBold")}',sans-serif;font-size:${tplPx(em)};-webkit-text-stroke:${tplPx((cap.outline || 0) * 2)} #000;${cap.shadow ? `text-shadow:${tplPx(5)} ${tplPx(5)} 0 rgba(0,0,0,.45);` : ""}`;
        // each word as the clip has it: its last comma or full stop dropped, a space and room for both outlines after it
        const word = w => { const x = w.w.replace(/[.,;:]+$/, ""); return esc(cap.upper ? x.toUpperCase() : x); };
        const gapEm = ((2 * (cap.outline || 0) + 6) + (cap.anim === "box" ? (cap.size || 120) * 0.2 : 0)) / em;
        const inner = gs[gi].ws.map((w, i, a) => `<span data-i="${i}"${i < a.length - 1 ? ` style="margin-right:${gapEm.toFixed(3)}em"` : ""}>${word(w)}</span>`).join(" ");
        capEl.innerHTML = cap.bg ? `<span class="cbg" style="background:#${cap.bgc};padding:${tplPx(em * .16)} ${tplPx(em * .3)};border-radius:${tplPx(em * .24)}">${inner}</span>` : inner;
        const room = ov.clientWidth * 960 / 1080;            // the clip's widest line: a longer one is drawn smaller
        if (room && capEl.scrollWidth > room) capEl.style.fontSize = (parseFloat(getComputedStyle(capEl).fontSize) * room / capEl.scrollWidth).toFixed(2) + "px";
        const k1080 = ov.clientWidth / 1080;        // how far each word pops: long words grow less (as in the clip)
        capEl.querySelectorAll("[data-i]").forEach(sp => { const wd = sp.offsetWidth / Math.max(0.01, k1080), pop = cap.pop || 112;
          sp.dataset.p = (pop > 100 ? Math.max(104, Math.min(pop, 100 + 2200 / Math.max(wd, 1))) : 100) / 100; sp.dataset.m = sp.style.marginRight; });
      }
    }
    if (gi >= 0) gs[gi].ws.forEach((w, i, ws) => {
      const sp = capEl.querySelector(`[data-i="${i}"]`); if (!sp) return;
      const a = Math.max(gs[gi].s, w.s), b = i + 1 < ws.length ? ws[i + 1].s : gEnd(gi);    // being said: until the next word starts
      const now = t >= a && t < b, said = t >= b, key = i === ws.length - 1 && ws.length > 2 && cap.key && cap.key !== cap.color;
      let col = key ? cap.key : cap.color, sc = 1, bg = "";
      const p = +sp.dataset.p || 1.12;
      if (cap.anim === "pop" && now) { col = cap.hi; const u = t - a; sc = u < .09 ? .94 + (p - .94) * u / .09 : u < .2 ? p - .05 * (u - .09) / .11 : p - .05; }
      else if (cap.anim === "pop" && said) { const u = t - b; sc = (p - .05) + (1 - (p - .05)) * Math.min(1, u / .09); }
      if (cap.anim === "fill" && (now || said)) col = cap.hi;
      if (cap.anim === "box" && now) bg = `background:#${cap.hi};`;
      sp.style.cssText = `color:#${col};display:inline-block;transform:scale(${sc.toFixed(3)});${sp.dataset.m ? `margin-right:${sp.dataset.m};` : ""}${bg}${cap.anim === "box" ? `padding:0 ${tplPx(18)};border-radius:${tplPx(16)};` : ""}`;
    });
  }
  // the heading: its text, from when it starts, with its style's animation
  const hk = $("#stuhk"), h = lk.hook || {};
  if (hk) {
    const text = String(D.hook || "").trim(), k = text + "|" + JSON.stringify(h) + (L.hook_y || 0) + "|" + (h.x ?? 50);
    if (hk.dataset.k !== k) {
      hk.dataset.k = k;
      if (!text || h.show === false) hk.innerHTML = "";
      else {
        const y = h.y != null ? h.y * 19.2 : L.hook_y || 300, st = stuHookCss(h, y) + `left:${h.x ?? 50}%;`;
        hk.innerHTML = `<div class="tp9-hook stu-hk" style="${st}">${(h.upper ? text.toUpperCase() : text).split(/\s+/).map(x => `<i>${esc(x)}</i>`).join(" ")}</div>`;
        stuFitLines(hk.firstElementChild, ov.clientWidth);
      }
    }
    const el = hk.firstElementChild;
    if (el) {
      const th = t - (D.hook_at || 0), hh = {...h, after: D.hook_after ?? h.after};
      if (th < 0) el.style.opacity = 0;
      else {
        const ws = el.querySelectorAll("i"), r = hookAt(hh, th, 1e4, ws.length || 4);
        el.style.transform = `translate(-50%,-50%) translateY(${(r.dy / 10.8).toFixed(2)}cqw) scale(${r.s.toFixed(3)})`;
        el.style.opacity = r.op.toFixed(3); el.style.setProperty("--hkb", r.box ?? 1);
        ws.forEach((x, i) => { x.style.opacity = r.words == null ? "" : Math.max(0, Math.min(1, r.words - i)).toFixed(2); });
      }
    }
  }
}
// the preview is as wide as a vertical clip at its height: the panels either side take the rest
const stuFit = () => { const b = $("#stu .stu-body"), st = $("#stustage"); if (!b || !st) return;
  const w = Math.round(Math.max(220, (st.clientHeight - 24) * 9 / 16) + 24); if (b._vw !== w) { b._vw = w; b.style.setProperty("--vw", w + "px"); } };
addEventListener("resize", () => S.view === "studio" && stuFit());
function stuWire() {
  const v = $("#stuv"), [, c] = stuCur(); if (!v || !c) return;
  v.onclick = () => { if (Date.now() - (S.stu.dragAt || 0) < 250) return; stuPlay(); };
  S.stu.playing = false; $("#stupp").innerHTML = ic("play");
  cancelAnimationFrame(stuRaf);
  (function loop() {
    stuRaf = requestAnimationFrame(loop);
    const a = $("#stua"), D = S.stu.d, M = D?.music; if (!D) return;
    const m = stuMap(c), T = stuSpan(c, m), rg = D.range || [0, m.total], now = performance.now(), dt = Math.min(0.1, (now - (S.stu.wall || now)) / 1000);
    S.stu.wall = now;
    let t = stuNow(), seg = stuSegAt(m, t); const prev = t;
    if (S.stu.playing) {                   // the clock moves on: with the video while it plays, on its own over a gap
      if (seg && !seg.gap && !v.paused && !v.seeking && v.readyState >= 2) {
        const tv = seg.o + (v.currentTime - seg.a) / seg.k;
        t = tv >= t - 0.05 && tv <= seg.o + seg.len + 0.1 ? Math.max(t, tv) : t + dt;
      } else t += dt;
      if (t >= rg[1]) { t = rg[1]; S.stu.t = t; stuPlay(false); }
      S.stu.t = t; seg = stuSegAt(m, t);
    }
    const x = seg && !seg.gap ? seg.a + (t - seg.o) * seg.k : null;      // the video's moment under the playhead (none: a gap)
    v.style.visibility = x == null ? "hidden" : "";
    if (x == null) { if (!v.paused) v.pause(); }
    else if (S.stu.playing) {
      if (!v.seeking && Math.abs(v.currentTime - x) > 0.3) v.currentTime = x;
      if (Math.abs(v.playbackRate - seg.k) > 0.01) v.playbackRate = seg.k;
      if (v.paused) v.play().catch(() => {});
    } else { if (!v.paused) v.pause(); if (!v.seeking && Math.abs(v.currentTime - x) > 0.03) v.currentTime = x; }
    const h = $("#stuhead"); if (h) h.style.setProperty("--x", (t / T).toFixed(5));
    const ln = $("#stulanes");
    if (ln && S.stu.playing && (S.stu.zoom || 1) > 1 && h) {         // zoomed in and playing: the timeline keeps the playhead in view
      const hx = h.offsetLeft - ln.scrollLeft; if (hx > ln.clientWidth - 60 || hx < 90) { ln.scrollLeft = h.offsetLeft - 120; S.stu.scroll = ln.scrollLeft; }
    }
    const tc = $("#stutc"); if (tc) tc.textContent = stuTc(t);
    const tl = $("#stulen"); if (tl) tl.textContent = stuTc(rg[1] - rg[0]);
    // the effects, as the clip will have them (on the finished clip's clock)
    let z = 1, sx = 0, sy = 0, fl = 0;
    for (const e of D.effects) {
      if (stuSpd(e)) continue;
      const a0 = e.at, b0 = e.at + e.dur;
      if (e.kind === "zoom") z += (e.amt ?? 20) / 100 * Math.min(1, Math.max(0, (t - a0) / 0.12)) * Math.min(1, Math.max(0, (b0 - t) / 0.18));
      if (e.kind === "shake" && t >= a0 && t <= b0) { z += 0.07; sx += Math.sin(t * 71) * 22; sy += Math.cos(t * 53) * 22; }
      if (e.kind === "flash" && t >= a0) fl += 0.55 * Math.max(0, 1 - (t - a0) / 0.28);
    }
    const fr = $("#stuframe"), inn = $("#stuin"), w = fr?.offsetWidth || 1, F = stuLayOk(c) ? D.frame || {s: 1, x: 0, y: 0} : {s: 1, x: 0, y: 0};
    if (inn) {                        // the effects' zoom and shake on all of it; the frame (bigger or smaller, moved) on the picture alone
      const fs = F.s || 1, h0 = fr.offsetHeight || 1;
      inn.style.transform = `translate(${(sx / 1080 * w).toFixed(1)}px,${(sy / 1080 * w).toFixed(1)}px) scale(${z.toFixed(3)})`;
      inn.style.filter = stuLookCss(D.look) || "none";
      v.style.transform = `translate(${((F.x || 0) * w).toFixed(1)}px,${((F.y || 0) * h0).toFixed(1)}px) scale(${fs.toFixed(3)})`;
      fr.style.background = "#" + (F.bg || "000000");
    }
    stuOverlay(c, D, t, t); stuImgs(D, t);
    const cl = $("#stucapl");
    if (cl && D.words) {
      const xp = t, gs = stuGroups(D.words, Math.max(1, Math.min((D.capst || stuLook(c)?.cap)?.per || 3, 5))), gi = gs.findIndex((g, i) => xp >= g.s - 0.05 && xp < (gs[i + 1]?.s ?? g.e + 0.6));
      if (cl.dataset.on !== String(gi)) {
        cl.dataset.on = gi; cl.querySelectorAll(".stu-crow").forEach(r => r.classList.toggle("on", +r.dataset.ci === gi));
        const row = cl.querySelector(`[data-ci="${gi}"]`); if (row && S.stu.playing && !cl.querySelector(":focus")) row.scrollIntoView({block: "nearest"});
      }
    }
    stuSelBox(c, D);
    const f = $("#stuflash"); if (f) f.style.opacity = Math.min(1, fl).toFixed(3);
    // the sound effects the playhead just passed
    if (S.stu.playing && !S.stu.jump && t > prev) for (const s of D.sounds) if (s.at > prev && s.at <= t) {
      const it = stuSnd(s.id); if (!it) continue;
      const au = (STU_SND[s.id] ||= new Audio(it.url)).cloneNode(); au.volume = Math.min(1, s.vol / 100); au.play().catch(() => {});
    }
    v.volume = Math.min(1, (D.own ?? 100) / 100);
    if (a && M && a.duration) {            // the music, from the finished clip's start
      if (S.stu.playing) {
        const want = (M.at + t) % a.duration; if (S.stu.jump || Math.abs(a.currentTime - want) > 0.3) a.currentTime = want;
        let g = M.vol / 100; if (M.fade_in && t < M.fade_in) g *= t / M.fade_in; const fo = Math.min(M.fade_out, rg[1] / 2); if (fo && t > rg[1] - fo) g *= Math.max(0, (rg[1] - t) / fo);
        a.volume = Math.max(0, Math.min(1, g)); if (a.paused) a.play().catch(() => {});
      } else if (!a.paused) a.pause();
    }
    S.stu.jump = false;
  })();
}
// the timeline's zoom: its slider, Ctrl + scroll (around the pointer); a plain scroll moves along it
const STU_ZMAX = 40;                     // zoomed all the way in: 3 seconds of the two minutes
const stuZv = z => (Math.log(z) / Math.log(STU_ZMAX)).toFixed(3);      // the slider's place for a zoom
let stuZt;
function stuZoom(z, anchorX, fromSlider) {
  const ln = $("#stulanes"), lw = ln?.querySelector(".stu-lw"); if (!ln || !lw) return;
  const nz = Math.max(1, Math.min(STU_ZMAX, z)); if (Math.abs(nz - (S.stu.zoom || 1)) < 0.001) return;
  const [, c] = stuCur(), L = c && S.stu.d ? stuSpan(c, stuMap(c)) : 1, ruler = lw.querySelector(".stu-ruler"); if (!ruler) return;
  const r = ln.getBoundingClientRect(), rr = ruler.getBoundingClientRect();                    // the ruler is the time axis, on screen
  let t;                                                                                       // the moment that stays put
  if (anchorX != null) t = Math.max(0, Math.min(L, (anchorX - rr.left) / Math.max(1, rr.width) * L));
  else t = Math.min(L, stuNow());
  let sx = rr.left + t / L * rr.width;                                                         // where it is on the screen now
  const lo = r.left + (parseFloat(getComputedStyle(ln).getPropertyValue("--rl")) || 96) + 20, hi = r.right - 24;
  if (anchorX == null && (sx < lo || sx > hi)) sx = (lo + hi) / 2;                             // the playhead out of sight: brought to the middle
  S.stu.zoom = nz; lw.style.setProperty("--z", nz);                      // at once: just the width
  const r2 = ruler.getBoundingClientRect();
  ln.scrollLeft += r2.left + t / L * r2.width - sx; S.stu.scroll = ln.scrollLeft;
  if (!fromSlider) { const zi = $("[data-stuzoom]"); if (zi) zi.value = stuZv(nz); }
  clearTimeout(stuZt); stuZt = setTimeout(() => {                         // a moment later: the marks and captions for this zoom
    const sl = S.stu.scroll, ruler = $("#stutime .stu-ruler"), [, c] = stuCur(); if (!ruler || !c) return;
    const T = stuSpan(c, stuMap(c)), band = ruler.querySelector(".stu-band")?.outerHTML || "";
    ruler.innerHTML = stuTicks(T) + band;
    $("#stulanes").scrollLeft = sl;
  }, 90);
}
// two fingers on the timeline: it zooms around the middle of them (the page itself doesn't zoom there)
const stuTouch = new Map();
document.addEventListener("pointerdown", e => { if (e.pointerType !== "touch" || !e.target.closest?.("#stulanes")) return; stuTouch.set(e.pointerId, e.clientX);
  if (stuTouch.size === 2) { const [a, b] = [...stuTouch.values()]; S.stu.pinch0 = {d: Math.max(20, Math.abs(a - b)), z: S.stu.zoom || 1}; } }, true);
document.addEventListener("pointermove", e => {
  if (!stuTouch.has(e.pointerId)) return; stuTouch.set(e.pointerId, e.clientX);
  if (stuTouch.size !== 2 || !S.stu.pinch0) return;
  const [a, b] = [...stuTouch.values()]; stuZoom(S.stu.pinch0.z * Math.max(20, Math.abs(a - b)) / S.stu.pinch0.d, (a + b) / 2);
}, true);
const stuTouchEnd = e => { stuTouch.delete(e.pointerId); if (stuTouch.size < 2) S.stu.pinch0 = null; };
document.addEventListener("pointerup", stuTouchEnd, true); document.addEventListener("pointercancel", stuTouchEnd, true);
let stuPinch = null;                                                       // pinch steps gathered and drawn once a frame
stuWheel(e => {
  const ln = e.target.closest?.("#stulanes");
  if (!ln) {                                                               // elsewhere in the Studio: a sideways swipe never goes back a page
    if (e.target.closest?.(".app.studio") && Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
      for (let n = e.target; n && n !== document.body; n = n.parentElement)
        if (n.scrollWidth > n.clientWidth + 1 && /auto|scroll/.test(getComputedStyle(n).overflowX)) { e.preventDefault(); n.scrollLeft += e.deltaX; return; }
      e.preventDefault();
    }
    return;
  }
  const px = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? 400 : 1;
  if (e.ctrlKey || e.metaKey) {                                            // pinch, or Ctrl + wheel: around the mouse
    e.preventDefault();
    const d = Math.max(-80, Math.min(80, e.deltaY * px));
    if (!stuPinch) { stuPinch = {k: 1, x: e.clientX}; requestAnimationFrame(() => { const p = stuPinch; stuPinch = null; stuZoom((S.stu.zoom || 1) * p.k, p.x); }); }
    stuPinch.k *= Math.exp(-d * 0.012); stuPinch.x = e.clientX; return;
  }
  const dx = e.deltaX * px, dy = e.deltaY * px;
  if (e.shiftKey && Math.abs(dy) > Math.abs(dx)) { e.preventDefault(); ln.scrollLeft += dy; S.stu.scroll = ln.scrollLeft; return; }   // Shift + wheel: along
  if (Math.abs(dx) > Math.abs(dy)) { e.preventDefault(); ln.scrollLeft += dx; S.stu.scroll = ln.scrollLeft; }   // a sideways swipe: along, never back a page
  // up and down: the rows scroll as normal
});
document.addEventListener("scroll", e => { if (e.target?.id === "stulanes") S.stu.scroll = e.target.scrollLeft; }, true);
document.addEventListener("input", e => { if (e.target.matches?.("[data-stuzoom]")) stuZoom(Math.pow(STU_ZMAX, Number(e.target.value)), null, true); });
// the timeline: a press on the ruler (or an empty part of a row) moves the playhead; a block dragged moves it, its
// ends pulled trim it; the export band's ends set the part exported. Everything snaps to the playhead, the band,
// and the other blocks' edges.
document.addEventListener("pointerdown", e => {
  const ruler = $("#stutime .stu-ruler"); if (!ruler || !e.target.closest("#stutime") || e.button) return;
  const [, c] = stuCur(); if (!c || !S.stu.d) return;
  const r = ruler.getBoundingClientRect(), m0 = stuMap(c), T = stuSpan(c, m0), D = S.stu.d, L = stuLen(c), pps = r.width / T;
  const at = ev => Math.max(0, Math.min(1, (ev.clientX - r.left) / r.width)) * T;
  const band = e.target.closest("[data-band]"), grip = e.target.closest("[data-grip]"), drag = e.target.closest("[data-drag]");
  const pts = skip => {                     // where things snap to (leaving out the one being moved)
    const P = [0, stuNow(), m0.total, ...(D.range || [])];
    m0.pieces.forEach((p, i) => skip !== "pc:" + i && P.push(p.o, p.o + p.len));
    (D.texts || []).forEach((x, i) => skip !== "tx:" + i && P.push(x.at, x.at + x.dur));
    D.effects.forEach((x, i) => skip !== "fx:" + i && !stuSpd(x) && P.push(x.at, x.at + x.dur));
    D.sounds.forEach((x, i) => skip !== "snd:" + i && P.push(x.at));
    (D.images || []).forEach((x, i) => skip !== "im:" + i && P.push(x.at, x.at + x.dur));
    if (skip !== "caps" && D.words?.length) P.push(D.words[0].s, D.words[D.words.length - 1].e);
    if (skip !== "hook" && D.words) P.push(D.hook_at || 0);
    return P;
  };
  const line = x => { const s = $("#stusnap"); if (!s) return; s.hidden = x == null; if (x != null) s.style.setProperty("--x", (x / T).toFixed(5)); };
  let shown = null;
  const snap = (x, P, ...offs) => {         // x moved so that x + one of offs lands on a point, when it's near one
    let best = null;
    for (const o of offs.length ? offs : [0]) for (const q of P) { const d = q - (x + o); if (Math.abs(d) * pps < 8 && (!best || Math.abs(d) < Math.abs(best[0]))) best = [d, q]; }
    shown = best ? best[1] : null; return best ? x + best[0] : x;
  };
  const hold = (mv, key) => {               // a drag: moves followed on the whole page (the timeline is drawn again as it goes)
    let moved = false; e.preventDefault();
    const m = ev => { if (stuTouch.size > 1) return; if (!moved && Math.abs(ev.clientX - e.clientX) < 3) return; moved = true; shown = null; mv(ev); line(shown); };
    const up = () => { removeEventListener("pointermove", m); removeEventListener("pointerup", up); line(null);
      if (moved) { S.stu.moved = Date.now(); if (key) S.stu.sel = key; const pr = $("#stuprops"); if (pr) pr.dataset.k = ""; stuProps(); stuChanged(); } };
    addEventListener("pointermove", m); addEventListener("pointerup", up);
  };
  if (band) {                               // the part exported: its start or its end
    const side = band.dataset.band, r0 = D.range ? [...D.range] : [0, +m0.total.toFixed(2)];
    hold(ev => {
      const x = Math.round(snap(at(ev), pts()) * 100) / 100;
      D.range = side === "l" ? [Math.max(0, Math.min(x, r0[1] - 1)), r0[1]] : [r0[0], Math.max(x, r0[0] + 1)];
      if (D.range[0] < 0.01 && Math.abs(D.range[1] - m0.total) < 0.03) D.range = null;
      stuTl(); stuSeek(side === "l" ? (D.range || [0])[0] : (D.range || [0, m0.total])[1] - 0.05);
    });
    return;
  }
  if (grip || drag) {
    const key = grip ? grip.dataset.grip : drag.dataset.drag, [kind, idx, sd] = key.split(":"), side = grip ? sd || "r" : "";
    const sel = kind === "caps" ? "caps" : kind === "hook" ? "hook" : kind + ":" + idx, t0 = at(e);
    if (kind === "pc") {                    // a piece of the video: moved along, or trimmed; the other pieces stay put
      const P0 = m0.pieces.map(x => ({...x})), i = +idx, p = P0[i]; if (!p) return;
      const prevEnd = i ? P0[i - 1].o + P0[i - 1].len : 0, next = P0[i + 1], lo = i ? P0[i - 1].b : 0, hi = next ? next.a : L;
      hold(ev => {
        const dt = at(ev) - t0, P = P0.map(x => ({...x}));
        if (!side) P[i].o = Math.max(prevEnd, Math.min(next ? next.o - p.len : T - p.len, snap(p.o + dt, pts(sel), 0, p.len)));
        else if (side === "l") {            // its start: the video under it comes or goes, the rest of it stays where it is
          const o = Math.max(prevEnd, Math.min(p.o + p.len - 0.3, snap(p.o + dt, pts(sel))));
          const a = Math.max(lo, Math.min(p.b - 0.3, p.a + (o - p.o))); P[i].a = a; P[i].o = Math.max(prevEnd, p.o + (a - p.a));
        } else {
          const end = Math.min(next ? next.o : T, snap(p.o + p.len + dt, pts(sel)));
          P[i].b = Math.max(p.a + 0.3, Math.min(hi, p.b + (end - p.o - p.len)));
        }
        if (P.reduce((n, x) => n + x.b - x.a, 0) < 1) return;
        stuLayout(c, P); stuTl();
        const m = stuMap(c), q = m.pieces[i]; if (side && q) stuSeek(side === "l" ? q.o : q.o + q.len - 0.04);
      }, sel);
      return;
    }
    if (kind === "caps") {                  // the captions: moved with their words; their ends pulled in: the words outside go
      if (!D.words?.length) return;
      const W0 = D.words.map(w => ({...w})), a0 = W0[0].s, b0 = W0[W0.length - 1].e;
      hold(ev => {
        if (!side) { const k = snap(a0 + Math.max(-a0, Math.min(T - b0, at(ev) - t0)), pts("caps"), 0, b0 - a0) - a0; D.words = W0.map(w => ({...w, s: +(w.s + k).toFixed(3), e: +(w.e + k).toFixed(3)})); }
        else {
          const x = snap(at(ev), pts("caps"));
          const keep = W0.filter(w => side === "l" ? w.s >= x - 0.02 : w.e <= x + 0.02); if (keep.length) D.words = keep;
        }
        stuTl();
      }, "caps");
      return;
    }
    if (kind === "hook") {                  // the heading: moved; its start or (when it goes out) its end pulled
      const h0 = D.hook_at || 0, f0 = D.hook_after || 4;
      hold(ev => {
        const dt = at(ev) - t0;
        if (!side) D.hook_at = Math.round(Math.max(0, Math.min(T - 0.5, snap(h0 + dt, pts("hook")))) * 20) / 20;
        else if (side === "l") { D.hook_at = Math.round(Math.max(0, Math.min(h0 + f0 - 0.5, h0 + dt)) * 20) / 20; D.hook_after = Math.round((h0 + f0 - D.hook_at) * 10) / 10; }
        else D.hook_after = Math.round(Math.max(1, Math.min(30, f0 + dt)) * 10) / 10;
        stuTl();
      }, "hook");
      return;
    }
    const list = kind === "fx" ? D.effects : kind === "tx" ? D.texts : kind === "snd" ? D.sounds : kind === "im" ? D.images : null, it = list?.[+idx]; if (!it) return;
    const a0 = it.at, d0 = it.dur || 0, sp = kind === "fx" && stuSpd(it), lim = sp ? L : T, sn = (x, ...o) => sp ? x : snap(x, pts(sel), ...o);
    hold(ev => {
      const dt = at(ev) - t0;
      if (!side) it.at = Math.round(Math.max(0, Math.min(lim - (d0 || 0.1), sn(a0 + dt, 0, d0))) * 20) / 20;
      else if (side === "l") { it.at = Math.round(Math.max(0, Math.min(a0 + d0 - 0.2, sn(a0 + dt))) * 20) / 20; it.dur = Math.round((a0 + d0 - it.at) * 20) / 20; }
      else it.dur = Math.round(Math.max(0.2, Math.min(lim - it.at, sn(a0 + d0 + dt) - it.at)) * 20) / 20;
      stuTl();
    }, sel);
    return;
  }
  const tr = e.target.closest("#stutime [data-seek]"); if (!tr || e.target.closest("button")) return;
  if (e.pointerType === "touch" && !e.target.closest(".stu-ruler")) {   // a finger on a row: it scrolls; a tap moves the playhead
    const x0 = e.clientX, y0 = e.clientY;
    const up = ev => { removeEventListener("pointerup", up); if (Math.hypot(ev.clientX - x0, ev.clientY - y0) < 8) stuSeek(at(ev)); };
    addEventListener("pointerup", up); return;
  }
  const to = ev => stuSeek(at(ev));
  to(e); tr.setPointerCapture(e.pointerId);
  const up = () => { tr.removeEventListener("pointermove", to); tr.removeEventListener("pointerup", up); };
  tr.addEventListener("pointermove", to); tr.addEventListener("pointerup", up);
});
document.addEventListener("keydown", e => {
  if (S.view !== "studio" || e.target.closest?.("input,textarea,select,[contenteditable]")) return;
  const v = $("#stuv"); if (!v) return;
  if (e.code === "Space" && !e.target.closest?.("button")) { e.preventDefault(); stuPlay(); }
  if ((e.key === "Delete" || e.key === "Backspace") && S.stu.sel === "hook" && S.stu.d.words) { e.preventDefault(); S.stu.d.hook = ""; S.stu.sel = "video"; stuProps(); stuChanged(); }
  if ((e.key === "Delete" || e.key === "Backspace") && S.stu.sel === "caps" && S.stu.d.capst) { e.preventDefault(); S.stu.d.capst = {...S.stu.d.capst, show: false}; S.stu.sel = "video"; stuProps(); stuChanged(); toast("Captions are off. Undo, or turn them on in Captions, Look.", "ok"); }
  if ((e.key === "Delete" || e.key === "Backspace") && S.stu.sel === "own") { e.preventDefault(); S.stu.d.own = 0; stuProps(); stuChanged(); }
  if ((e.key === "Delete" || e.key === "Backspace") && /^(fx|snd|tx|im):/.test(S.stu.sel)) { e.preventDefault(); stuAct("studel", {k: S.stu.sel}); }
  if ((e.key === "Delete" || e.key === "Backspace") && /^cap:/.test(S.stu.sel)) { e.preventDefault(); stuAct("stucapdel", {k: S.stu.sel}); }
  if ((e.key === "Delete" || e.key === "Backspace") && /^pc:/.test(S.stu.sel)) { e.preventDefault(); stuAct("stucutpc", {k: S.stu.sel}); }
  if (e.key.toLowerCase() === "s" && !e.ctrlKey && !e.metaKey) { e.preventDefault(); stuAct("stusplit", {}); }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); stuStep(!e.shiftKey); }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") { e.preventDefault(); stuStep(false); }
});
document.addEventListener("input", e => {
  if (e.target.matches?.("[data-stuq]")) { S.stu.q = e.target.value; return stuListPaint(stuClips()); }
  if (e.target.matches?.("[data-stugq]")) { S.stu.q = e.target.value; return stuGalPaint(); }
  const ds = e.target.dataset || {}, lab = e.target.closest(".stu-f")?.querySelector("b"), val = Number(e.target.value);
  if (ds.stum && S.stu.d?.music) {
    const k = ds.stum; S.stu.d.music[k] = val;
    if (lab) lab.textContent = k === "at" ? mmss(val) : k.startsWith("fade") ? val.toFixed(1) + " s" : val + "%";
    if (k === "at") { const a = $("#stua"), v = $("#stuv"); if (a && v && a.duration) a.currentTime = (val + stuNow()) % a.duration; }
    return stuChanged();
  }
  const sel = S.stu.sel;
  if (ds.stusr) { stuStyleSet(ds.stusr, ds.k, val); if (lab) lab.textContent = ds.k === "y" ? val + "%" : ds.k === "outline" ? (val || "None") : val; return; }
  if (ds.stuscol) { stuStyleSet(ds.stuscol, ds.k, e.target.value.slice(1).toUpperCase()); return; }
  if (ds.stutx != null && "stutx" in ds) { const x = S.stu.d.texts[+ds.stutx]; if (x) { x.text = e.target.value.slice(0, 80); stuChanged(); } return; }
  if (ds.stuwmf) { const x = S.stu.d.texts?.[+ds.i]; if (!x?.wm) return; x.wm = {...x.wm, [ds.stuwmf]: val};
    if (lab) lab.textContent = ds.stuwmf === "opacity" ? val + "%" : ds.stuwmf === "on" ? val.toFixed(1) + " s" : ds.stuwmf === "every" ? val + " s" : val; const bx = $("#stutx"); if (bx) bx.dataset.k = ""; return stuChanged(); }
  if (ds.stui && sel.startsWith("im:")) { const x = S.stu.d.images[+sel.slice(3)]; if (!x) return; x[ds.stui] = val; if (lab) lab.textContent = ds.stui === "at" ? stuTc(val) : ds.stui === "w" ? Math.round(val) + "%" : val.toFixed(1) + " s"; return stuChanged(); }
  if (ds.stut && sel.startsWith("tx:")) { const x = S.stu.d.texts[+sel.slice(3)]; if (!x) return; x[ds.stut] = val; if (lab) lab.textContent = ds.stut === "at" ? stuTc(val) : val.toFixed(1) + " s"; return stuChanged(); }
  if (ds.stuo != null && "stuo" in ds) { S.stu.d.own = val; if (lab) lab.textContent = val + "%"; return stuChanged(); }
  if (e.target.matches("[data-stubg]")) { S.stu.d.frame = {...S.stu.d.frame, bg: e.target.value.slice(1).toUpperCase()}; return stuChanged(); }
  if (ds.stuf) { S.stu.d.frame = {...S.stu.d.frame, [ds.stuf]: val}; if (lab) lab.textContent = ds.stuf === "s" ? Math.round(val * 100) + "%" : val == 0 ? "Middle" : Math.round(val * 100); return stuChanged(); }
  if (ds.stuh) { S.stu.d[ds.stuh] = val; if (lab) lab.textContent = ds.stuh === "hook_at" ? stuTc(val) : val.toFixed(1) + " s"; return stuChanged(); }
  if (e.target.matches("[data-stuhook]")) { S.stu.d.hook = e.target.value.slice(0, 60); return stuChanged(); }
  if (ds.stucap) { stuCapText(+ds.stucap.slice(4), e.target.value); return stuChanged(); }
  if (ds.stus && sel.startsWith("snd:")) { const s = S.stu.d.sounds[+sel.slice(4)]; if (!s) return; s[ds.stus] = val; if (lab) lab.textContent = ds.stus === "at" ? stuTc(val) : val + "%"; return stuChanged(); }
  if (ds.stue && sel.startsWith("fx:")) { const x = S.stu.d.effects[+sel.slice(3)]; if (!x) return; x[ds.stue] = val; if (lab) lab.textContent = ds.stue === "at" ? stuTc(val) : ds.stue === "amt" ? val + "%" : val.toFixed(1) + " s"; return stuChanged(); }
});
document.addEventListener("change", async e => {          // a picture uploaded: on the clip at the playhead
  if (!e.target.matches?.("[data-stuimg]")) return;
  const f = e.target.files[0]; e.target.value = ""; if (!f) return;
  if (f.size > 15 * 1048576) return toast(`That picture is ${Math.round(f.size / 1048576)} MB. Pictures can be up to 15 MB.`, "warn");
  const [j, c] = stuCur(); if (!c || !S.stu.d) return;
  if ((S.stu.d.images || []).length >= 12) return toast("A clip can have up to 12 pictures.", "warn");
  const up = $("#stuside .stu-up"); if (up) up.outerHTML = `<div class="stu-up busy"><span class="tpv-spin"></span><b>Uploading…</b><span>${esc(f.name)}</span></div>`;
  const fd = new FormData(); fd.append("file", f);
  try {
    const r = await fetch(`/api/jobs/${encodeURIComponent(j.id)}/clips/${encodeURIComponent(c.id)}/studio/image`, {method: "POST", body: fd, credentials: "same-origin"});
    const out = await r.json().catch(() => ({}));
    if (!r.ok || !out.file) throw new Error(out.detail || "That picture couldn't be used. Try another one.");
    S.stu.d.images = [...(S.stu.d.images || []), {file: out.file, at: Math.round(stuNow() * 20) / 20, dur: 3, x: 50, y: 40, w: 40}];
    S.stu.sel = "im:" + (S.stu.d.images.length - 1); stuSide(); stuProps(); stuChanged();
    toast("Picture added. Drag it on the video to place it, pull its corner to size it.", "ok");
  } catch (er) { toast(er.message, "bad"); stuSide(); }
});
document.addEventListener("change", e => {
  if (!e.target.matches?.("[data-stumusic]")) return;
  const f = e.target.files[0]; e.target.value = ""; if (!f) return;
  if (f.size > 40 * 1024 * 1024) return toast(`That song is ${Math.round(f.size / 1048576)} MB. Songs can be up to 40 MB.`, "warn");
  const [j, c] = stuCur(); if (!c) return;
  const up = $("#stuside .stu-up"); if (up) up.outerHTML = `<div class="stu-up busy"><span class="tpv-spin"></span><b id="stupct">Uploading… 0%</b><span>${esc(f.name)}</span></div>`;
  const x = new XMLHttpRequest(), fd = new FormData(); fd.append("file", f);
  x.open("POST", `/api/jobs/${encodeURIComponent(j.id)}/clips/${encodeURIComponent(c.id)}/studio/music`);
  x.upload.onprogress = ev => { const t = $("#stupct"); if (t && ev.lengthComputable) t.textContent = ev.loaded < ev.total ? `Uploading… ${Math.round(ev.loaded / ev.total * 100)}%` : "Reading the song…"; };
  x.onload = () => { let r = {}; try { r = JSON.parse(x.responseText); } catch {}
    if (x.status >= 300) { toast(r.detail || "That song couldn't be used.", "bad"); return stuSide(); }
    stuGotSong(j, r); toast("Song added. Play the clip to hear it, then Export.", "ok"); };
  x.onerror = () => { toast("The upload stopped. Try again.", "bad"); stuSide(); };
  x.send(fd);
});
function stuGotSong(j, r) {               // a song is on the clip now (uploaded, or from the library): its settings open
  const i = S.jobs.findIndex(y => y.id === j.id); if (i >= 0) S.jobs[i] = r;
  S.stu.d.music = {...STU_M0, ...(S.stu.d.music || {}), at: 0}; S.stu.sel = "music";
  const keep = S.stu.d; drawStudio(true); S.stu.d = keep; stuSide(); stuProps(); stuChanged();
}
function stuStyleOk(c, tid) {
  const name = tplOf(tid)?.name || "that brand kit";
  return ask(`Make this clip again with ${name}?`, `Its captions, heading and layout are all replaced by ${name}'s, and the clip is drawn again.${stuHasWork(c) ? " Your saved music, sounds, effects and look go back on by themselves." : ""}${stuDirty(c) ? " Changes you haven't saved here are lost." : ""}`, "Replace the brand kit", true);
}
// leaving with changes that aren't on the clip: save them, drop them, or stay. True: go on
async function stuLeave() {
  const v = await new Promise(res => {
    const d = $("#formdlg");
    d.innerHTML = `<form method="dialog" class="dlg"><h2>Save your changes?</h2><p class="help">Your changes to this clip aren't on it yet. Saving puts them on the clip everywhere, also in posts waiting to go out.</p>
      <div class="dlg-foot"><button class="btn" value="stay">Keep editing</button><button class="btn danger" value="drop">Don't save</button><button class="btn primary" value="save" autofocus>${ic("check")}Save</button></div></form>`;
    d.onclose = () => res(d.returnValue); d.returnValue = "stay"; d.showModal();
  });
  if (v === "save") return !!await stuAct("stuexport", {sure: 1}, $("#stuexp"));
  return v === "drop";
}
const stuIsDirty = () => { if (S.view !== "studio") return false; const [, c] = stuCur(); return !!c && !!S.stu.d && stuDirty(c); };
// the Clip panel's style chip: the style picker, then a warning, then the clip made again
document.addEventListener("change", e => {
  const ds = e.target.dataset || {};
  if (ds.stust) stuStyleSet(ds.stust, ds.k, e.target.checked);
  if (ds.stusel) stuStyleSet(ds.stusel, ds.k, ds.k === "per" ? Number(e.target.value) : e.target.value);
});
document.addEventListener("change", e => { if (e.target.id !== "stu_tpl") return; const v = e.target.value; const [, c] = stuCur(); if (c && v && v !== c.template) stuAct("stustyle", {k: v}).then(() => stuProps()); });
addEventListener("beforeunload", e => { if (stuIsDirty()) { e.preventDefault(); e.returnValue = ""; } });
// what changed in the captions and heading since it was saved (only that is sent: an unchanged heading draws nothing)
function stuLayerChanges(c, D) {
  const B = stuSaved(c), out = {};                // (the words and heading go with the rest: the Studio draws them itself)
  if (JSON.stringify(D.capst) !== JSON.stringify(B.capst)) out.cap = D.capst;
  if (JSON.stringify(D.hookst) !== JSON.stringify(B.hookst)) out.hook_style = D.hookst;
  if (JSON.stringify(D.frame) !== JSON.stringify(B.frame)) out.frame = D.frame;
  if (JSON.stringify(D.game_src) !== JSON.stringify(B.game_src)) out.game_src = D.game_src;
  return Object.keys(out).length ? out : null;
}
// a caption's words changed: the new words share the moment the old ones were said over
function stuCapText(i, text) {
  const [, c] = stuCur(), D = S.stu.d; if (!D.words) return;
  const gs = stuGroups(D.words, Math.max(1, Math.min(stuLook(c)?.cap?.per || 3, 5))), g = gs[i]; if (!g) return;
  const words = String(text).split(/\s+/).filter(Boolean).slice(0, 12), n = words.length;
  const at = D.words.indexOf(g.ws[0]), span = Math.max(0.1, g.e - g.s);
  const fresh = words.map((w, k) => ({w, s: +(g.s + span * k / n).toFixed(3), e: +(g.s + span * (k + 1) / n - 0.02).toFixed(3)}));
  D.words.splice(at, g.ws.length, ...fresh);
}
async function stuAct(a, d, b) {
  if (a === "stulayerretry") {
    const [job, clip] = stuCur();
    if (job && clip) return stuLayers(job, clip, true);
    return;
  }
  const [j, c] = stuCur(), v = $("#stuv");
  if (a === "stugsel") { S.stu.gsel = [d.j, d.c]; return stuGalPaint(); }
  if (a === "stuopen") { const [jj, cc] = S.stu.gsel || []; if (jj) stuPick(jj, cc); return; }
  if (a === "stugal") { if (c && stuDirty(c) && !await stuLeave()) return;
    stuStop(); S.stu.gsel = S.stu.jid ? [S.stu.jid, S.stu.cid] : null; S.stu.jid = S.stu.cid = null; S.stu.d = null; remember("studio", "", "replace"); return drawStudio(true); }
  if (a === "stupick") { if (d.j === S.stu.jid && d.c === S.stu.cid) return; if (c && stuDirty(c) && !await stuLeave()) return; return stuPick(d.j, d.c); }
  if (a === "stuafter") { S.stu.join = !S.stu.join; return stuListPaint(stuClips()); }
  if (a === "stuafterdel" && c) { S.stu.d.after.splice(+d.i, 1); stuListPaint(stuClips()); return stuChanged(); }
  if (a === "stuafteradd" && c) {
    b.disabled = true;
    try { const x = await send(`/api/jobs/${encodeURIComponent(j.id)}/clips/${encodeURIComponent(c.id)}/studio/after`, {job: d.j, clip: d.c});
      if (stuCur()[1]?.id !== c.id) return;
      S.stu.d.after = [...(S.stu.d.after || []), x]; S.stu.join = false; stuListPaint(stuClips()); stuChanged(); toast("Added. Press Save to join them.", "ok"); }
    catch (er) { b.disabled = false; toast(er.message, "bad", er.report ?? !er.status); }
    return;
  }
  if (a === "stusheet") return stuSheet(null);
  if (a === "stutool") { const again = S.stu.tool === d.k && S.stu.sheet === "side"; S.stu.tool = d.k; $$(".stu-tool").forEach(x => x.classList.toggle("on", x.dataset.k === d.k)); stuSide(); return stuSheet(again ? null : "side"); }
  if (a === "stumtab") { S.stu.mtab = d.k; return stuSide(); }
  if (a === "stuundo") return stuStep(true);
  if (a === "stusplit" && c) {                  // the piece under the playhead split in two there
    const x = stuNowX(), m = stuMap(c), i = m.pieces.findIndex(q => x != null && x > q.a + 0.15 && x < q.b - 0.15);
    if (i < 0) return toast("Move the playhead onto the video to split it there.", "warn");
    S.stu.d.splits = [...(S.stu.d.splits || []), Math.round(x * 100) / 100].sort((p, q) => p - q);
    S.stu.sel = "pc:" + (i + 1); stuProps(); return stuChanged();
  }
  if (a === "stucutpc" && c) {                  // a piece deleted: a gap where it was (or the pieces after it move up)
    const m = stuMap(c), i = +d.k.slice(3), P = m.pieces.map(p => ({...p})), x = P[i]; if (!x) return;
    if (P.reduce((n, p) => n + p.b - p.a, 0) - (x.b - x.a) < 1) return toast("A clip has to keep at least a second of its video.", "warn");
    P.splice(i, 1); if (d.close) for (let k = i; k < P.length; k++) P[k].o -= x.len;
    stuLayout(c, P); S.stu.sel = "video"; stuProps(); return stuChanged();
  }
  if (a === "sturange") { S.stu.d.range = null; stuProps(); return stuChanged(); }
  if (a === "stupack" && c) { const P = stuMap(c).pieces.map(({a, b}) => ({a, b})); stuLayout(c, P); stuProps(); return stuChanged(); }
  if (a === "stuzoomby") { const from = S.stu.zoom || 1, to = from * (d.k === "1" ? 1.6 : 1 / 1.6), t0 = performance.now();
    (function step(now) { const u = Math.min(1, (now - t0) / 220), e = 1 - (1 - u) ** 3; stuZoom(from * Math.pow(to / from, e)); if (u < 1) requestAnimationFrame(step); })(t0); return; }
  if (a === "stustc") { stuStyleSet(d.w, d.k, d.k === "per" ? Number(d.v) : d.v); $$(`[data-act=stustc][data-w="${d.w}"][data-k="${d.k}"]`).forEach(x => x.classList.toggle("on", x.dataset.v === d.v)); return; }
  if (a === "stuaddtx" && c) {                     // a new text layer at the playhead, looking like the preset picked
    if ((S.stu.d.texts ||= []).length >= 12) return toast("A clip can have up to 12 text layers.", "warn");
    const at = Math.round(stuNow() * 20) / 20, pre = HOOK_PRESETS[+d.k]?.[1] || HOOK_PRESETS[0][1];
    S.stu.d.texts.push({text: "Your text", at, dur: 3, y: 50, ...pre, out: pre.out || "fade"});
    S.stu.sel = "tx:" + (S.stu.d.texts.length - 1); stuProps(); stuChanged();
    setTimeout(() => { const i = $("#stuprops [data-stutx]"); if (i) { i.focus(); i.select(); } }, 30);
    return;
  }
  if (a === "stumute") { S.stu.d.own = S.stu.d.own ? 0 : 100; stuProps(); return stuChanged(); }
  if (a === "stucropreset") { S.stu.d.frame = {...S.stu.d.frame, s: 1, x: 0, y: 0}; stuSide(); return stuChanged(); }
  if (a === "stubg") { S.stu.d.frame = {...S.stu.d.frame, bg: d.v}; stuSide(); return stuChanged(); }
  if (a === "stugsrc") { S.stu.d.game_src = d.k === "part" ? (S.stu.d.game_src || {x: 0.15, y: 0.1, w: 0.7, h: 0.8}) : null; stuSide(); return stuChanged(); }
  if (a === "stucapgo" && c) {
    if (Date.now() - (S.stu.ctDrag || 0) < 250) return;           // the end of dragging its time, not a click
    const g = stuGroups(S.stu.d.words, Math.max(1, Math.min((S.stu.d.capst || stuLook(c)?.cap)?.per || 3, 5)))[+d.k.slice(4)]; if (!g || !v) return;
    S.stu.capi = +d.k.slice(4);
    stuSeek(Math.max(0, g.s - 0.1)); stuPlay(true); clearTimeout(S.stu.capT); S.stu.capT = setTimeout(() => stuPlay(false), (g.e - g.s + 0.5) * 1000);
    if (S.stu.sel !== "caps") { S.stu.sel = "caps"; stuProps(); stuTl(); } return;
  }
  if (a === "stucapadd" && c) {               // a new line where the playhead is, its text ready to type
    const D = S.stu.d, t = Math.round(stuNow() * 20) / 20; if (!D.words) return;
    const end = t + 1.2, w = {w: "New", s: t, e: +(end - 0.02).toFixed(3)};
    const at = D.words.findIndex(x => x.s > t); D.words.splice(at < 0 ? D.words.length : at, 0, w);
    const gi = stuGroups(D.words, Math.max(1, Math.min((D.capst || stuLook(c)?.cap)?.per || 3, 5))).findIndex(g => g.ws.includes(w));
    S.stu.capi = gi; const pr = $("#stuprops"); if (pr) pr.dataset.k = ""; stuProps(); stuChanged();
    setTimeout(() => { const i = $(`#stucapl [data-ci="${gi}"] input`); if (i) { i.focus(); i.select(); i.scrollIntoView({block: "nearest"}); } }, 30);
    return;
  }
  if (a === "stuwm") { const x = S.stu.d.texts?.[+d.i]; if (!x?.wm) return; x.wm = {...x.wm, [d.k]: d.v}; const pr = $("#stuprops"); if (pr) pr.dataset.k = ""; stuProps(); return stuChanged(); }
  if (a === "stuctab") { S.stu.ctab = d.k; const pr = $("#stuprops"); if (pr) pr.dataset.k = ""; return stuProps(); }
  if (a === "stucapdel" && c) {
    const g = stuGroups(S.stu.d.words, Math.max(1, Math.min(stuLook(c)?.cap?.per || 3, 5)))[+d.k.slice(4)]; if (!g) return;
    S.stu.d.words.splice(S.stu.d.words.indexOf(g.ws[0]), g.ws.length); S.stu.sel = "caps"; const pr = $("#stuprops"); if (pr) pr.dataset.k = ""; stuSide(); stuProps(); return stuChanged();
  }
  if (a === "sturedo") return stuStep(false);
  if (a === "stusel") { if (Date.now() - (S.stu.moved || 0) < 300) return; S.stu.sel = d.k; stuProps(); stuTl(); if (stuNarrow()) stuSheet("props"); return; }
  if (a === "stuhear") return stuListen(d.u, b);
  if (a === "stuplay") return stuPlay();
  if (a === "stuback5") return stuSeek(stuNow() - 5);
  if (a === "stufwd5") return stuSeek(stuNow() + 5);
  if (a === "stufs") { const fr = $("#stustage"); (fr.requestFullscreen || fr.webkitRequestFullscreen)?.call(fr); return; }
  if (a === "stuopen" && c) return openClip(j.id, c.id);
  if (a === "stuaddsnd" && c) {
    if (S.stu.d.sounds.length >= 30) return toast("A clip can have up to 30 sound effects.", "warn");
    S.stu.d.sounds.push({id: d.k, at: Math.round(stuNow() * 20) / 20, vol: 100}); S.stu.d.sounds.sort((x, y) => x.at - y.at);
    S.stu.sel = "snd:" + S.stu.d.sounds.findIndex(x => x.id === d.k && Math.abs(x.at - stuNow()) < 0.06);
    const it = stuSnd(d.k); if (it) { const au = new Audio(it.url); au.volume = .9; au.play().catch(() => {}); }
    stuProps(); return stuChanged();
  }
  if (a === "stuaddfx" && c) {
    if (S.stu.d.effects.length >= 20) return toast("A clip can have up to 20 effects.", "warn");
    const L = stuLen(c), sp = d.k === "slow" || d.k === "fast", x = sp ? stuNowX() : stuNow();     // slow motion and speed-ups: on the video
    if (x == null) return toast("Move the playhead onto the video to slow it down or speed it up there.", "warn");
    const at = Math.round((sp ? Math.min(x, Math.max(0, L - 0.3)) : x) * 20) / 20, dur = sp ? Math.min(STU_FX[d.k][1], L - at) : STU_FX[d.k][1];
    S.stu.d.effects.push({kind: d.k, at, dur, ...(d.k === "zoom" ? {amt: 20} : {})}); S.stu.d.effects.sort((p, q) => p.at - q.at);
    S.stu.sel = "fx:" + S.stu.d.effects.findIndex(p => p.kind === d.k && p.at === at);
    if (!S.stu.playing) { const o = sp ? stuOut(stuMap(c), at) : at; stuSeek(Math.max(0, o - 0.3)); stuPlay(true); setTimeout(() => stuPlay(false), (dur / (d.k === "slow" ? 0.5 : 1) + 0.6) * 1000); }   // see it at once
    stuProps(); return stuChanged();
  }
  if (a === "stulook") { S.stu.d.look = d.k; $$(".stu-look").forEach(x => x.classList.toggle("on", x.dataset.k === d.k)); stuProps(); return stuChanged(); }
  if (a === "stuhere") {
    const [kind, i] = d.k.split(":"), it = kind === "fx" ? S.stu.d.effects[+i] : kind === "tx" ? S.stu.d.texts[+i] : kind === "im" ? S.stu.d.images[+i] : S.stu.d.sounds[+i]; if (!it) return;
    const x = kind === "fx" && stuSpd(it) ? stuNowX() : stuNow(); if (x == null) return toast("Move the playhead onto the video first.", "warn");
    it.at = Math.round(x * 20) / 20; stuProps(); return stuChanged();
  }
  if (a === "studel") {
    const [kind, i] = d.k.split(":"); (kind === "fx" ? S.stu.d.effects : kind === "tx" ? S.stu.d.texts : kind === "im" ? S.stu.d.images : S.stu.d.sounds).splice(+i, 1);
    S.stu.sel = "video"; stuProps(); if (kind === "im") stuSide(); return stuChanged();
  }
  if (a === "stulibmusic" && c) {
    b.disabled = true; b.textContent = "Adding…";
    try { const r = await send(`/api/jobs/${encodeURIComponent(j.id)}/clips/${encodeURIComponent(c.id)}/studio/music/lib`, {id: d.k}); stuGotSong(j, r);
      toast("Track added. Play the clip to hear it, then Export.", "ok"); }
    catch (er) { b.disabled = false; b.textContent = "Use"; toast(er.message, "bad", er.report ?? !er.status); }
    return;
  }
  if (a === "stustyle" && c) {
    if (d.k === c.template) return;
    if (!await stuStyleOk(c, d.k)) return;
    b && (b.disabled = true);
    try { await send(`/api/jobs/${encodeURIComponent(j.id)}/clips/${encodeURIComponent(c.id)}/render`, {template: d.k});
      toast(`Making it again with ${tplOf(d.k)?.name || "that brand kit"}.${stuHasWork(c) ? " Your Studio changes go back on by themselves." : ""}`, "ok"); await tick(); stuSide(); }
    catch (er) { b && (b.disabled = false); toast(er.message, "bad", er.report ?? !er.status); }
    return;
  }
  if (a === "studropmusic" && c) {
    try { const r = await send(`/api/jobs/${encodeURIComponent(j.id)}/clips/${encodeURIComponent(c.id)}/studio/music`, {}, "DELETE");
      const i = S.jobs.findIndex(y => y.id === j.id); if (i >= 0) S.jobs[i] = r; S.stu.d.music = null; S.stu.sel = "video";
      toast("Music removed.", "ok"); const keep = S.stu.d; drawStudio(true); S.stu.d = keep; stuProps(); stuChanged(); }
    catch (er) { toast(er.message, "bad", er.report ?? !er.status); }
    return;
  }
  if (a === "stuexport" && c) {
    const dl = !!d.dl;
    if (!stuDirty(c)) { if (dl) stuDownload(j, c); return; }        // nothing new: Export just downloads it
    if (!d.sure && !await ask("Save these changes to the clip?", "The edited clip replaces the one you have everywhere: on the video's page, in posts waiting to go out, and in downloads. You can change it again here at any time.", dl ? "Save and export" : "Save")) return;
    b.disabled = true; S.stu.dl = dl;
    const D = S.stu.d, body = {music: D.music, sounds: D.sounds, effects: D.effects, look: D.look, cuts: D.cuts, gaps: D.gaps || [], range: D.range || null, own: {vol: D.own ?? 100}, texts: (D.texts || []).map(({camp, ...x}) => x),
      images: (D.images || []).map(({camp, ...x}) => x), after: D.after || [],
      ...(D.words ? {over: true, words: D.words, hook: {text: D.hook || "", at: D.hook_at || 0, after: D.hook_after ?? 4}, layers: stuLayerChanges(c, D)} : {})};
    try { const r = await send(`/api/jobs/${encodeURIComponent(j.id)}/clips/${encodeURIComponent(c.id)}/studio`, body);
      const i = S.jobs.findIndex(y => y.id === j.id); if (i >= 0) S.jobs[i] = r; toast(dl ? "Saving. The download starts when it's ready." : "Saving. The clip updates in a few seconds.", "ok"); drawStudio(true); tick(); return true; }
    catch (er) { S.stu.dl = false; toast(er.message, "bad", er.report ?? !er.status); stuState(); }
  }
}
