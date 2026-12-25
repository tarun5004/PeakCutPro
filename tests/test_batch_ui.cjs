const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

test('dragging two ranges and one handle submits exact timestamps in one batch', async () => {
  const node = (values = {}) => ({textContent: '', isConnected: true, ...values});
  const selectors = new Map();
  const add = (selector, values) => selectors.set(selector, node(values));
  add('#formdlg', {open:false, showModal() { this.open = true; }, close() { this.open = false; }, addEventListener() {}});
  add('form', {elements:{window:node({value:0}), zoom:node({value:0}), aspect:node({value:'16:9'}),
    lang:node({value:'en'}), captions:node({checked:true})}});
  add('.batch-track', {getBoundingClientRect:() => ({left:0, width:300}), setPointerCapture() {}});
  add('video', {paused:true, readyState:0, pause() {}});
  for (const selector of ['[data-batch-status]', 'button[type=submit]', '[data-time]', '[data-left]', '[data-right]', '.batch-list'])
    add(selector);
  let body;
  const context = vm.createContext({
    $: selector => selectors.get(selector), esc: String, fmtLen: String, speechLangs: () => ({en:{label:'English'}}),
    crypto: {randomUUID:() => 'abcdabcd-abcd-abcd-abcd-abcdabcdabcd'}, encodeURIComponent, clearTimeout() {},
    setTimeout() {}, send: async (url, payload) => { assert.equal(url, '/api/jobs/fixture-job/batch'); body = payload; },
    tick: async () => {}, toast() {}
  });
  const js = fs.readFileSync(path.join(__dirname, '../web/batch.js'), 'utf8');
  vm.runInContext(js + "\nopenBatchEditor({id:'fixture-job', duration:10800, title:'Fixture', source:{}, batch_audio:true});", context);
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
});
