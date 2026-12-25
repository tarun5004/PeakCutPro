/* PeakCutPro Studio. Public project documents are never sent back as editable drafts. */
'use strict';
const StudioCore = (() => {
  const keys = ['name', 'canvas', 'segments', 'captions', 'overlays', 'music', 'post'];
  const clone = value => JSON.parse(JSON.stringify(value));
  const editable = project => Object.fromEntries(keys.map(key => [key, clone(project[key])]));
  const duration = segments => segments.reduce((sum, segment) => sum + segment.out - segment.in, 0);
  function locate(segments, time) {
    let start = 0;
    for (let index = 0; index < segments.length; index++) {
      const segment = segments[index], length = segment.out - segment.in;
      if (time < start + length || index === segments.length - 1) return {index, source: segment.in + Math.max(0, Math.min(length, time - start)), start};
      start += length;
    }
    return null;
  }
  function mappedWords(project) {
    const source = [...project.captions.words].sort((a, b) => a.s - b.s || a.e - b.e), mapped = [];
    let offset = 0;
    for (const segment of project.segments) {
      for (const word of source) {
        if (word.s >= segment.out) break;
        const s = Math.max(word.s, segment.in), e = Math.min(word.e, segment.out);
        if (word.asset_id === segment.asset_id && e > s) {
          if (mapped.length >= 20000) throw new Error('Selected segments expand captions beyond 20,000 output words. Remove repeated segments or words.');
          mapped.push({w: word.w, s: offset + s - segment.in, e: offset + e - segment.in});
        }
      }
      offset += segment.out - segment.in;
    }
    return mapped;
  }
  function groups(words) {
    const result = []; let group = [];
    for (const word of words) {
      if (group.length && (group.length >= 6 || group.map(item => item.w).join(' ').length + word.w.length > 42 || word.s - group[group.length - 1].e > .5 || word.e - group[0].s > 3)) { result.push(group); group = []; }
      group.push(word);
    }
    if (group.length) result.push(group);
    return result;
  }
  // FFmpeg rounds crop dimensions/positions onto the YUV420 even-pixel grid.
  function cropRect(crop, width, height) {
    const even = value => Math.floor(value / 2) * 2;
    const w = Math.min(even(width), Math.max(2, even(width * crop.w)));
    const h = Math.min(even(height), Math.max(2, even(height * crop.h)));
    return [Math.min(even(width * crop.x), even(width - w)), Math.min(even(height * crop.y), even(height - h)), w, h];
  }
  return {clone, editable, duration, locate, mappedWords, groups, cropRect};
})();
if (typeof module !== 'undefined' && module.exports) module.exports = StudioCore;
if (typeof document !== 'undefined') (() => {
  const {clone, editable, duration, locate, mappedWords, groups, cropRect} = StudioCore;
  const $ = id => document.getElementById(id), base = '/api/studio';
  const video = $('source-video'), audio = $('music-audio'), canvas = $('preview'), context = canvas.getContext('2d');
  const state = {project: null, projects: [], selected: null, epoch: 0, edit: 0, saved: 0, saving: null, timer: null, blocked: false, busy: false, loadingProject: false, tasks: [], taskEpoch: 0, applied: new Set(), taskActions: new Set(), undo: [], redo: [], page: 0, time: 0, playing: false, previewIndex: -1, started: 0, startedAt: 0, mapped: [], groups: [], metadata: null};
  let pollTimer, audioContext, videoGain, musicGain;
  // Values live independently of DOM nodes: paging or reconciliation may replace a row.
  const pendingInputs = new Map();
  const pendingKey = node => node.id || node.getAttribute('data-draft-key') || node.getAttribute('aria-label');
  function trackPending(node) { pendingInputs.set(pendingKey(node), {field:node.id || node.getAttribute('aria-label') || 'Editing field', value:node.type === 'checkbox' ? node.checked : node.value}); }
  const uid = prefix => prefix + '_' + (globalThis.crypto?.randomUUID?.() || Math.random().toString(36).slice(2)).replaceAll('-', '');
  const fmt = seconds => { const ms = Math.round(Math.max(0, seconds) * 1000); return String(Math.floor(ms / 60000)).padStart(2, '0') + ':' + String(Math.floor(ms / 1000) % 60).padStart(2, '0') + '.' + String(ms % 1000).padStart(3, '0'); };
  const active = task => ['queued', 'running'].includes(task.status);
  const selected = () => state.project?.segments.find(item => item.id === state.selected);
  const source = () => state.project?.assets.find(asset => asset.kind === 'video');
  const dirty = () => state.edit !== state.saved;
  const numeric = (value, min, max, label) => { const number = typeof value === 'string' && !value.trim() ? NaN : Number(value); if (!Number.isFinite(number) || number < min || number > max) throw new Error(`${label} must be between ${min} and ${max}.`); return number; };
  function element(tag, text, className) { const node = document.createElement(tag); if (text !== undefined) node.textContent = text; if (className) node.className = className; return node; }
  function button(text, action, className) { const node = element('button', text, className); node.type = 'button'; node.addEventListener('click', () => run(action)); return node; }
  function notify(message, kind = '') { $('notice').textContent = message; $('notice').className = kind; $('notice').hidden = !message; }
  function conflict(message = 'Server revision changed. Download your draft or reload the server version.') { state.blocked = true; clearTimeout(state.timer); $('stale-banner').hidden = false; notify(message, 'error'); updateControls(); }
  async function api(path, body, method = 'GET') {
    const options = {method, credentials: 'same-origin', headers: {}};
    if (body !== undefined) { options.headers['Content-Type'] = 'application/json'; options.body = JSON.stringify(body); }
    const response = await fetch(path, options);
    if (response.status === 401) throw new Error('Your session expired. Open the sign-in page in another tab, then retry.');
    let data; try { data = await response.json(); } catch { throw new Error(`Server returned ${response.status}. Try again.`); }
    if (!response.ok) { const error = new Error(typeof data.detail === 'string' ? data.detail : `Request failed (${response.status}).`); error.status = response.status; throw error; }
    return data;
  }
  async function run(action) { try { await action(); } catch (error) { notify(error.message || String(error), 'error'); updateControls(); } }
  function updateControls() {
    const p = state.project, locked = !p || state.busy || state.blocked;
    $('properties').disabled = locked;
    $('project-name').disabled = locked;
    $('video-upload').disabled = locked || !!source();
    $('music-upload').disabled = locked || !!p?.assets.some(item => item.kind === 'audio');
    $('save-button').disabled = locked || (!dirty() && !pendingInputs.size && !state.saving);
    $('new-project').disabled = state.busy || !!state.saving;
    $('undo').disabled = locked || !state.undo.length;
    $('redo').disabled = locked || !state.redo.length;
    $('export-button').disabled = locked || !p.segments.length;
    $('play').disabled = !p?.segments.length || state.busy;
    $('jump-start').disabled = $('play').disabled;
    $('playhead').disabled = $('play').disabled;
    $('split-segment').disabled = locked || !selected() || p.segments.length >= 100;
    $('remove-segment').disabled = locked || !selected();
    $('generate-captions').disabled = locked || !source()?.has_audio || state.tasks.some(task => task.kind === 'captions' && active(task));
    $('generate-metadata').disabled = locked || state.mapped.length < 4 || state.tasks.some(task => task.kind === 'metadata' && active(task));
    $('add-word').disabled = locked || !source() || p.captions.words.length >= 20000;
    $('add-overlay').disabled = locked || !p.segments.length || p.overlays.length >= 50;
    $('add-source-segment').disabled = locked || !source() || p.segments.length >= 100;
    $('save-state').textContent = state.busy ? 'Working…' : state.blocked ? 'Save paused · revision conflict' : state.saving ? 'Saving…' : pendingInputs.size ? 'Finish editing the current field' : dirty() ? 'Unsaved changes' : p ? `Saved · revision ${p.revision}` : 'Open or create a project';
    $('save-state').style.color = dirty() || pendingInputs.size || state.blocked ? '#f1d69e' : '';
    document.querySelectorAll('.project-card').forEach(node => node.disabled = state.busy || !!state.saving);
    $('timeline').querySelectorAll('button').forEach(node => node.disabled = locked || !!pendingInputs.size);
    document.querySelectorAll('.task[data-task]').forEach(card => {
      const task = state.tasks.find(item => item.id === card.dataset.task);
      card.querySelectorAll('button').forEach(node => node.disabled = state.taskActions.has(card.dataset.task) || state.busy || (state.blocked && !active(task)));
    });
    $('captions-download').setAttribute('aria-disabled', String(!p || dirty() || pendingInputs.size || state.blocked || state.busy));
    $('captions-download').tabIndex = p && !dirty() && !pendingInputs.size ? 0 : -1;
  }
  function validate(project) {
    if (!project.name.trim()) throw new Error('Give this project a name.');
    const total = duration(project.segments), assets = new Map(project.assets.map(asset => [asset.id, asset]));
    for (const segment of project.segments) {
      const asset = assets.get(segment.asset_id);
      numeric(segment.in, 0, asset.duration, 'Source in'); numeric(segment.out, 0, asset.duration, 'Source out');
      if (segment.out <= segment.in) throw new Error('Source out must be later than source in.');
      const crop = segment.crop;
      for (const axis of ['x', 'y', 'w', 'h']) numeric(crop[axis], axis === 'w' || axis === 'h' ? .000001 : 0, 1, `Crop ${axis}`);
      if (crop.x + crop.w > 1.000001 || crop.y + crop.h > 1.000001) throw new Error('Crop must stay within the source. Reduce X/Y or width/height first.');
    }
    for (const word of project.captions.words) {
      if (!word.w.trim()) throw new Error('Caption words cannot be blank. Use × to remove a word.');
      numeric(word.s, 0, assets.get(word.asset_id).duration, 'Word start'); numeric(word.e, 0, assets.get(word.asset_id).duration, 'Word end');
      if (word.e <= word.s) throw new Error('Word end must be later than word start (source seconds).');
    }
    for (const overlay of project.overlays) {
      if (!overlay.text.trim()) throw new Error('Overlay text cannot be blank.');
      numeric(overlay.start, 0, total, 'Overlay start'); numeric(overlay.end, 0, total, 'Overlay end');
      if (overlay.end <= overlay.start) throw new Error('Overlay end must follow its start. Shortening the timeline may require editing/removing overlays first.');
    }
    if (project.post.hashtags.length > 30 || project.post.hashtags.some(tag => tag.length > 100)) throw new Error('Use up to 30 hashtags, each at most 100 characters.');
    mappedWords(project);
    if (new Blob([JSON.stringify(editable(project))]).size > 2 * 1024 * 1024) throw new Error('Project exceeds the 2 MiB document limit. Remove some caption words or overlays.');
  }
  function change(apply, options = {}) {
    if (!state.project || state.busy || state.blocked) return;
    const before = editable(state.project), next = {...state.project, ...clone(before)};
    try { apply(next); validate(next); } catch (error) { if (options.inputNode) { trackPending(options.inputNode); updateControls(); } else render(); throw error; }
    if (options.inputNode) pendingInputs.delete(pendingKey(options.inputNode));
    if (JSON.stringify(before) === JSON.stringify(editable(next))) { updateControls(); return; }
    pause(); state.undo.push(before); if (state.undo.length > 20) state.undo.shift(); state.redo = [];
    state.project = next; state.edit++; state.metadata = options.keepMetadata ? state.metadata : null;
    state.time = Math.min(state.time, duration(next.segments));
    if (options.light) { renderMetadata(); updateControls(); draw(); } else { render(); seek(state.time); } scheduleSave();
  }
  function scheduleSave() { clearTimeout(state.timer); updateControls(); if (!state.blocked) state.timer = setTimeout(() => run(() => save()), 650); }
  async function save() {
    clearTimeout(state.timer);
    if (pendingInputs.size) throw new Error('Finish the current field with a valid value before saving or switching projects.');
    if (state.saving) { await state.saving; if (dirty()) return save(); return; }
    if (!state.project || !dirty()) return;
    if (state.blocked) throw new Error('Save is paused. Resolve the revision conflict first.');
    const epoch = state.epoch, edit = state.edit, id = state.project.id;
    const payload = {...editable(state.project), revision: state.project.revision}; validate(state.project);
    state.saving = (async () => {
      try {
        const result = await api(`${base}/projects/${id}`, payload, 'PUT');
        if (state.epoch !== epoch || state.project?.id !== id) return;
        // Only server-owned values are reconciled. Later local edits remain intact.
        state.project.revision = result.revision; state.project.updated = result.updated; state.project.assets = result.assets;
        state.saved = edit; updateProjectSummary();
      } catch (error) {
        if (state.epoch === epoch && error.status === 409) conflict();
        throw error;
      } finally { if (state.epoch === epoch) { state.saving = null; updateControls(); } }
    })();
    updateControls(); await state.saving;
    if (dirty() && !state.blocked) return save();
  }
  function updateProjectSummary() {
    const p = state.project, index = state.projects.findIndex(item => item.id === p.id);
    const summary = {id:p.id, name:p.name, revision:p.revision, created:p.created, updated:p.updated};
    if (index < 0) state.projects.unshift(summary); else state.projects[index] = summary;
    renderProjects();
  }
  async function beforeSwitch() { if (state.busy) throw new Error('Wait for the current upload/import to finish.'); await save(); }
  async function loadProjects() { const list = await api(`${base}/projects`); state.projects = list.projects; state.onDemand = list.on_demand; renderProjects(); }
  function stopProjectPolling() { clearTimeout(pollTimer); pollTimer = null; state.taskEpoch++; }
  function beginProjectTransition() { stopProjectPolling(); state.loadingProject = true; }
  function currentTaskScope(scope) { return !state.loadingProject && scope.epoch === state.epoch && scope.sequence === state.taskEpoch && scope.id === state.project?.id; }
  function finishProjectTransition() {
    if (state.loadingProject) { state.loadingProject = false; if (state.project) run(() => pollTasks()); }
  }
  async function openProject(id, reload = false) {
    if (!reload) await beforeSwitch();
    const epoch = ++state.epoch; beginProjectTransition(); clearTimeout(state.timer); pause(); state.busy = true; updateControls();
    try { const project = await api(`${base}/projects/${encodeURIComponent(id)}`); if (epoch !== state.epoch) return; adopt(project); }
    finally { if (epoch === state.epoch) { state.busy = false; finishProjectTransition(); updateControls(); } }
  }
  function adopt(project) {
    stopProjectPolling(); state.loadingProject = false;
    pendingInputs.clear();
    state.project = project; state.edit = state.saved = 0; state.blocked = false; state.undo = []; state.redo = []; state.tasks = []; state.metadata = null; state.applied = new Set(); state.page = 0; state.time = 0;
    state.selected = project.segments[0]?.id || null; $('stale-banner').hidden = true; $('codec-error').hidden = true;
    history.replaceState(null, '', `/app/studio?project=${encodeURIComponent(project.id)}`); updateProjectSummary();
    const asset = source(); video.removeAttribute('src'); if (asset) video.src = asset.url; video.load();
    const music = project.assets.find(item => item.kind === 'audio'); audio.removeAttribute('src'); if (music) audio.src = music.url; audio.load();
    render(); seek(0); run(() => pollTasks(true));
  }
  async function createProject(importData) {
    await beforeSwitch(); beginProjectTransition(); state.busy = true; updateControls();
    try {
      const project = await api(`${base}/projects`, {name: importData ? 'Imported edit' : 'Untitled project', ...importData}, 'POST');
      ++state.epoch; adopt(project);
      notify(importData?.clip_id ? 'Imported rendered clip: burned-in text is part of its pixels and cannot be removed. Use the original video for clean captions.' : 'Project ready. Add your media and start editing.', importData?.clip_id ? '' : 'success');
    } finally { state.busy = false; finishProjectTransition(); updateControls(); }
  }
  function uploadFile(file, kind) {
    if (!file) return;
    return run(async () => {
      if (file.size > (kind === 'video' ? 1024 : 100) * 1024 * 1024) throw new Error(kind === 'video' ? 'Video exceeds the 1 GiB limit.' : 'Music exceeds the 100 MiB limit.');
      await beforeSwitch(); if (!state.project) throw new Error('Create a project first.');
      beginProjectTransition(); state.busy = true; pause(); updateControls(); $('upload-progress').hidden = false; $('upload-progress').value = 0; $('upload-status').textContent = 'Uploading…';
      const epoch = state.epoch;
      try {
        const result = await new Promise((resolve, reject) => {
          const xhr = new XMLHttpRequest(); xhr.open('POST', `${base}/projects/${state.project.id}/assets?kind=${kind}&filename=${encodeURIComponent(file.name)}`); xhr.withCredentials = true; xhr.setRequestHeader('Content-Type', 'application/octet-stream');
          xhr.upload.onprogress = event => { if (event.lengthComputable) { $('upload-progress').value = event.loaded / event.total * 100; $('upload-status').textContent = event.loaded === event.total ? 'Checking media and storage…' : `Uploading ${Math.round(event.loaded / event.total * 100)}%`; } };
          xhr.onload = () => { let data; try { data = JSON.parse(xhr.responseText); } catch { reject(new Error('Upload returned an unreadable response. Reload project before retrying.')); return; } if (xhr.status >= 200 && xhr.status < 300) resolve(data); else reject(new Error(data.detail || `Upload failed (${xhr.status}).`)); };
          xhr.onerror = () => reject(new Error('Upload connection lost. Reload the project to check whether the asset was received before trying again.')); xhr.onabort = () => reject(new Error('Upload stopped.')); xhr.send(file);
        });
        if (epoch !== state.epoch) return;
        ++state.epoch; adopt(result); $('upload-status').textContent = 'Media ready'; notify(kind === 'video' && !source().has_audio ? 'Silent video detected. Editing and export work; speech recognition requires audio.' : 'Upload complete. Your source is saved.', 'success');
      } finally { state.busy = false; finishProjectTransition(); $('upload-progress').hidden = true; if ($('upload-status').textContent !== 'Media ready') $('upload-status').textContent = 'Upload did not complete. Check the message above.'; $('video-upload').value = ''; $('music-upload').value = ''; updateControls(); }
    });
  }
  function renderProjects() {
    const list = $('project-list'); list.replaceChildren();
    if (!state.projects.length) list.append(element('p', 'No projects yet. Create your first edit.', 'muted'));
    for (const project of state.projects) {
      const node = button('', () => openProject(project.id), 'project-card' + (state.project?.id === project.id ? ' active' : ''));
      node.dataset.project = project.id; node.append(element('strong', project.name), element('small', new Date(project.updated * 1000).toLocaleDateString() + ' · rev ' + project.revision)); node.disabled = state.busy || !!state.saving; list.append(node);
    }
  }
  function setValue(id, value) { const node = $(id), raw = pendingInputs.get(id); value = raw ? raw.value : value; if (node.type === 'checkbox') node.checked = !!value; else node.value = value ?? ''; }
  function render() {
    renderProjects(); const p = state.project; if (!p) { updateControls(); return; }
    try { state.mapped = mappedWords(p); } catch (error) { state.mapped = []; notify(error.message, 'error'); } state.groups = groups(state.mapped);
    if (!p.segments.some(item => item.id === state.selected)) state.selected = p.segments[0]?.id || null;
    setValue('project-name', p.name);
    for (const key of ['aspect', 'fit', 'background', 'resolution']) setValue('canvas-' + key, p.canvas[key]);
    $('preview-spec').textContent = `${p.canvas.aspect} · ${p.canvas.resolution}p · ${p.canvas.fit}`;
    $('preview-empty').hidden = !!p.segments.length;
    const s = selected(); $('segment-fields').hidden = !s; $('no-segment').hidden = !!s;
    $('selected-label').textContent = s ? String(p.segments.indexOf(s) + 1).padStart(2, '0') : '';
    if (s) { setValue('segment-in', s.in); setValue('segment-out', s.out); setValue('segment-volume', s.volume); for (const key of ['x', 'y', 'w', 'h']) setValue('crop-' + key, s.crop[key]); }
    const captions = p.captions; setValue('caption-lang', captions.lang); setValue('caption-enabled', captions.enabled);
    for (const key of ['font', 'size', 'color', 'position', 'highlight', 'highlight_color']) setValue('caption-' + key.replaceAll('_', '-'), captions.style[key]);
    $('word-count').textContent = captions.words.length.toLocaleString() + ' words';
    $('caption-track').textContent = captions.words.length ? `${captions.words.length.toLocaleString()} source words · ${state.mapped.length.toLocaleString()} included${captions.enabled ? '' : ' · burn-in off'}` : 'Generate captions or add words manually'; $('caption-track').classList.toggle('has-captions', !!captions.words.length);
    renderWords(); renderOverlays();
    for (const key of ['title', 'description']) setValue('post-' + key, p.post[key]); setValue('post-hashtags', p.post.hashtags.join(' '));
    $('captions-download').href = `${base}/projects/${p.id}/captions.srt`;
    const music = p.assets.find(asset => asset.kind === 'audio'); setValue('music-enabled', !!p.music); setValue('music-volume', p.music?.volume ?? .2); $('music-label').textContent = music ? music.name : 'No music uploaded'; $('music-track').textContent = p.music ? `${music?.name} · music ${Math.round(p.music.volume * 100)}%` : 'Original audio · no music'; $('music-track').classList.toggle('has-music', !!p.music);
    const assets = $('asset-list'); assets.replaceChildren();
    for (const asset of p.assets) { const node = element('div', undefined, 'asset'); node.append(element('strong', (asset.kind === 'video' ? '▧ ' : '♫ ') + asset.name), element('small', `${fmt(asset.duration)}${asset.width ? ` · ${asset.width} × ${asset.height}` : ''}${asset.kind === 'video' && !asset.has_audio ? ' · silent' : ''}`)); assets.append(node); }
    const timeline = $('timeline'); timeline.replaceChildren(); let offset = 0; const total = duration(p.segments);
    for (const segment of p.segments) { const start = offset, length = segment.out - segment.in; const node = button('', () => { if (state.busy || state.blocked || pendingInputs.size) return; state.selected = segment.id; seek(start); render(); }, 'segment' + (segment.id === state.selected ? ' selected' : '')); node.dataset.segment = segment.id; node.style.flexBasis = (total ? length / total * 100 : 0) + '%'; node.append(element('span', `Segment ${p.segments.indexOf(segment) + 1}`), element('small', `${fmt(segment.in)} → ${fmt(segment.out)}`)); node.setAttribute('aria-pressed', String(segment.id === state.selected)); timeline.append(node); offset += length; }
    if (!p.segments.length) timeline.append(element('p', 'No segments. Add the full source to begin.', 'muted'));
    $('playhead').max = total; $('playhead').value = Math.min(state.time, total);
    const short = p.canvas.resolution, long = Math.round(short * 16 / 9 / 2) * 2; const [w, h] = p.canvas.aspect === '9:16' ? [short, long] : p.canvas.aspect === '16:9' ? [long, short] : [short, short];
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; } canvas.style.aspectRatio = `${w}/${h}`;
    renderMetadata(); renderTasks(); updateControls(); draw();
  }
  function inputControl(value, type, label, onChange, options = {}) {
    const input = document.createElement('input'); input.type = type; input.value = value; input.setAttribute('aria-label', label); for (const [key, val] of Object.entries(options)) input.setAttribute(key, val);
    const raw = pendingInputs.get(pendingKey(input)); if (raw) input.value = raw.value;
    input.addEventListener('change', () => run(() => onChange(input.value))); return input;
  }
  function renderWords() {
    const words = state.project.captions.words, pages = Math.max(1, Math.ceil(words.length / 30)); state.page = Math.min(state.page, pages - 1);
    const editor = $('word-editor'); editor.replaceChildren(); const header = element('div', undefined, 'word-head'); for (const text of ['Word', 'Start (s)', 'End (s)', '']) header.append(element('span', text)); editor.append(header);
    words.slice(state.page * 30, state.page * 30 + 30).forEach((word, index) => {
      const number = state.page * 30 + index + 1, row = element('div', undefined, 'word-row'); row.dataset.word = word.id;
      for (const [key, label] of [['w', 'Word'], ['s', 'Source start seconds'], ['e', 'Source end seconds']]) row.append(inputControl(word[key], key === 'w' ? 'text' : 'number', `${label} ${number}`, value => change(p => { p.captions.words.find(item => item.id === word.id)[key] = key === 'w' ? value : numeric(value, 0, source().duration, label); }), {'data-draft-key':`word:${word.id}:${key}`, ...(key === 'w' ? {maxlength:500} : {min:0, step:.001})}));
      const remove = button('×', () => change(p => { p.captions.words = p.captions.words.filter(item => item.id !== word.id); }), 'small'); remove.setAttribute('aria-label', 'Remove word ' + number); row.append(remove); editor.append(row);
    });
    if (!words.length) editor.append(element('p', 'No words yet. Generate captions from speech, or add a word.', 'muted'));
    $('words-page').textContent = `Page ${state.page + 1} / ${pages}`; $('words-prev').disabled = !state.page; $('words-next').disabled = state.page >= pages - 1;
  }
  function renderOverlays() {
    const editor = $('overlay-editor'); editor.replaceChildren(); $('overlay-count').textContent = state.project.overlays.length + ' / 50';
    for (const overlay of state.project.overlays) {
      const card = element('div', undefined, 'overlay-card'); card.dataset.overlay = overlay.id;
      const textLabel = element('label', 'Text'); textLabel.append(inputControl(overlay.text, 'text', 'Overlay text', value => change(p => { p.overlays.find(item => item.id === overlay.id).text = value; }), {maxlength:2000,'data-draft-key':`overlay:${overlay.id}:text`})); card.append(textLabel);
      const fields = element('div', undefined, 'fields two');
      for (const [key, title, min, max] of [['start','Output start (s)',0,duration(state.project.segments)],['end','Output end (s)',0,duration(state.project.segments)],['x','X (0–1)',0,1],['y','Y (0–1)',0,1],['size','Size (pixels)',12,200],['color','Color',0,0]]) {
        const label = element('label', title); label.append(inputControl(overlay[key], key === 'color' ? 'color' : 'number', title, value => change(p => { p.overlays.find(item => item.id === overlay.id)[key] = key === 'color' ? value : numeric(value, min, max, title); }), {'data-draft-key':`overlay:${overlay.id}:${key}`, ...(key === 'color' ? {} : {min,max,step:.01})})); fields.append(label);
      }
      card.append(fields, button('Remove overlay', () => change(p => { p.overlays = p.overlays.filter(item => item.id !== overlay.id); }))); editor.append(card);
    }
  }
  function renderMetadata() {
    const box = $('metadata-suggestions'); box.replaceChildren(); if (!state.metadata) return;
    box.append(element('h3', 'AI suggestions · review before using'), element('p', state.metadata.title), element('p', state.metadata.description), element('p', state.metadata.hashtags.join(' ')), button('Use these suggestions', () => change(p => { p.post = clone(state.metadata); })), button('Dismiss', () => { state.metadata = null; renderMetadata(); }));
  }
  function pause() { state.playing = false; video.pause(); audio.pause(); $('play').textContent = '▶'; $('play').setAttribute('aria-label', 'Play timeline'); }
  function seek(time) {
    state.time = Math.max(0, Math.min(Number(time) || 0, duration(state.project?.segments || [])));
    const position = locate(state.project?.segments || [], state.time); state.previewIndex = position?.index ?? -1; if (position && video.readyState >= 1 && Math.abs(video.currentTime - position.source) > .001) video.currentTime = position.source;
    if (audio.readyState >= 1 && audio.duration > 0) audio.currentTime = state.time % audio.duration;
    if (state.playing) { state.started = performance.now(); state.startedAt = state.time; }
    draw();
  }
  function initializeAudio() {
    if (audioContext || !(window.AudioContext || window.webkitAudioContext)) return;
    const Audio = window.AudioContext || window.webkitAudioContext; audioContext = new Audio();
    videoGain = audioContext.createGain(); musicGain = audioContext.createGain(); audioContext.createMediaElementSource(video).connect(videoGain).connect(audioContext.destination); audioContext.createMediaElementSource(audio).connect(musicGain).connect(audioContext.destination);
    video.volume = 1; audio.volume = 1; draw();
  }
  async function play() {
    if (!state.project?.segments.length) return;
    if (state.playing) { pause(); return; }
    if (video.error) throw new Error('Browser cannot decode this source. Try an H.264 MP4 or WebM for preview.');
    if (video.readyState < 1) throw new Error('Media is still loading. Wait a moment and try play again.');
    initializeAudio(); if (audioContext) await audioContext.resume();
    if (state.time >= duration(state.project.segments) - .001) seek(0);
    state.playing = true; state.started = performance.now(); state.startedAt = state.time;
    try { await video.play(); if (state.project.music && audio.src) await audio.play(); } catch (error) { pause(); throw new Error('Preview could not play: ' + error.message); }
    $('play').textContent = 'Ⅱ'; $('play').setAttribute('aria-label', 'Pause timeline');
  }
  function wrappedLines(text, maxWidth) {
    const lines = []; for (const paragraph of text.split('\n')) { let line = ''; for (const word of paragraph.split(/\s+/)) { const next = line ? line + ' ' + word : word; if (line && context.measureText(next).width > maxWidth) { lines.push(line); line = word; } else line = next; } lines.push(line); } return lines;
  }
  function drawText(text, x, y, size, color, font = 'Arial', align = 'center') {
    context.font = `bold ${size}px "${font}", sans-serif`; context.textAlign = align; context.textBaseline = 'middle'; context.lineJoin = 'round'; context.lineWidth = 4; context.strokeStyle = '#000000'; context.fillStyle = color;
    context.strokeText(text, x, y); context.fillText(text, x, y);
  }
  function draw() {
    const p = state.project; context.fillStyle = p?.canvas.background || '#000'; context.fillRect(0, 0, canvas.width, canvas.height);
    const position = locate(p?.segments || [], state.time), segment = position ? p.segments[position.index] : null;
    if (segment && video.readyState >= 2 && video.videoWidth) {
      const [sx, sy, sw, sh] = cropRect(segment.crop, video.videoWidth, video.videoHeight), scale = p.canvas.fit === 'crop' ? Math.max(canvas.width / sw, canvas.height / sh) : Math.min(canvas.width / sw, canvas.height / sh), dw = sw * scale, dh = sh * scale;
      context.drawImage(video, sx, sy, sw, sh, (canvas.width - dw) / 2, (canvas.height - dh) / 2, dw, dh);
      if (videoGain) videoGain.gain.value = segment.volume; else video.volume = Math.min(1, segment.volume);
    }
    if (p) {
      const style = p.captions.style, group = p.captions.enabled && state.groups.find(words => state.time >= words[0].s && state.time < Math.max(...words.map(word => word.e)));
      if (group) {
        const family = style.font === 'Poppins ExtraBold' ? 'Poppins' : style.font === 'Montserrat ExtraBold' ? 'Montserrat' : style.font;
        context.font = `bold ${style.size}px "${family}", sans-serif`;
        // Match the export's 36px horizontal and 60px vertical caption margins.
        const lines = []; let line = [], lineWidth = 0;
        for (const word of group) { const width = context.measureText((line.length ? ' ' : '') + word.w).width; if (line.length && lineWidth + width > canvas.width - 72) { lines.push(line); line = []; lineWidth = 0; } line.push(word); lineWidth += width; } if (line.length) lines.push(line);
        const spacing = style.size * 1.15, totalHeight = lines.length * spacing;
        const top = style.position === 'top' ? 60 : style.position === 'center' ? (canvas.height - totalHeight) / 2 : canvas.height - 60 - totalHeight;
        let highlighted = false;
        lines.forEach((words, index) => { const full = words.map(word => word.w).join(' '); let x = (canvas.width - context.measureText(full).width) / 2; words.forEach((word, i) => { const current = style.highlight && !highlighted && state.time >= word.s && state.time < word.e; if (current) highlighted = true; drawText(word.w, x, top + spacing * index + style.size / 2, style.size, current ? style.highlight_color : style.color, family, 'left'); x += context.measureText(word.w + (i < words.length - 1 ? ' ' : '')).width; }); });
      }
      for (const overlay of p.overlays) if (state.time >= overlay.start && state.time < overlay.end) { context.font = `bold ${overlay.size}px Arial`; const lines = wrappedLines(overlay.text, canvas.width - 20); lines.forEach((line, index) => drawText(line, overlay.x * canvas.width, overlay.y * canvas.height + (index - (lines.length - 1) / 2) * overlay.size * 1.15, overlay.size, overlay.color)); }
      if (musicGain) musicGain.gain.value = p.music?.volume || 0; else audio.volume = Math.min(1, p.music?.volume || 0);
    }
    $('time-readout').textContent = `${fmt(state.time)} / ${fmt(duration(p?.segments || []))}`; $('source-readout').textContent = position ? 'Source ' + fmt(position.source) : 'Source —'; $('playhead').value = state.time;
  }
  function tick(now) {
    if (state.playing && state.project) {
      if (video.readyState < 3 || video.seeking) { state.started = now; state.startedAt = state.time; }
      else {
        state.time = Math.min(duration(state.project.segments), state.startedAt + (now - state.started) / 1000);
        const position = locate(state.project.segments, state.time);
        if (position && (position.index !== state.previewIndex || Math.abs(video.currentTime - position.source) > .12)) { state.previewIndex = position.index; video.currentTime = position.source; }
        if (video.paused && state.playing) video.play().catch(() => pause());
        if (audio.readyState >= 1 && audio.duration > 0 && Math.abs(audio.currentTime - state.time % audio.duration) > .15) audio.currentTime = state.time % audio.duration;
        if (state.time >= duration(state.project.segments)) pause();
      }
      draw();
    }
    requestAnimationFrame(tick);
  }
  function renderTasks() {
    const box = $('task-list'); box.replaceChildren();
    if (!state.tasks.length) box.append(element('p', 'Your caption and export tasks appear here.', 'muted'));
    for (const task of state.tasks) {
      const card = element('div', undefined, 'task'); card.dataset.task = task.id;
      card.append(element('strong', `${task.kind === 'metadata' ? 'AI post text' : task.kind === 'captions' ? 'Speech captions' : 'MP4 export'} · ${task.status}`), element('p', `${task.stage || task.status} · revision ${task.revision}`));
      const progress = document.createElement('progress'); progress.max = 1; progress.value = Math.max(0, Math.min(1, task.progress || 0)); progress.setAttribute('aria-label', task.kind + ' progress'); card.append(progress);
      if (task.error) card.append(element('p', task.error, 'error'));
      if (active(task)) card.append(button('Cancel', () => taskAction(task.id, 'cancel')));
      if (['failed','cancelled','interrupted'].includes(task.status)) card.append(button(task.kind === 'metadata' ? 'Retry AI (may cost)' : 'Retry', () => taskAction(task.id, 'retry')));
      if (task.status === 'succeeded' && task.kind === 'export') for (const format of ['mp4', 'srt']) { const link = element('a', '↓ ' + format.toUpperCase()); link.href = `${base}/tasks/${task.id}/download?format=${format}`; card.append(link); }
      if (task.status === 'succeeded' && task.kind === 'metadata') card.append(button('Review suggestions', () => { state.metadata = clone(task.result); renderMetadata(); $('metadata-suggestions').closest('details').open = true; $('metadata-suggestions').scrollIntoView({block:'nearest'}); }));
      card.querySelectorAll('button').forEach(node => node.disabled = state.taskActions.has(task.id) || state.busy || (state.blocked && !active(task)));
      box.append(card);
    }
    updateControls();
  }
  async function processCompleted(task, initial, scope) {
    if (!currentTaskScope(scope) || task.project_id !== scope.id || task.status !== 'succeeded' || state.applied.has(task.id)) return;
    if (task.kind === 'captions' && task.result?.project_revision > state.project.revision) {
      if (dirty() || pendingInputs.size || state.saving) { conflict('Generated captions are saved on the server. Your local changes remain here. Download your draft, then reload to review captions.'); return; }
      const edit = state.edit, project = await api(`${base}/projects/${scope.id}`);
      if (!currentTaskScope(scope)) return;
      if (project.id !== scope.id) throw new Error('Caption refresh returned another project. Reload the current project before continuing.');
      if (edit !== state.edit || dirty() || pendingInputs.size || state.saving) { conflict('Captions finished while you were editing. Your draft was preserved; reload to review server captions.'); return; }
      state.project = project; render(); notify(`Captions ready: ${task.result.word_count} words. Review source times and spelling before exporting.`, 'success');
    }
    if (task.kind === 'metadata' && !initial) { state.metadata = clone(task.result); renderMetadata(); $('metadata-suggestions').closest('details').open = true; notify('AI suggestions are ready. Review them before applying to your post text.', 'success'); }
    state.applied.add(task.id);
  }
  async function pollTasks(initial = false) {
    clearTimeout(pollTimer); if (!state.project || state.loadingProject) return;
    const scope = {epoch:state.epoch, sequence:++state.taskEpoch, id:state.project.id};
    try {
      const result = await api(`${base}/projects/${scope.id}/tasks`); if (!currentTaskScope(scope)) return;
      state.tasks = result.tasks; renderTasks();
      for (const task of result.tasks) { if (!currentTaskScope(scope)) return; await processCompleted(task, initial, scope); }
    } catch (error) { if (currentTaskScope(scope)) notify('Task status unavailable: ' + error.message, 'error'); }
    finally {
      const working = state.tasks.some(active);
      if (currentTaskScope(scope) && (!state.onDemand || (working && !document.hidden))) {
        pollTimer = setTimeout(() => { if (!state.onDemand || !document.hidden) run(() => pollTasks()); }, working ? 1100 : 5000);
      }
    }
  }
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && state.onDemand && state.project) run(() => pollTasks());
  });
  async function submitTask(kind) {
    await save(); if (state.blocked || state.busy) throw new Error('Finish the pending project action first.');
    if (kind === 'captions' && state.project.captions.words.length && !confirm('Generate captions again? This replaces the saved source words after recognition succeeds.')) return;
    const paths = {captions:'captions', export:'exports', metadata:'metadata'};
    const epoch = state.epoch; state.busy = true; updateControls();
    try {
      const provider = $('caption-provider').value;
      if (kind === 'captions' && provider === 'faster-whisper') {
        const capabilities = await api('/api/processing/capabilities');
        const optional = capabilities['faster-whisper'];
        if (!optional.installed || !optional.model_ready) throw new Error(`Prepare optional recognition first: ${optional.prepare}. Install requirements-asr.txt in the server environment.`);
      }
      if (epoch !== state.epoch) return;
      const task = await api(`${base}/projects/${state.project.id}/${paths[kind]}`, kind === 'captions' ? {lang: state.project.captions.lang, asr_provider: provider} : {}, 'POST');
      if (epoch !== state.epoch) return;
      state.tasks.unshift(task); renderTasks(); notify(kind === 'export' ? `Export queued from saved revision ${task.revision}. Later edits won't change this export.` : kind === 'captions' ? 'Speech recognition queued. Editing during recognition can cause a revision conflict; wait for it to finish.' : 'AI post text queued. Suggestions will appear for review.'); run(() => pollTasks());
    } finally { if (epoch === state.epoch) { state.busy = false; updateControls(); } }
  }
  async function taskAction(id, action) {
    if (state.taskActions.has(id)) return;
    if (state.busy) throw new Error('Wait for the current upload or project action to finish.');
    state.taskActions.add(id); renderTasks(); const epoch = state.epoch;
    try {
      if (action === 'retry') await save();
      const task = await api(`${base}/tasks/${id}/${action}`, {}, 'POST'); if (epoch !== state.epoch) return;
      const index = state.tasks.findIndex(item => item.id === task.id); if (index >= 0) state.tasks[index] = task; else state.tasks.unshift(task); run(() => pollTasks());
    } finally { state.taskActions.delete(id); if (epoch === state.epoch) renderTasks(); }
  }
  function bindValue(id, setter, parser = value => value) {
    const node = $(id), text = node.tagName === 'TEXTAREA' || node.type === 'text';
    node.addEventListener(text ? 'input' : 'change', () => run(() => change(p => setter(p, parser(node.type === 'checkbox' ? node.checked : node.value)), text ? {light:true,inputNode:node} : {})));
  }
  bindValue('project-name', (p, v) => p.name = v.trim());
  for (const key of ['aspect','fit','background','resolution']) bindValue('canvas-' + key, (p, v) => p.canvas[key] = key === 'resolution' ? Number(v) : v);
  for (const key of ['in','out','volume']) bindValue('segment-' + key, (p, v) => p.segments.find(s => s.id === state.selected)[key] = numeric(v, 0, key === 'volume' ? 2 : source().duration, 'Segment ' + key));
  for (const key of ['x','y','w','h']) bindValue('crop-' + key, (p, v) => p.segments.find(s => s.id === state.selected).crop[key] = numeric(v, 0, 1, 'Crop ' + key));
  bindValue('caption-lang', (p, v) => p.captions.lang = v); bindValue('caption-enabled', (p, v) => p.captions.enabled = v);
  for (const key of ['font','size','color','position','highlight','highlight_color']) bindValue('caption-' + key.replaceAll('_','-'), (p, v) => p.captions.style[key] = key === 'size' ? numeric(v, 12, 200, 'Caption size') : v);
  for (const key of ['title','description']) bindValue('post-' + key, (p, v) => p.post[key] = v);
  bindValue('post-hashtags', (p, v) => p.post.hashtags = v.trim().split(/\s+/).filter(Boolean));
  bindValue('music-enabled', (p, v) => { const asset = p.assets.find(item => item.kind === 'audio'); if (v && !asset) throw new Error('Upload a music file first.'); p.music = v ? {asset_id:asset.id, volume:.2} : null; });
  bindValue('music-volume', (p, v) => { if (!p.music) throw new Error('Enable uploaded music first.'); p.music.volume = numeric(v, 0, 2, 'Music volume'); });
  function on(id, action) { $(id).addEventListener('click', () => run(action)); }
  on('save-button', () => save()); on('save-post', () => save()); on('new-project', () => createProject());
  on('export-button', () => submitTask('export')); on('generate-captions', () => submitTask('captions')); on('generate-metadata', () => submitTask('metadata'));
  $('video-upload').addEventListener('change', event => uploadFile(event.target.files[0], 'video')); $('music-upload').addEventListener('change', event => uploadFile(event.target.files[0], 'audio'));
  on('play', play); on('jump-start', () => { pause(); seek(0); }); $('playhead').addEventListener('input', event => { pause(); seek(event.target.value); });
  on('split-segment', () => change(p => { const s = p.segments.find(item => item.id === state.selected), index = p.segments.indexOf(s), position = locate(p.segments, state.time); if (position?.index !== index || position.source <= s.in + .000001 || position.source >= s.out - .000001) throw new Error('Move the playhead inside the selected segment before splitting.'); const tail = {...clone(s), id:uid('seg'), in:position.source}; s.out = position.source; p.segments.splice(index + 1, 0, tail); state.selected = tail.id; }));
  on('remove-segment', () => change(p => { p.segments = p.segments.filter(item => item.id !== state.selected); }));
  for (const [id, direction] of [['move-left',-1],['move-right',1]]) on(id, () => change(p => { const index = p.segments.findIndex(s => s.id === state.selected), target = index + direction; if (target >= 0 && target < p.segments.length) [p.segments[index],p.segments[target]] = [p.segments[target],p.segments[index]]; }));
  on('restore-segment', () => change(p => { const s = p.segments.find(item => item.id === state.selected); s.in = 0; s.out = source().duration; s.crop = {x:0,y:0,w:1,h:1}; }));
  on('add-source-segment', () => change(p => { const s = {id:uid('seg'),asset_id:source().id,in:0,out:source().duration,crop:{x:0,y:0,w:1,h:1},volume:1}; p.segments.push(s); state.selected = s.id; }));
  on('add-word', () => change(p => { const a = source(), position = locate(p.segments, state.time), s = Math.min(position?.source || 0, Math.max(0,a.duration - .1)); p.captions.words.push({id:uid('word'),asset_id:a.id,w:'Word',s,e:Math.min(a.duration,s + .5)}); state.page = Math.floor((p.captions.words.length - 1) / 30); }));
  on('words-prev', () => { state.page--; renderWords(); }); on('words-next', () => { state.page++; renderWords(); });
  on('add-overlay', () => change(p => { const total = duration(p.segments), start = Math.min(state.time, Math.max(0,total - .1)); p.overlays.push({id:uid('text'),text:'Your text',start,end:Math.min(total,start + 3),x:.5,y:.2,size:48,color:'#ffffff'}); }));
  function undo(redo = false) { if (state.busy || state.blocked || !state.project) return; const from = redo ? state.redo : state.undo, to = redo ? state.undo : state.redo; if (!from.length) return; pause(); to.push(editable(state.project)); const draft = from.pop(); Object.assign(state.project, clone(draft)); state.edit++; state.metadata = null; state.time = Math.min(state.time,duration(state.project.segments)); render(); seek(state.time); scheduleSave(); }
  on('undo', () => undo()); on('redo', () => undo(true));
  on('reload-project', async () => { if ((dirty() || state.blocked) && !confirm('Reload server version and discard this local draft? Download your draft first if you need to keep it.')) return; if (state.saving) await state.saving.catch(() => {}); await openProject(state.project.id, true); notify('Server version loaded.'); });
  on('download-draft', () => {
    if (!state.project) return;
    const backup = {editable_draft:editable(state.project), revision:state.project.revision, uncommitted_inputs:[...pendingInputs.values()]};
    const url = URL.createObjectURL(new Blob([JSON.stringify(backup,null,2)],{type:'application/json'})), link = element('a'); link.href = url; link.download = `peakcutpro-draft-${state.project.id}.json`; link.click(); setTimeout(() => URL.revokeObjectURL(url),1000);
  });
  for (const key of ['title','description']) on('copy-' + key, async () => { await navigator.clipboard.writeText($('post-' + key).value); notify(`${key === 'title' ? 'Title' : 'Description'} copied.`, 'success'); });
  $('captions-download').addEventListener('click', event => { if (dirty() || pendingInputs.size || state.blocked || state.busy || !state.project) { event.preventDefault(); notify('Save the current draft before downloading its captions.'); } });
  video.addEventListener('loadedmetadata', () => seek(state.time)); video.addEventListener('seeked', draw); video.addEventListener('loadeddata', draw); video.addEventListener('error', () => { if (!source()) return; pause(); $('codec-error').hidden = false; }); video.addEventListener('ended', () => { if (state.playing && state.time < duration(state.project?.segments || []) - .1) video.play().catch(() => pause()); });
  // Numeric/word fields allow incomplete typing until change/blur; never call that state saved.
  document.addEventListener('input', event => { if (event.target.matches('#properties input:not([type=file]),#properties textarea,#project-name')) { trackPending(event.target); updateControls(); } }, true);
  document.addEventListener('change', event => { if (!state.blocked) pendingInputs.delete(pendingKey(event.target)); updateControls(); }, true);
  window.addEventListener('beforeunload', event => { if (dirty() || pendingInputs.size || state.saving || state.busy) { event.preventDefault(); event.returnValue = ''; } });
  document.addEventListener('keydown', event => { if (event.target.matches('input,textarea,select,[contenteditable]')) return; if (event.code === 'Space') { event.preventDefault(); run(play); } if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'z') { event.preventDefault(); undo(event.shiftKey); } });
  let clipJob = null, watchingClips = false;
  async function generateClips() {
    if (watchingClips) return;
    const url = $('clip-source-url').value.trim(), asset = source();
    if (!$('clip-authorized').checked) throw new Error('Confirm that you have permission to process the video.');
    if (!url && !asset) throw new Error('Upload a video to this project or enter a video link.');
    clipJob = null;
    const provider = $('clip-provider').value;
    const lang = $('clip-language').value;
    if (provider === 'legacy' && !['en', 'ar'].includes(lang)) throw new Error('Choose the multilingual speech provider for this language.');
    const body = {authorized:true, options:{content_profile:$('clip-profile').value, asr_provider:provider, lang},
      ...(url ? {url} : {project_id:state.project.id, asset_id:asset.id})};
    const button = $('generate-clips'), panel = $('generated-clips');
    watchingClips = true; button.disabled = true;
    panel.textContent = 'Submitting video…';
    try {
      clipJob = await api('/api/studio/clip-jobs', body, 'POST');
      $('cancel-clip-job').hidden = false;
      while (!['done', 'error', 'cancelled'].includes(clipJob.status)) {
        panel.textContent = `${clipJob.stage || clipJob.status} · ${Math.round((clipJob.progress || 0) * 100)}%`;
        await new Promise(resolve => setTimeout(resolve, 2500));
        clipJob = await api(`/api/jobs/${encodeURIComponent(clipJob.id)}`);
      }
      panel.textContent = clipJob.error || clipJob.stage || clipJob.status;
      for (const clip of clipJob.clips || []) {
        if (clip.status !== 'done') continue;
        const line = element('p'), link = element('a');
        link.href = `/app/studio?job=${encodeURIComponent(clipJob.id)}&clip=${encodeURIComponent(clip.id)}`;
        link.textContent = `Edit ${clip.title || 'clip'} · ${clip.score}/100`;
        line.append(link);
        if (clip.reason) line.append(document.createTextNode(` — ${clip.reason}`));
        panel.append(line);
      }
    } catch (error) {
      panel.textContent = error.message;
      if (clipJob?.id) {
        const link = element('a');
        link.href = '/app/videos';
        link.textContent = 'Open All videos to check this job.';
        panel.append(' ', link);
      }
    } finally {
      watchingClips = false; button.disabled = false; $('cancel-clip-job').hidden = true;
    }
  }
  on('generate-clips', generateClips);
  on('cancel-clip-job', () => clipJob?.id && api(`/api/jobs/${encodeURIComponent(clipJob.id)}/cancel`, {}, 'POST'));
  async function start() {
    api('/api/processing/capabilities').then(capabilities => {
      for (const profile of capabilities.profiles || []) {
        const option = element('option');
        option.value = profile.id; option.textContent = profile.label;
        $('clip-profile').append(option);
      }
    }).catch(() => {});
    await loadProjects();
    const query = new URLSearchParams(location.search);
    if (query.get('project')) await openProject(query.get('project'));
    else if (query.get('job')) await createProject({job_id:query.get('job'), ...(query.get('clip') ? {clip_id:query.get('clip')} : {})});
    else { render(); notify('Create a project to upload a video, or resume a saved edit.'); }
  }
  requestAnimationFrame(tick); run(start);
})();
