const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

(async () => {
  const elements = new Map(), timers = new Map(), requests = [], pending = [];
  let timerId = 0;
  const el = () => ({value:'', hidden:false, textContent:'', children:[], dataset:{}, classList:{add(){},remove(){}},
    listeners:{}, addEventListener(name,fn){this.listeners[name]=fn;}, setAttribute(){}, removeAttribute(){},
    replaceChildren(...children){this.children=children;}, append(...children){this.children.push(...children);}, add(){}, close(){}});
  const document = {querySelector(s){if (!elements.has(s)) elements.set(s,el());return elements.get(s);},
    querySelectorAll(){return [];},createElement:el,addEventListener(){}};
  const context = {document, console, URL, URLSearchParams, AbortController, Intl, Option:class {},
    location:{hash:''}, window:{addEventListener(){},dispatchEvent(){}},
    setTimeout(fn,delay){const id=++timerId;timers.set(id,{fn,delay});return id;},clearTimeout(id){timers.delete(id);},
    fetch(path, options){requests.push({path,options});return new Promise(resolve=>pending.push(resolve));}};
  let source=fs.readFileSync('src/app.js','utf8').replace(/^import .*;\s*$/gm,'');
  source='let sessionUser = null; globalThis.signIn = () => { sessionUser = {id:1}; };\n'+source;
  context.filterRecords=()=>[];
  await vm.runInNewContext(`(async()=>{${source}\n})()`,context);
  context.signIn();
  const input=document.querySelector('#batch-search');
  input.value='ar'; input.listeners.input({isComposing:false});
  input.value='arj jee'; input.listeners.input({isComposing:false});
  assert.equal(requests.length,0);
  assert.equal(timers.size,1);
  let timer=[...timers.values()][0]; assert.equal(timer.delay,350); timers.clear(); timer.fn();
  assert.equal(requests.length,1);
  assert.match(requests[0].path,/q=arj\+jee&offset=0/);
  input.value='neet'; input.listeners.input({isComposing:false});
  assert.equal(requests[0].options.signal.aborted,true);
  timer=[...timers.values()][0]; timers.clear(); timer.fn();
  assert.equal(requests.length,2);
  const response = data => ({ok:true,status:200,json:async()=>data});
  pending[1](response({items:[],total:0}));
  await new Promise(resolve=>setImmediate(resolve));
  const newest=document.querySelector('#batch-status').textContent;
  pending[0](response({items:[],total:9}));
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(document.querySelector('#batch-status').textContent,newest);
  assert.equal(requests.filter(r=>r.path.startsWith('/api/catalog/status')).length,0);
  console.log('Live batch search debounce, cancellation and stale response checks passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
