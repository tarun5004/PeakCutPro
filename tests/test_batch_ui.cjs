const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

async function exerciseTimeline(linked) {
  const node = (values = {}) => ({textContent: '', isConnected: true, style: {}, ...values});
  const selectors = new Map();
  const add = (selector, values) => selectors.set(selector, node(values));
  let close;
  add('#formdlg', {open:false, showModal() { this.open = true; }, close() { this.open = false; close(); },
    addEventListener(event, listener) { if (event === 'close') close = listener; }});
  add('form', {elements:{window:node({value:0}), zoom:node({value:0}), aspect:node({value:'16:9'}),
    lang:node({value:'en'}), captions:node({checked:true}), authorized:node({checked:true})}});
  add('.batch-track', {getBoundingClientRect:() => ({left:0, width:300}), setPointerCapture() {}});
  if (linked) add('iframe', {});
  else add('video', {paused:true, readyState:0, pause() {}});
  for (const selector of ['[data-batch-status]', 'button[type=submit]', '[data-time]', '[data-player-time]',
    '[data-mark="in"]', '[data-mark="out"]', '.batch-playhead', '.batch-range-layer',
    '[data-left]', '[data-right]', '[data-quarter]', '[data-mid]', '[data-three-quarter]', '.batch-list'])
    add(selector);
  let body, seconds = 42.3, poll, destroyed = false, cleared = false, seek;
  class Player {
    constructor(frame, {events}) { queueMicrotask(() => events.onReady({target:this})); }
    getCurrentTime() { return seconds; }
    seekTo(at) { seek = at; }
    playVideo() {}
    destroy() { destroyed = true; }
  }
  const context = vm.createContext({
    $: selector => selectors.get(selector), esc: String, fmtLen: String, speechLangs: () => ({en:{label:'English'}}),
    crypto: {randomUUID:() => 'abcdabcd-abcd-abcd-abcd-abcdabcdabcd'}, encodeURIComponent, clearTimeout() {},
    URLSearchParams, setTimeout() {}, api: async () => ({frames: []}),
    location:{origin:'http://127.0.0.1:8765'}, window:{YT:{Player}}, document:{hidden:false},
    setInterval(callback) { poll = callback; return 7; }, clearInterval(id) { if (id === 7) cleared = true; },
    send: async (url, payload) => { assert.equal(url, '/api/jobs/fixture-job/batch'); body = payload; },
    tick: async () => {}, toast() {}
  });
  const js = fs.readFileSync(path.join(__dirname, '../web/batch.js'), 'utf8');
  const source = linked ? {type: 'url', batch_source:true, url:'https://www.youtube.com/watch?v=abcdefghijk'} : {type:'file'};
  const job = {id:'fixture-job', duration:10800, title:'Fixture', source, batch_audio:true,
    batch_video_id: linked ? 'abcdefghijk' : null};
  vm.runInContext(js + "\nopenBatchEditor(" + JSON.stringify(job) + ");", context);
  await new Promise(resolve => setImmediate(resolve));
  if (linked) {
    assert.match(selectors.get('#formdlg').innerHTML, /youtube-nocookie\.com\/embed\/abcdefghijk/);
    assert.match(selectors.get('#formdlg').innerHTML, /enablejsapi=1&origin=http%3A%2F%2F127\.0\.0\.1%3A8765/);
    assert.doesNotMatch(selectors.get('#formdlg').innerHTML, /<input name="start"/);
  }
  const track = selectors.get('.batch-track'), form = selectors.get('form');
  const at = (x, dataset = {}) => ({clientX:x, pointerId:1, pointerType:'mouse', button:0, target:{dataset}});
  track.onpointerdown(at(200));
  track.onpointerup(at(230));
  track.onpointerdown(at(251));
  track.onpointerup(at(281));
  track.onpointerdown(at(230, {edge:'end', index:'0'}));
  track.onpointerup(at(232));
  const expected = [{start:7200, end:8352}, {start:9036, end:10116}];
  if (linked) {
    assert.equal(selectors.get('[data-mark="in"]').textContent, 'Set start at video time');
    const click = (dataset, attribute = '') => form.onclick({target:{closest:() => ({
      dataset, hasAttribute:name => name === attribute
    })}});
    click({mark:'in'});
    seconds = 49.8;
    poll();
    assert.match(selectors.get('[data-player-time]').textContent, /49\.8/);
    assert.equal(selectors.get('.batch-playhead').hidden, false);
    click({mark:'out'});
    expected.push({start:42.3, end:49.8});
    click({}, 'data-preview-time');
    assert.equal(seek, 8352);
  }
  await form.onsubmit({preventDefault() {}});
  assert.deepEqual(JSON.parse(JSON.stringify(body.ranges)), expected);
  assert.equal(body.captions, true);
  assert.equal(body.authorized, linked ? true : undefined);
  if (linked) assert.ok(destroyed && cleared, 'closing Batch Studio releases the embedded player and timer');
}

test('local timeline submits exact timestamps in one batch', () => exerciseTimeline(false));
test('linked timeline takes playback timestamps and preserves dragged selections', () => exerciseTimeline(true));
