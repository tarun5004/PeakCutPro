// Deterministic state/DOM lifecycle checks. This harness does not claim native browser/media coverage.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {test} = require('node:test');
const root = path.resolve(__dirname, '..');
const core = require(path.join(root, 'web/studio.js'));
const script = fs.readFileSync(path.join(root, 'web/studio.js'), 'utf8');
const html = fs.readFileSync(path.join(root, 'web/studio.html'), 'utf8');
const deferred = () => { let resolve; const promise = new Promise(done => resolve = done); return {promise,resolve}; };
const settle = async () => { for (let i = 0; i < 12; i++) await Promise.resolve(); };
const copy = value => JSON.parse(JSON.stringify(value));
function project(id, revision = 0) {
  return {id,revision,name:id,created:1,updated:1,assets:[{id:'video',kind:'video',name:id+'.mp4',duration:5,width:640,height:360,has_audio:true,url:'/media/'+id}],canvas:{aspect:'9:16',fit:'contain',resolution:720,background:'#000000'},segments:[{id:'one',asset_id:'video',in:0,out:2,crop:{x:0,y:0,w:1,h:1},volume:1},{id:'two',asset_id:'video',in:3,out:4,crop:{x:0,y:0,w:1,h:1},volume:1}],captions:{enabled:true,lang:'en',style:{font:'Arial',size:48,color:'#ffffff',position:'bottom',highlight:false,highlight_color:'#a5b4fc'},words:[{id:'word1',asset_id:'video',w:'saved',s:0,e:1}]},overlays:[],music:null,post:{title:'',description:'',hashtags:[]}};
}
function harness() {
  const nodes = [], ids = new Map(), documentEvents = new Map(), timers = new Map(), requests = [], blobs = [];
  let timerId = 0, url = '';
  class Node {
    constructor(tag='div') { this.tagName=tag.toUpperCase();this.children=[];this.attributes={};this.events=new Map();this.dataset={};this.style={};this.value='';this.type='';this.id='';this.className='';this.isConnected=false;this.readyState=0;nodes.push(this); }
    setAttribute(key,value) { this.attributes[key]=String(value);if(key==='type')this.type=String(value);if(key.startsWith('data-'))this.dataset[key.slice(5).replace(/-([a-z])/g,(_,c)=>c.toUpperCase())]=String(value); }
    getAttribute(key) { return this.attributes[key] ?? null; }
    removeAttribute(key) { delete this.attributes[key];if(key==='src')this.src=''; }
    connect(value) { this.isConnected=value;for(const child of this.children)child.connect(value); }
    append(...children) { for(const child of children){child.parent=this;child.connect(this.isConnected);this.children.push(child);} }
    replaceChildren(...children) { for(const child of this.children)child.connect(false);this.children=[];this.append(...children); }
    addEventListener(event,callback) { if(!this.events.has(event))this.events.set(event,[]);this.events.get(event).push(callback); }
    matches(selector) { if(selector==='button')return this.tagName==='BUTTON';if(selector==='.project-card')return this.className.split(' ').includes('project-card');if(selector==='.task[data-task]')return this.className==='task'&&!!this.dataset.task;return false; }
    querySelectorAll(selector) { return this.children.flatMap(child=>[...(child.matches(selector)?[child]:[]),...child.querySelectorAll(selector)]); }
    closest() { return {open:false}; }
    scrollIntoView() {}
    pause() { this.paused=true; }
    play() { this.paused=false;return Promise.resolve(); }
    load() {}
    click() { if(!this.disabled)for(const callback of this.events.get('click')||[])callback({target:this}); }
    get classList() { return {toggle:(name,on)=>{const set=new Set(this.className.split(' ').filter(Boolean));on?set.add(name):set.delete(name);this.className=[...set].join(' ');}}; }
    getContext() { return new Proxy({measureText:text=>({width:String(text).length*10})},{get:(object,key)=>object[key]||(()=>{})}); }
  }
  for(const match of html.matchAll(/<([a-z]+)\b[^>]*\bid="([^"]+)"[^>]*>/g)) { const node=new Node(match[1]);node.id=match[2];node.isConnected=true;const type=match[0].match(/\btype="([^"]+)"/);node.type=type?.[1]||'text';ids.set(node.id,node); }
  const document = {getElementById:id=>ids.get(id),createElement:tag=>new Node(tag),querySelectorAll:selector=>nodes.filter(node=>node.isConnected&&node.matches(selector)),addEventListener:(event,callback,capture)=>{if(!documentEvents.has(event))documentEvents.set(event,[]);documentEvents.get(event).push({callback,capture});}};
  const context = vm.createContext({console,document,window:{addEventListener(){}},history:{replaceState:(_,__,next)=>url=next},location:{search:''},URLSearchParams,Blob,URL:{createObjectURL:blob=>{blobs.push(blob);return 'blob:test';},revokeObjectURL(){}},performance:{now:()=>0},requestAnimationFrame(){},setTimeout:callback=>{timers.set(++timerId,callback);return timerId;},clearTimeout:id=>timers.delete(id),confirm:()=>true,fetch:async(url,options)=>{const wait=deferred();requests.push({url,options,...wait});return wait.promise;}});
  const bootstrap='requestAnimationFrame(tick); run(start);';
  assert.ok(script.includes(bootstrap),'test harness replaces only bootstrap scheduling');
  vm.runInContext(script.replace(bootstrap,'globalThis.editor = {state,pendingInputs,adopt,openProject,pollTasks,processCompleted,render,renderWords,updateControls,conflict};'),context);
  const editor=context.editor;
  function respond(request,data) { request.resolve({ok:true,status:200,json:async()=>copy(data)}); }
  async function adopt(value) { editor.adopt(copy(value));await settle();for(const request of requests.splice(0))respond(request,{tasks:[]});await settle(); }
  // Use the actual node identity; capture listener's selector is the only DOM lookup stubbed here.
  function pending(node,value) { node.value=value;const matches=node.matches.bind(node);node.matches=selector=>selector.startsWith('#properties input')||matches(selector);for(const {callback}of documentEvents.get('input')||[])callback({target:node}); }
  function findWord() { return ids.get('word-editor').children.find(node=>node.dataset.word==='word1').children[0]; }
  async function backup() { ids.get('download-draft').click();await settle();return JSON.parse(await blobs.at(-1).text()); }
  return {editor,ids,requests,timers,respond,adopt,pending,findWord,backup,url:()=>url};
}
test('core mapping, schema projection, caption groups and crop geometry',()=>{
  const segments=[{id:'a',asset_id:'v',in:3,out:5},{id:'b',asset_id:'v',in:8,out:9}];
  assert.deepEqual(core.locate(segments,2.25),{index:1,source:8.25,start:2});assert.equal(core.duration(segments),3);
  assert.deepEqual(core.mappedWords({segments,captions:{words:[{asset_id:'v',w:'cut',s:4.5,e:5.5},{asset_id:'v',w:'next',s:8,e:8.5}]}}),[{w:'cut',s:1.5,e:2},{w:'next',s:2,e:2.5}]);
  assert.deepEqual(Object.keys(core.editable(project('A'))).sort(),['canvas','captions','music','name','overlays','post','segments']);
  assert.equal(core.groups([{w:'a',s:0,e:.2},{w:'b',s:1,e:1.2}]).length,2);assert.deepEqual(core.cropRect({x:.25,y:0,w:.5,h:1},1920,1080),[480,0,960,1080]);
});
test('a timer firing while B loads cannot start an A caption refresh or misalign URL/media/project',async()=>{
  const h=harness();await h.adopt(project('A'));
  const opening=h.editor.openProject('B');await settle();
  const b=h.requests.find(request=>request.url.endsWith('/B'));
  assert.ok(b,'B project fetch is pending');
  const polling=h.editor.pollTasks();await settle();
  const oldTasks=h.requests.find(request=>request.url.endsWith('/A/tasks'));
  if(oldTasks)h.respond(oldTasks,{tasks:[{id:'captionA',project_id:'A',kind:'captions',status:'succeeded',result:{project_revision:1,word_count:1}}]});await settle();
  const lateA=h.requests.find(request=>request.url.endsWith('/A'));
  h.respond(b,project('B',7));await opening;await settle();
  if(lateA)h.respond(lateA,project('A',1));await polling;await settle();
  assert.equal(h.editor.state.project.id,'B');assert.equal(h.url(),'/app/studio?project=B');assert.equal(h.ids.get('source-video').src,'/media/B');
  assert.equal(oldTasks,undefined,'no old-project poll is admitted during a project transition');
});
test('caption GET started before switching is ignored after B adoption, including stale conflicts',async()=>{
  const h=harness();await h.adopt(project('A'));
  const polling=h.editor.pollTasks();await settle();h.respond(h.requests.at(-1),{tasks:[{id:'captionA',project_id:'A',kind:'captions',status:'succeeded',result:{project_revision:1,word_count:1}}]});await settle();
  const lateA=h.requests.find(request=>request.url.endsWith('/A'));assert.ok(lateA);
  const opening=h.editor.openProject('B');await settle();h.respond(h.requests.find(request=>request.url.endsWith('/B')),project('B',7));await opening;
  h.editor.state.edit=1;h.pending(h.ids.get('segment-in'),'0.125');h.respond(lateA,project('A',1));await polling;await settle();
  assert.equal(h.editor.state.project.id,'B');assert.equal(h.editor.state.blocked,false,'an obsolete completion must not conflict with B edits');assert.equal(h.url(),'/app/studio?project=B');assert.equal(h.ids.get('source-video').src,'/media/B');
});
test('conflict backup preserves raw word and numeric edits after attempted selection and forced render',async()=>{
  const h=harness();await h.adopt(project('A'));
  const word=h.findWord();h.pending(word,'unfinished word draft');h.pending(h.ids.get('segment-in'),'0.333');
  const polling=h.editor.pollTasks();await settle();h.respond(h.requests.at(-1),{tasks:[{id:'captionConflict',project_id:'A',kind:'captions',status:'succeeded',result:{project_revision:1,word_count:1}}]});await polling;
  assert.equal(h.editor.state.blocked,true,'caption completion preserves unblurred fields through the actual conflict path');const selected=h.editor.state.selected;
  const second=h.ids.get('timeline').children[1];for(const click of second.events.get('click')||[])click({target:second});await settle();
  // Snapshot durability must not depend on retaining a particular DOM row or input value.
  h.editor.render();word.connect(false);h.ids.get('segment-in').value='0';
  const backup=await h.backup(), values=backup.uncommitted_inputs.map(item=>item.value);
  assert.equal(h.editor.state.selected,selected,'blocked selection callback is guarded');assert.ok(values.includes('unfinished word draft'));assert.ok(values.includes('0.333'));assert.equal(backup.editable_draft.captions.words[0].w,'saved','raw word remains separate from the validated draft');
});
test('raw backup snapshots survive DOM replacement and static numeric value reconciliation',async()=>{
  const h=harness();await h.adopt(project('A'));
  const word=h.findWord();h.pending(word,'raw word before render');h.pending(h.ids.get('segment-in'),'0.625');h.editor.conflict();
  h.editor.render();assert.equal(word.isConnected,false,'the original word node really was replaced');assert.equal(h.findWord().value,'raw word before render');assert.equal(h.ids.get('segment-in').value,'0.625');h.ids.get('segment-in').value='0';
  const backup=await h.backup();assert.deepEqual(backup.uncommitted_inputs.map(item=>item.value),['raw word before render','0.625']);
});
test('newer same-project poll invalidates an already awaiting caption GET',async()=>{
  const h=harness();await h.adopt(project('A'));
  const oldPoll=h.editor.pollTasks();await settle();h.respond(h.requests.at(-1),{tasks:[{id:'oldCaption',project_id:'A',kind:'captions',status:'succeeded',result:{project_revision:1,word_count:1}}]});await settle();
  const late=h.requests.find(request=>request.url.endsWith('/A'));assert.ok(late);
  const newPoll=h.editor.pollTasks();await settle();h.respond(h.requests.at(-1),{tasks:[]});await newPoll;
  h.editor.state.project.revision=9;h.respond(late,project('A',1));await oldPoll;
  assert.equal(h.editor.state.project.revision,9,'obsolete generation cannot roll back the current saved revision');
});
test('timeline selection is enabled after loading and disabled during conflict or pending input',async()=>{
  const h=harness();await h.adopt(project('A'));
  const opening=h.editor.openProject('B');await settle();h.respond(h.requests.find(request=>request.url.endsWith('/B')),project('B'));await opening;
  assert.ok(h.ids.get('timeline').children.every(node=>!node.disabled),'loaded timeline is usable once busy clears');
  h.pending(h.ids.get('segment-in'),'0.25');h.editor.updateControls();assert.ok(h.ids.get('timeline').children.every(node=>node.disabled),'pending source input cannot be overwritten by selection');
  h.editor.conflict();assert.ok(h.ids.get('timeline').children.every(node=>node.disabled),'conflict disables timeline selection');
});
