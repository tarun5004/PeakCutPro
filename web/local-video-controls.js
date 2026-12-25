/* Manual cuts from retained source footage and live controls. */
function openRangeEditor(job, recording = false) {
  const id = encodeURIComponent(job.id);
  const lower = recording ? Number(job.live.tl_from || 0) : 0;
  const upper = recording ? Number(job.live.tl_to || 0) : Number(job.duration);
  if (!Number.isFinite(upper) || upper - lower < 3) {
    return toast(recording ? "Wait until at least 3 seconds are in the buffer." : "This source is too short.", "warn");
  }
  const dlg = $("#formdlg");
  dlg.innerHTML = `<form class="dlg">
    <h2>${recording ? "Mark a live clip" : "Make a clip from this video"}</h2>
    <p class="help">${esc(job.title || job.source?.name || "Video")} · ${fmtLen(lower)} to ${fmtLen(upper)}</p>
    <div class="fields">
      <label class="f">Start (seconds)<input name="start" type="number" min="${lower}" max="${upper}" step="any" required></label>
      <label class="f">End (seconds)<input name="end" type="number" min="${lower}" max="${upper}" step="any" required></label>
      <label class="f">Heading<input name="hook" maxlength="60" placeholder="Optional"></label>
    </div>
    ${recording ? "" : `<label class="f">Preview time <input name="seek" type="range" min="0" max="${upper}" step=".1" value="0"></label>
      <div class="source-frame" hidden role="img" aria-label="Frame at the preview time"></div>
      <p class="help" data-storyboard role="status">Preparing preview frames…</p>
      <p class="help" data-transcript></p>`}
    <p class="help" data-range-status role="status"></p>
    <div class="dlg-foot"><button class="btn" type="button" data-cancel>Cancel</button><button class="btn primary" type="submit">Make clip</button></div>
  </form>`;
  const form = $("form", dlg);
  const start = form.elements.start;
  const end = form.elements.end;
  const heading = form.elements.hook;
  const status = $("[data-range-status]", form);
  const save = $("button[type=submit]", form);
  start.value = recording ? Math.max(lower, upper - 30) : 0;
  end.value = recording ? upper : Math.min(30, upper);
  $("[data-cancel]", form).onclick = () => dlg.close();
  dlg.showModal();
  const current = () => dlg.open && form.isConnected;

  if (!recording) {
    let sheet;
    let pendingTranscript;
    const seek = form.elements.seek;
    const frame = $(".source-frame", form);
    const caption = $("[data-transcript]", form);
    const progress = $("[data-storyboard]", form);
    const paintFrame = () => {
      if (!sheet) return;
      const time = Number(seek.value);
      const position = Math.min(sheet.n - 1, Math.floor(time * sheet.fps));
      const per = sheet.cols * sheet.rows;
      const cell = position % per;
      frame.hidden = false;
      frame.style.width = sheet.w + "px";
      frame.style.height = sheet.h + "px";
      frame.style.backgroundImage = `url("/api/jobs/${id}/sb/${Math.floor(position / per)}.jpg")`;
      frame.style.backgroundPosition = `${-(cell % sheet.cols) * sheet.w}px ${-Math.floor(cell / sheet.cols) * sheet.h}px`;
      progress.textContent = fmtLen(time);
    };
    seek.oninput = paintFrame;
    const readWords = () => {
      clearTimeout(pendingTranscript);
      pendingTranscript = setTimeout(async () => {
        const a = start.value, b = end.value;
        if (!current() || Number(b) <= Number(a)) return;
        try {
          const value = await api(`/api/jobs/${id}/said?${new URLSearchParams({a, b})}`);
          if (current() && a === start.value && b === end.value) caption.textContent = value.text || "";
        } catch {
          if (current()) caption.textContent = "";
        }
      }, 300);
    };
    start.oninput = end.oninput = readWords;
    readWords();
    const frames = async () => {
      if (!current() || document.hidden) return;
      try {
        const data = await send(`/api/jobs/${id}/sb`, {});
        if (!current()) return;
        if (data.state === "making") { setTimeout(frames, 1500); return; }
        if (data.state === "ready" && data.sb?.n > 0) { sheet = data.sb; paintFrame(); return; }
        progress.textContent = "Preview frames are unavailable. You can still enter a time range.";
      } catch (error) {
        if (current()) progress.textContent = error.message;
      }
    };
    frames();
    const onVisible = () => { if (current() && !document.hidden && !sheet) frames(); };
    document.addEventListener("visibilitychange", onVisible);
    dlg.addEventListener("close", () => document.removeEventListener("visibilitychange", onVisible), {once:true});
  }

  form.onsubmit = async event => {
    event.preventDefault();
    const from = Number(start.value), to = Number(end.value);
    if (to - from < 3 || to - from > 180) {
      status.textContent = "Choose a range from 3 seconds to 3 minutes.";
      return;
    }
    save.disabled = true;
    status.textContent = "Starting the clip…";
    try {
      const path = recording ? `/api/live/${id}/mark` : `/api/jobs/${id}/range`;
      await send(path, {start: from, end: to, hook: heading.value.trim()});
      if (current()) dlg.close();
      toast("Making the selected clip.", "ok");
      await tick();
    } catch (error) {
      if (current()) { status.textContent = error.message; save.disabled = false; }
    }
  };
}

function editLiveInstructions(job) {
  const dlg = $("#formdlg");
  dlg.innerHTML = `<form class="dlg">
    <h2>Live clipping instructions</h2>
    <label class="f">What should the AI look for?<input name="ask" maxlength="120" value="${esc(job.options?.ask || "")}"></label>
    <p class="help" data-ask-status role="status"></p>
    <div class="dlg-foot"><button class="btn" type="button" data-cancel>Cancel</button><button class="btn primary" type="submit">Save</button></div>
  </form>`;
  const form = $("form", dlg);
  const save = $("button[type=submit]", form);
  $("[data-cancel]", form).onclick = () => dlg.close();
  dlg.showModal();
  form.onsubmit = async event => {
    event.preventDefault();
    save.disabled = true;
    try {
      await send(`/api/jobs/${encodeURIComponent(job.id)}/ask`, {ask: form.elements.ask.value});
      if (form.isConnected && dlg.open) dlg.close();
      toast("Live instructions saved.", "ok");
      await tick();
    } catch (error) {
      $("[data-ask-status]", form).textContent = error.message;
      save.disabled = false;
    }
  };
}

async function previewLinkFrames(link) {
  const dlg = $("#formdlg");
  const composer = att();
  dlg.innerHTML = `<form class="dlg">
    <h2>Select a video range</h2><p class="help">${esc(link.info?.title || "Video link")}</p>
    <div class="link-frame-list"></div><p class="help" data-preview-status role="status">Getting preview frames…</p>
    <div class="fields">
      <label class="f">Start<input name="start" placeholder="0:00" maxlength="14" required></label>
      <label class="f">End<input name="end" placeholder="0:30" maxlength="14" required></label>
    </div>
    <p class="help">Use seconds or mm:ss. A manual cut makes one clip from the exact range.</p>
    <p class="help" data-range-error role="alert"></p>
    <div class="dlg-foot"><button type="button" class="btn" data-cancel>Cancel</button><button type="submit" class="btn" value="ai">Use range for AI</button><button type="submit" class="btn primary" value="manual">Cut this part</button></div>
  </form>`;
  const form = $("form", dlg);
  const status = $("[data-preview-status]", form);
  const start = form.elements.start;
  const end = form.elements.end;
  let duration = Number(link.info?.duration) || 0;
  start.value = link.range?.range_start ?? 0;
  end.value = link.range?.range_end ?? Math.min(duration || 30, 30);
  $("[data-cancel]", form).onclick = () => dlg.close();
  dlg.showModal();
  const error = $("[data-range-error]", form);
  const parseTime = value => {
    const text = value.trim();
    if (!/^\d+(?::[0-5]?\d){0,2}(?:\.\d{1,2})?$/.test(text)) return NaN;
    return text.split(":").reduce((seconds, part) => seconds * 60 + Number(part), 0);
  };
  form.onsubmit = async event => {
    event.preventDefault();
    const a = parseTime(start.value), b = parseTime(end.value);
    if (!Number.isFinite(a) || !Number.isFinite(b) || b <= a || (duration && b > duration + .01)) {
      error.textContent = "Choose valid start and end times within the video.";
      return;
    }
    if (event.submitter?.value === "ai") {
      link.range = {range_start: a, range_end: b};
      dlg.close();
      drawAtt();
      toast("Range selected for AI clipping.", "ok");
      return;
    }
    if (b - a < 3 - .0001 || b - a > 180 + .0001) {
      error.textContent = "Choose a clip from 3 seconds to 3 minutes long.";
      return;
    }
    if (composer.busy || link.sending) return;
    link.sending = true;
    composer.busy = true;
    drawAtt();
    const buttons = [...form.querySelectorAll("button[type=submit]")];
    buttons.forEach(button => { button.disabled = true; });
    error.textContent = "";
    try {
      const job = await send("/api/jobs", {url: link.url, creator: targetCreator(),
        options: {template: $("#o_tpl")?.value || "", hook_text: $("#o_hook")?.value || ""},
        manual_range: {start: a, end: b}});
      composer.links = composer.links.filter(item => item !== link);
      if (!jobOf(job.id)) S.jobs.unshift(job);
      if (form.isConnected && dlg.open) dlg.close();
      if (S.view === "overview") go("library");
      drawAtt();
      render();
      toast("Manual cut queued.", "ok");
      tick();
    } catch (failure) {
      error.textContent = failure.message;
    } finally {
      link.sending = false;
      composer.busy = false;
      buttons.forEach(button => { button.disabled = false; });
      drawAtt();
    }
  };
  try {
    const data = await api("/api/preview/frames?" + new URLSearchParams({url: link.url}));
    if (!form.isConnected || !dlg.open) return;
    duration = Number(data.duration) || duration;
    if (duration && !link.range && end.value === "30" && duration < 30) end.value = Math.floor(duration * 100) / 100;
    const strip = $(".link-frame-list", form);
    (data.frames || []).slice(0, 12).forEach((src, index, list) => {
      if (!/^data:image\/jpeg;base64,[A-Za-z0-9+/=]+$/.test(src)) return;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "btn sm";
      const time = data.times?.[index] ?? duration * index / list.length;
      const preview = document.createElement("img");
      preview.src = src;
      preview.alt = "Frame at " + fmtLen(time);
      button.append(preview, document.createTextNode(fmtLen(time)));
      button.onclick = () => {
        start.value = Math.round(time * 10) / 10;
        end.value = Math.floor(Math.min(duration || time + 30, time + 30) * 100) / 100;
        status.textContent = "";
      };
      strip.append(button);
    });
    status.textContent = strip.children.length ? "Pick a preview frame or enter an exact time." : "Preview frames are unavailable for this link.";
  } catch (error) {
    if (form.isConnected && dlg.open) status.textContent = error.message;
  }
}
