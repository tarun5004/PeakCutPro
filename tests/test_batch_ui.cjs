const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

async function exerciseTimeline(linked) {
  const node = (values = {}) => ({textContent: '', isConnected: true, ...values});
  const selectors = new Map();
  const add = (selector, values) => selectors.set(selector, node(values));
  add('#formdlg', {open:false, showModal() { this.open = true; }, close() { this.open = false; }, addEventListener() {}});
  add('form', {elements:{window:node({value:0}), zoom:node({value:0}), aspect:node({value:'16:9'}),
    lang:node({value:'en'}), captions:node({checked:true}), authorized:node({checked:true})}});
  add('.batch-track', {getBoundingClientRect:() => ({left:0, width:300}), setPointerCapture() {}});
  if (linked) add('iframe', {});
  else add('video', {paused:true, readyState:0, pause() {}});
  for (const selector of ['[data-batch-status]', 'button[type=submit]', '[data-time]', '[data-left]', '[data-right]',
    '[data-quarter]', '[data-mid]', '[data-three-quarter]', '.batch-list'])
    add(selector);
  let body;
  const context = vm.createContext({
    $: selector => selectors.get(selector), esc: String, fmtLen: String, speechLangs: () => ({en:{label:'English'}}),
    crypto: {randomUUID:() => 'abcdabcd-abcd-abcd-abcd-abcdabcdabcd'}, encodeURIComponent, clearTimeout() {},
    URLSearchParams, setTimeout() {}, api: async () => ({frames: []}),
    send: async (url, payload) => { assert.equal(url, '/api/jobs/fixture-job/batch'); body = payload; },
    tick: async () => {}, toast() {}
  });
  const js = fs.readFileSync(path.join(__dirname, '../web/batch.js'), 'utf8');
  const source = linked ? {type: 'url', batch_source:true, url:'https://www.youtube.com/watch?v=abcdefghijk'} : {type:'file'};
  const job = {id:'fixture-job', duration:10800, title:'Fixture', source, batch_audio:true,
    batch_video_id: linked ? 'abcdefghijk' : null};
  vm.runInContext(js + "\nopenBatchEditor(" + JSON.stringify(job) + ");", context);
  if (linked) {
    assert.match(selectors.get('#formdlg').innerHTML, /youtube-nocookie\.com\/embed\/abcdefghijk/);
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
  await form.onsubmit({preventDefault() {}});
  assert.deepEqual(JSON.parse(JSON.stringify(body.ranges)), [{start:7200, end:8352}, {start:9036, end:10116}]);
  assert.equal(body.captions, true);
  assert.equal(body.authorized, linked ? true : undefined);
}

test('local timeline submits exact timestamps in one batch', () => exerciseTimeline(false));
test('linked timeline opens the embedded video and submits multiple cuts without typing', () => exerciseTimeline(true));
