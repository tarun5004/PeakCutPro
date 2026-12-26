/* One source timeline, independent output ranges. */
function batchTime(seconds) {
  const tenths = Math.round(seconds * 10);
  return fmtLen(Math.floor(tenths / 10)) + (tenths % 10 ? "." + tenths % 10 : "");
}

let batchYouTubeAPI;
function loadBatchYouTubeAPI() {
  if (window.YT?.Player) return Promise.resolve(window.YT);
  if (!batchYouTubeAPI) batchYouTubeAPI = new Promise(resolve => {
    const script = document.createElement("script");
    const previous = window.onYouTubeIframeAPIReady;
    let settled = false;
    const finish = api => {
      if (settled) return;
      settled = true;
      clearTimeout(timeout);
      window.onYouTubeIframeAPIReady = previous;
      if (!api) { script.remove(); batchYouTubeAPI = null; }
      resolve(api);
    };
    const timeout = setTimeout(() => finish(null), 8000);
    window.onYouTubeIframeAPIReady = () => {
      finish(window.YT?.Player ? window.YT : null);
      if (typeof previous === "function") previous();
    };
    script.onerror = () => finish(null);
    script.src = "https://www.youtube.com/iframe_api";
    document.head.append(script);
  });
  return batchYouTubeAPI;
}

async function showPreparedBatch(job, draft = [], settings = {}) {
  if (S.view !== "library") go("library");
  if (!jobOf(job.id)) S.jobs.unshift(job);
  render();
  for (let i = 0; i < 35; i++) {
    if (job.status === "done") {
      if (S.view === "library" && !$("#formdlg").open) openBatchEditor(job, draft, settings);
      return tick();
    }
    if (job.status === "error") { await tick(); throw new Error(job.error || "Could not open this video."); }
    await new Promise(resolve => setTimeout(resolve, 900));
    job = await api(`/api/jobs/${encodeURIComponent(job.id)}`);
  }
  toast("Source is being prepared. Open Batch Studio from its video card when ready.", "ok");
}

function composerPreviewSource(A) {
  const ready = [...A.files, ...A.links.filter(link => link.state === "ok")];
  return ready.length === 1 && !ready[0].retry && !ready[0].info?.is_live ? ready[0] : null;
}

async function openComposerPreview(A, source) {
  const options = jobOptions(), creator = targetCreator();
  A.busy = true;
  if (source.file) source.state = "up";
  drawAtt();
  try {
    let job = source.previewId && await api(`/api/jobs/${encodeURIComponent(source.previewId)}`).catch(() => null);
    if (!job || job.status === "error" || job.video_deleted) {
      job = source.file ? await sendBig(source, creator, options, "batch-source")
        : await send("/api/jobs", {url: source.url, creator, purpose: "batch-source"});
      source.previewId = job.id;
    }
    await showPreparedBatch(job, [], {mode: "ai", options});
  } finally {
    A.busy = false;
    if (source.file) source.state = "ready";
    drawAtt();
  }
}

async function openBatchFromLink(url, button) {
  if (!url || button.disabled) return;
  button.disabled = true;
  try {
    const job = await send("/api/jobs", {url, purpose: "batch-source"});
    return await showPreparedBatch(job);
  } catch (error) {
    toast(error.message, "bad");
  } finally {
    button.disabled = false;
  }
}

function pickBatchSource(button, draft = []) {
  const input = document.createElement("input");
  input.type = "file";
  input.accept = "video/*,.mkv,.mov,.mp4,.webm";
  input.onchange = async () => {
    const file = input.files[0];
    if (!file) return;
    button.disabled = true;
    const original = button.innerHTML;
    const upload = {file, set pct(n) { button.textContent = `Importing ${Math.round(n)}%`; }};
    try {
      await showPreparedBatch(await sendBig(upload, "", {}, "batch-source"), draft);
    } catch (error) {
      toast(error.message, "bad");
    } finally {
      button.innerHTML = original;
      button.disabled = false;
    }
  };
  input.click();
}

function openBatchEditor(job, draft = [], settings = {}) {
  const dlg = $("#formdlg"), duration = Number(job.duration);
  if (dlg.open || !Number.isFinite(duration) || duration < 3) return;
  const url = `/api/jobs/${encodeURIComponent(job.id)}`;
  const linked = job.source.type === "url" && job.source.batch_source;
  const vid = /^[A-Za-z0-9_-]{11}$/.test(job.batch_video_id || "") ? job.batch_video_id : "";
  const embed = (at, autoplay = false) => `https://www.youtube-nocookie.com/embed/${vid}?` +
    new URLSearchParams({playsinline: "1", enablejsapi: "1", origin: location.origin,
      start: Math.floor(at), autoplay: autoplay ? "1" : "0"});
  const langs = Object.entries(speechLangs());
  const options = settings.options || {};
  dlg.innerHTML = `<form class="dlg batch-editor">
    <h2>Video preview</h2>
    <p class="help">${esc(job.title || job.source.name)} · ${fmtLen(duration)}</p>
    ${linked ? `${vid ? `<iframe class="batch-preview" title="YouTube video preview" src="${embed(0)}" referrerpolicy="strict-origin-when-cross-origin" allow="autoplay" allowfullscreen></iframe>`
      : `<p class="help">For this link, play the original in a new tab or upload a copy to preview it here.</p>`}<a class="lnk" href="${esc(job.source.url)}" target="_blank" rel="noopener">Open original video</a>
      <img class="source-frame" data-remote-frame alt="Nearest timeline preview" hidden>`
      : `<video class="batch-preview" src="${url}/batch-source" preload="metadata" controls playsinline></video>`}
    <div class="source-frame" data-poster role="img" aria-label="Approximate source frame" hidden></div>
    <p class="help" data-video-status hidden>Browser preview is unavailable for this format. Use the timeline times below.</p>
    <div class="seg batch-modes" role="group" aria-label="How to make clips">
      <button type="button" data-mode="ai">Find highlights</button>
      <button type="button" data-mode="manual">Select my cuts</button>
    </div>
    <div class="row batch-nav">
      ${linked && vid ? `<button class="btn sm" type="button" data-preview-time>Play from cursor</button>` : ""}
      <button class="btn sm" type="button" data-mark="in">Set start at cursor</button>
      <button class="btn sm" type="button" data-mark="out">Set end at cursor</button>
      <label>Zoom <select name="zoom"><option value="0">Full video</option><option value="1200">20 min</option><option value="300">5 min</option><option value="60">1 min</option></select></label>
      <input name="window" type="range" min="0" max="0" step=".1" value="0" aria-label="Timeline position" disabled>
    </div>
    <div class="batch-track" aria-label="Drag on timeline to select a clip">
      <div class="batch-range-layer"></div><i class="batch-playhead" aria-hidden="true" hidden></i>
    </div>
    <div class="row batch-timestamps" aria-hidden="true"><small data-left></small><small data-quarter></small><small data-mid></small><small data-three-quarter></small><small data-right></small></div>
    <div class="row"><small data-time></small><small data-player-time></small></div>
    <p class="help" data-range-help></p>
    <div class="batch-list"></div>
    <div class="fields" data-manual-fields>
      <label class="f">Format<select name="aspect"><option value="16:9">YouTube video · 16:9</option><option value="9:16">Vertical · 9:16</option></select></label>
      <label class="f">Speech language<select name="lang">${langs.map(([id, v]) => `<option value="${esc(id)}">${esc(v.label || id)}${v.state === "ready" ? "" : " · setup required"}</option>`).join("")}</select></label>
      <label class="ck"><input name="captions" type="checkbox" ${job.batch_audio === false ? "disabled" : "checked"}> Auto-captions</label>
    </div>
    <div class="fields" data-ai-fields hidden>
      <label class="f">What should AI look for?<input name="focus" maxlength="120" value="${esc(options.focus || "")}"></label>
      <label class="f">Maximum clips<input name="count" type="number" min="1" max="20" value="${Number(options.max_clips || 6)}" required></label>
      <label class="f">Shortest clip (seconds)<input name="minLen" type="number" min="5" max="120" value="${Number(options.min_len || 15)}" required></label>
      <label class="f">Longest clip (seconds)<input name="maxLen" type="number" min="10" max="180" value="${Number(options.max_len || 60)}" required></label>
    </div>
    ${linked ? `<label class="ck"><input name="authorized" type="checkbox" required> I have permission to edit this video.</label>` : ""}
    <p class="help" data-batch-status role="status"></p>
    <div class="dlg-foot"><button class="btn" type="button" data-close>Close</button><button type="submit" class="btn primary" disabled>Generate batch</button></div>
  </form>`;
  const form = $("form", dlg), track = $(".batch-track", form), video = $("video", form), frame = $("iframe", form);
  const marker = $(".batch-playhead", track), rangeLayer = $(".batch-range-layer", track);
  const markIn = $('[data-mark="in"]', form), markOut = $('[data-mark="out"]', form);
  const status = $("[data-batch-status]", form), submit = $("button[type=submit]", form);
  const scroller = form.elements.window;
  const valid = (r, limit = 1200) => r.start >= 0 && r.end <= duration + .01 && r.end - r.start >= 3 - .0001 && r.end - r.start <= limit + .0001;
  const manualRanges = draft.filter(r => valid(r)).slice(0, 8).map(r => ({start:r.start, end:r.end}));
  const aiRanges = [];
  const prior = {start: Number(options.range_start || 0), end: Number(options.range_end || duration)};
  if (valid(prior, duration) && (prior.start > 0 || prior.end < duration)) aiRanges.push(prior);
  let mode = settings.mode === "ai" ? "ai" : "manual", ranges = mode === "ai" ? aiRanges : manualRanges;
  let windowStart = 0, windowLength = duration, playhead = 0, mark = null, drag = null, seekTimer, sending = false, sheet;
  let player, playerReady = false, playerTimer, closed = false;
  let remoteFrames = [];
  let requestId = crypto.randomUUID().replaceAll("-", "");
  let previousRequest;
  const xAt = time => (time - windowStart) / windowLength * 100;
  const rangeLimit = () => mode === "ai" ? duration : 1200;
  const bounded = (time, min, max) => Math.max(min, Math.min(max, time));
  const active = () => !closed && dlg.open && form.isConnected;
  const playerTime = () => {
    const time = video?.readyState ? video.currentTime : playerReady ? player.getCurrentTime() : null;
    return Number.isFinite(time) ? bounded(time, 0, duration) : null;
  };
  function paintPlayback() {
    const current = playerTime();
    const position = current === null ? -1 : xAt(current);
    marker.hidden = position < 0 || position > 100;
    if (!marker.hidden) marker.style.left = position + "%";
    const source = current === null ? "cursor" : "video time";
    markIn.textContent = "Set start at " + source;
    markOut.textContent = "Set end at " + source;
    $("[data-player-time]", form).textContent = current === null ? "" : "Video " + batchTime(current);
  }
  const fromPointer = e => {
    const rect = track.getBoundingClientRect();
    return Math.round((windowStart + windowLength * bounded((e.clientX - rect.left) / rect.width, 0, 1)) * 100) / 100;
  };
  function paintPoster(time) {
    if (!sheet) return;
    const frame = $("[data-poster]", form), n = Math.min(sheet.frames - 1, Math.floor(time / sheet.step));
    frame.hidden = false;
    frame.style.width = sheet.w + "px";
    frame.style.height = sheet.h + "px";
    frame.style.backgroundImage = `url("${url}/sb/0.jpg")`;
    frame.style.backgroundPosition = `${-(n % sheet.cols) * sheet.w}px ${-Math.floor(n / sheet.cols) * sheet.h}px`;
  }
  const moveHead = time => {
    playhead = time;
    $("[data-time]", form).textContent = "Cursor " + batchTime(time);
    paintPoster(time);
    if (remoteFrames.length) {
      const originalIndex = bounded(Math.floor(time / duration * remoteFrames.length), 0, remoteFrames.length - 1);
      const image = $("[data-remote-frame]", form);
      if (image.getAttribute("src") !== remoteFrames[originalIndex]) image.src = remoteFrames[originalIndex];
      image.hidden = false;
    }
    if (!video) return;
    clearTimeout(seekTimer);
    seekTimer = setTimeout(() => {
      if (active() && video.readyState && video.paused && Math.abs(video.currentTime - time) >= .1)
        video.currentTime = Math.min(time, video.duration);
    }, 150);
  };
  function paint() {
    const ai = mode === "ai";
    for (const button of form.querySelectorAll("[data-mode]")) button.setAttribute("aria-pressed", String(button.dataset.mode === mode));
    $("[data-ai-fields]", form).hidden = !ai;
    $("[data-manual-fields]", form).hidden = ai;
    for (const name of ["count", "minLen", "maxLen"]) form.elements[name].disabled = !ai;
    $("[data-range-help]", form).textContent = ai ? "Drag to choose where AI looks. With no selection, AI searches the full video."
      : "Drag to add multiple clips. Drag the ends to adjust them.";
    $("[data-left]", form).textContent = fmtLen(windowStart);
    for (const [name, fraction] of [["quarter", .25], ["mid", .5], ["three-quarter", .75]]) {
      $("[data-" + name + "]", form).textContent = fmtLen(windowStart + windowLength * fraction);
    }
    $("[data-right]", form).textContent = fmtLen(windowStart + windowLength);
    const shown = drag?.index == null && drag ? (ai ? [drag.range] : [...ranges, drag.range]) : ranges;
    rangeLayer.innerHTML = shown.map((range, i) => {
      const left = xAt(range.start), right = xAt(range.end);
      if (right < 0 || left > 100) return "";
      const handle = (edge, show) => show && i < ranges.length
        ? `<button type="button" class="batch-edge" aria-label="Adjust clip ${i + 1} ${edge}" data-edge="${edge}" data-index="${i}"></button>` : "";
      return `<div class="batch-range" style="left:${Math.max(0,left)}%;width:${Math.min(100,right)-Math.max(0,left)}%">${handle("start", left >= 0)}${handle("end", right <= 100)}</div>`;
    }).join("");
    $(".batch-list", form).innerHTML = ranges.map((r, i) => `<div class="row"><span>${ai ? "AI search range" : `Clip ${i + 1}`} · ${batchTime(r.start)}–${batchTime(r.end)} (${fmtLen(r.end - r.start)})</span><button class="btn sm ghost" type="button" data-drop="${i}">Remove</button></div>`).join("");
    paintPlayback();
    submit.textContent = ai ? "Find highlights" : "Generate batch";
    submit.disabled = sending || (!ai && !ranges.length);
  }
  function add(range) {
    if (!valid(range, rangeLimit())) { status.textContent = mode === "ai" ? "Select at least 3 seconds." : "Each range must be 3 seconds to 20 minutes."; return; }
    if (mode === "ai") ranges.length = 0;
    if (ranges.length >= 8) { status.textContent = "Choose up to eight clips per batch."; return; }
    ranges.push(range);
    status.textContent = "";
  }
  track.onpointerdown = event => {
    if (event.button !== 0 || sending) return;
    const at = fromPointer(event), edge = event.target.dataset.edge;
    const index = edge ? Number(event.target.dataset.index) : null;
    const previous = index == null ? null : {...ranges[index]};
    drag = {pointer: event.pointerId, anchor: at, index, edge, previous, range: {start: at, end: at}};
    video?.pause();
    track.setPointerCapture(event.pointerId);
    moveHead(at);
  };
  track.onpointermove = event => {
    if (event.pointerType === "touch" && !drag) return;
    const at = fromPointer(event);
    moveHead(at);
    if (!drag || event.pointerId !== drag.pointer) return;
    if (drag.edge) {
      const range = ranges[drag.index], other = drag.edge === "start" ? range.end : range.start;
      range[drag.edge] = drag.edge === "start" ? bounded(at, Math.max(0, other - rangeLimit()), other - 3)
        : bounded(at, other + 3, Math.min(duration, other + rangeLimit()));
      range[drag.edge] = Math.round(range[drag.edge] * 100) / 100;
    } else {
      drag.range = {start: Math.min(at, drag.anchor), end: Math.max(at, drag.anchor)};
    }
    paint();
  };
  track.onpointerup = event => {
    if (!drag || event.pointerId !== drag.pointer) return;
    track.onpointermove(event);
    if (!drag.edge && drag.range.end > drag.range.start) add(drag.range);
    drag = null;
    paint();
  };
  track.onpointercancel = () => {
    if (drag?.edge) ranges[drag.index] = drag.previous;
    drag = null;
    paint();
  };
  form.elements.zoom.onchange = () => {
    windowLength = Math.min(duration, Number(form.elements.zoom.value) || duration);
    scroller.max = duration - windowLength;
    scroller.disabled = windowLength === duration;
    scroller.value = bounded(playhead - windowLength / 2, 0, duration - windowLength);
    scroller.oninput();
  };
  scroller.oninput = () => { windowStart = Number(scroller.value); paint(); };
  if (video) video.onloadedmetadata = video.ontimeupdate = paintPlayback;
  if (video) video.onerror = async () => {
    if (!dlg.open || !form.isConnected) return;
    video.hidden = true;
    const note = $("[data-video-status]", form);
    note.hidden = false;
    note.textContent = "This format uses preview frames. Preparing them…";
    try {
      for (let i = 0; i < 40 && dlg.open && form.isConnected; i++) {
        const result = await send(url + "/sb", {});
        if (result.state === "ready" && result.sb?.frames) {
          sheet = result.sb;
          paintPoster(playhead);
          note.textContent = "Approximate frame · Cut points use the exact timeline time.";
          return;
        }
        if (result.state !== "making") break;
        await new Promise(resolve => setTimeout(resolve, 2000));
      }
    } catch {}
    note.textContent = "Preview frames unavailable. You can still select times on the timeline.";
  };
  form.onclick = event => {
    const button = event.target.closest("button");
    if (!button || sending) return;
    if (button.dataset.mode && button.dataset.mode !== mode) {
      mode = button.dataset.mode;
      ranges = mode === "ai" ? aiRanges : manualRanges;
      mark = null;
      status.textContent = "";
      paint();
    }
    if (button.hasAttribute("data-close")) dlg.close();
    if (button.hasAttribute("data-preview-time") && frame) {
      if (playerReady) { player.seekTo(playhead, true); player.playVideo(); }
      else frame.src = embed(playhead, true);
    }
    if (button.dataset.drop != null) { ranges.splice(Number(button.dataset.drop), 1); paint(); }
    if (button.dataset.mark === "in") {
      mark = Math.round((playerTime() ?? playhead) * 100) / 100;
      status.textContent = "Start selected at " + batchTime(mark);
    }
    if (button.dataset.mark === "out") {
      if (mark === null) { status.textContent = "Set the start first."; return; }
      add({start: mark, end: Math.round((playerTime() ?? playhead) * 100) / 100});
      mark = null;
      paint();
    }
  };
  form.onsubmit = async event => {
    event.preventDefault();
    const ai = mode === "ai";
    if (sending || (!ai && !ranges.length)) return;
    const authorized = linked ? {authorized: form.elements.authorized.checked} : {};
    const payload = ai ? {...(ranges[0] || {start: 0, end: duration}), ...authorized,
      options: {...options, focus: form.elements.focus.value, max_clips: Number(form.elements.count.value),
        min_len: Number(form.elements.minLen.value), max_len: Number(form.elements.maxLen.value)}}
      : {ranges, aspect: form.elements.aspect.value, captions: form.elements.captions.checked, lang: form.elements.lang.value, ...authorized};
    if (ai && payload.options.min_len >= payload.options.max_len) {
      status.textContent = "The longest clip must be longer than the shortest clip.";
      return;
    }
    const signature = JSON.stringify([mode, payload]);
    if (previousRequest && previousRequest !== signature) requestId = crypto.randomUUID().replaceAll("-", "");
    previousRequest = signature;
    sending = true;
    paint();
    status.textContent = ai ? "Queuing AI clipping…" : "Queuing the batch…";
    try {
      await send(url + (ai ? "/find-highlights" : "/batch"), {id: requestId, ...payload});
      dlg.close();
      toast(ai ? "AI clipping queued. Watch for clips in All videos." : "Batch queued. Each clip will show progress on this video.", "ok");
      await tick();
    } catch (error) {
      status.textContent = error.message;
    } finally {
      sending = false;
      paint();
    }
  };
  dlg.addEventListener("close", () => {
    closed = true;
    clearTimeout(seekTimer);
    clearInterval(playerTimer);
    if (player) player.destroy();
    else if (frame) frame.src = "about:blank";
    if (video) { video.pause(); video.removeAttribute("src"); video.load(); }
  }, {once:true});
  paint();
  moveHead(0);
  if (ranges.length < draft.length) status.textContent = "Some saved ranges do not fit this file. Review the remaining selections.";
  dlg.showModal();
  if (frame) loadBatchYouTubeAPI().then(api => {
    if (!api || !active()) return;
    player = new api.Player(frame, {events: {
      onReady: event => {
        if (!active()) return;
        player = event.target;
        playerReady = true;
        paintPlayback();
        playerTimer = setInterval(() => { if (active() && !document.hidden) paintPlayback(); }, 250);
      },
      onError: () => {
        if (!active()) return;
        playerReady = false;
        clearInterval(playerTimer);
        paintPlayback();
        const note = $("[data-video-status]", form);
        note.hidden = false;
        note.textContent = "YouTube playback is unavailable here. You can still select ranges on the timeline.";
      }
    }});
  }).catch(() => {});
  if (linked && vid) api("/api/preview/frames?" + new URLSearchParams({url: job.source.url})).then(result => {
    if (!dlg.open || !form.isConnected) return;
    const frames = result.frames || [];
    if (frames.length <= 12 && frames.every(src => /^data:image\/jpeg;base64,[A-Za-z0-9+/=]+$/.test(src))) {
      remoteFrames = frames;
      moveHead(playhead);
    }
  }).catch(() => {});
}

function openBatchResult(job, cid) {
  const clip = job.clips.find(c => c.id === cid && c.batch_id);
  const dlg = $("#formdlg");
  if (!clip || clip.status !== "done" || dlg.open) return;
  const media = `/media/${encodeURIComponent(job.id)}/${encodeURIComponent(clip.file)}`;
  const base = `/api/jobs/${encodeURIComponent(job.id)}`;
  dlg.innerHTML = `<form class="dlg batch-editor">
    <h2>Review clip</h2><video class="batch-preview" controls playsinline preload="metadata" src="${media}"></video>
    <label class="f">Title<input name="title" maxlength="100" value="${esc(clip.title || "")}" required></label>
    <label class="f">Description<textarea name="description" rows="3" maxlength="2000">${esc(clip.description || "")}</textarea></label>
    <label class="f">Hashtags<input name="hashtags" maxlength="200" value="${esc((clip.hashtags || []).join(" "))}"></label>
    <p class="help" role="status"></p>
    <div class="dlg-foot">
      <a class="btn" href="${media}?download=1">Download MP4</a>
      ${clip.subtitle ? `<a class="btn" href="${base}/batch/${encodeURIComponent(clip.id)}/captions">Download SRT</a>` : ""}
      <button class="btn" type="button" data-close>Close</button><button class="btn primary">Save post text</button>
    </div></form>`;
  const form = $("form", dlg), submit = $("button:not([type=button])", form);
  $("[data-close]", form).onclick = () => dlg.close();
  form.onsubmit = async event => {
    event.preventDefault();
    submit.disabled = true;
    try {
      const updated = await api(`${base}/clips/${encodeURIComponent(clip.id)}`, {method:"PATCH", body:JSON.stringify({
        title: form.elements.title.value, description: form.elements.description.value, hashtags: form.elements.hashtags.value
      }), headers:{"Content-Type":"application/json"}});
      Object.assign(job, updated);
      $("p", form).textContent = "Post text saved.";
      await tick();
    } catch (error) { $("p", form).textContent = error.message; }
    finally { submit.disabled = false; }
  };
  dlg.showModal();
}

function openBatchPublish(job, cid) {
  const dlg = $("#formdlg");
  const clips = job.clips.filter(c => c.batch_id && c.status === "done");
  const targets = (S.accounts || []).filter(a => a.platform === "youtube" || a.platform === "instagram");
  if (dlg.open || !clips.length) return;
  if (!targets.length) return toast("Connect YouTube or Instagram in Settings before publishing.", "warn");
  dlg.innerHTML = `<form class="dlg batch-editor">
    <h2>Publish batch</h2>
    <div class="fields"><fieldset><legend>Clips</legend><div class="batch-list">
      ${clips.map((c, i) => `<label class="ck"><input type="checkbox" name="clip" value="${esc(c.id)}" ${cid ? c.id === cid ? "checked" : "" : i < 8 ? "checked" : ""}> ${esc(c.title)} · ${fmtLen(c.end-c.start)}</label>`).join("")}
    </div></fieldset><fieldset><legend>Accounts</legend><div class="batch-list">
      ${targets.map(a => `<label class="ck"><input type="checkbox" name="account" value="${esc(a.id)}"> ${a.platform === "youtube" ? "YouTube" : "Instagram"} · ${esc(a.name)}</label>`).join("")}
    </div></fieldset></div>
    <label class="f">First post time <input name="at" type="datetime-local"></label>
    <p class="help">Leave the time blank to use your next posting slots. With a time set, clips are spaced one hour apart.</p>
    <label class="ck"><input name="authorized" type="checkbox" required> I have permission to publish these clips on the selected accounts.</label>
    <p class="help" data-publish-status role="status"></p>
    <div class="dlg-foot"><button class="btn" type="button" data-close>Cancel</button><button class="btn primary" type="submit">Queue selected posts</button></div></form>`;
  const form = $("form", dlg), status = $("[data-publish-status]", form), submit = $("button[type=submit]", form);
  $("[data-close]", form).onclick = () => dlg.close();
  form.onsubmit = async event => {
    event.preventDefault();
    const data = new FormData(form), clipIds = data.getAll("clip"), accountIds = data.getAll("account");
    if (!clipIds.length || clipIds.length > 8 || !accountIds.length) {
      status.textContent = "Select up to eight clips and at least one account.";
      return;
    }
    submit.disabled = true;
    try {
      const when = data.get("at");
      const result = await send("/api/posts/batch", {job: job.id, clips: clipIds, accounts: accountIds, authorized:true,
        ...(when ? {at: new Date(when).getTime() / 1000} : {})});
      dlg.close();
      toast(result.queued ? `${result.queued} posts queued. Open Schedule to manage them.` : "The selection is already queued or posted.", "ok");
      await tick();
    } catch (error) { status.textContent = error.message; }
    finally { submit.disabled = false; }
  };
  dlg.showModal();
}
