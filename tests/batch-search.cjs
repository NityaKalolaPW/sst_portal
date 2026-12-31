const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

(async () => {
  const elements = new Map(), timers = new Map(), requests = [], pending = [], windowEvents = {};
  let timerId = 0;
  const documentEvents = {};
  let focused;
  const el = tag => ({tag,value:'', hidden:false, textContent:'', children:[], dataset:{}, classList:{add(){},remove(){}},
    listeners:{}, addEventListener(name,fn){this.listeners[name]=fn;}, setAttribute(){}, removeAttribute(){},
    replaceChildren(...children){this.children=children;}, append(...children){this.children.push(...children);}, add(){}, close(){}, focus(){focused=this;}});
  const document = {querySelector(s){if (!elements.has(s)) elements.set(s,el());return elements.get(s);},
    querySelectorAll(){return [];},createElement:el,addEventListener(name,fn){documentEvents[name]=fn;}};
  const context = {document, console, URL, URLSearchParams, AbortController, Intl, Option:class {},
    location:{hash:''}, window:{addEventListener(name,fn){windowEvents[name]=fn;},dispatchEvent(){}},
    setTimeout(fn,delay){const id=++timerId;timers.set(id,{fn,delay});return id;},clearTimeout(id){timers.delete(id);},
    fetch(path, options){requests.push({path,options});return new Promise(resolve=>pending.push(resolve));}};
  Object.assign(context, await import('../src/batch-display.mjs'));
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
  input.value='batch'; input.listeners.input({isComposing:false});
  timer=[...timers.values()][0]; timers.clear(); timer.fn();
  pending[2](response({items:[{batchId:'a'.repeat(24),name:'Synthetic batch',fee:{total:100},exam:[],categories:[]}],total:1}));
  await new Promise(resolve=>setImmediate(resolve));
  const article=document.querySelector('#batch-results').children[0];
  const details=article.children.find(child=>child.className==='batch-plan-details');
  details.open=true;
  const interrupted = details.listeners.toggle();
  details.open=false;
  details.listeners.toggle();
  assert.equal(requests[3].options.signal.aborted,true);
  details.open=true;
  const loading=details.listeners.toggle();
  pending[3](response({}));
  await interrupted;
  pending[4](response({detailSnapshot:{status:'ok',data:{},sections:{subjects:[{name:'Physics',teachers:[{name:'Asha',subject:'Physics'}],schedules:[]}]}},
    freeContentSnapshot:{status:'ok',items:[{title:'Sample demo'}]},planSnapshot:{status:'ok',plans:[{title:'Regular',total:1499,price:3000,priceAfterDiscount:0,tableItems:{Notes:true}}]}}));
  await loading;
  const content=details.children[1];
  assert.deepEqual(content.children.map(child=>child.children[0].textContent),['Features','About','Schedule','Teachers','Free Content','More Details']);
  const features=content.children[0].children[1];
  const plan=features.children.find(child=>child.className==='batch-plan');
  assert.equal(plan.children.some(child=>child.className==='batch-warning'),false);
  assert.match(content.children[3].children[1].children[0].textContent,/Asha/);
  assert.match(content.children[4].children[1].children[0].children[0].textContent,/Sample demo/);
  assert.equal(content.children[1].children[1].children[0].children[0].children[0].textContent,'Subjects');
  context.location.hash = '#test-series';
  windowEvents.hashchange();
  const slash = {key:'/',preventDefault(){}};
  documentEvents.keydown(slash);
  assert.equal(focused,document.querySelector('#test-series-search'));
  assert.equal(requests[5].path,'/api/test-series?q=');
  document.querySelector('#test-series-search').listeners.input();
  assert.equal(requests[5].options.signal.aborted,true);
  pending[5](response({items:[]}));
  timer=[...timers.values()][0]; timers.clear(); timer.fn();
  pending[6](response({observedAt:'2026-01-01T10:00:00Z', pageDetails:{
    'https://www.pw.live/test-series/exams/sample':{
      sections:[{title:'Test format',points:['Online CBT']}],
      tables:[{title:'Pass comparison',headers:['Feature','Pro'],rows:[['Mock tests','Included']]}],
      faqs:[{question:'Validity?',answer:'12 months'}]
    }
  }, items:[
    {name:'Sample test series', categories:['NEET'], sourceUrl:'https://www.pw.live/test-series/exams/sample'},
    {kind:'pass',name:'Sample pass',exam:'NEET',audience:'Class 11',currency:'INR',price:1000,postDiscountPrice:500,duration:12,
      durationType:'month',offerings:[{title:'Mock tests',detail:'Sample'}],sourceUrl:'https://www.pw.live/neet/class-11/test-series'}
  ]}));
  await new Promise(resolve=>setImmediate(resolve));
  const [passes, resources] = document.querySelector('#test-series-results').children;
  assert.equal(passes.children[0].textContent,'NEET test passes');
  const pass = passes.children[1].children[0];
  assert.equal(pass.children[1].textContent,'NEET · Class 11');
  assert.equal(pass.children[2].textContent,'₹500.00');
  assert.equal(pass.children[3].textContent,'Validity: 12 months');
  assert.equal(pass.children[4].children[1].children[0].children[0].textContent,'Mock tests');
  const series = resources.children[1].children[0];
  assert.equal(series.children[0].textContent,'Sample test series');
  assert.equal(series.children.at(-1).href,'https://www.pw.live/test-series/exams/sample');
  const sourceDetails = series.children[2];
  sourceDetails.open=true;
  sourceDetails.listeners.toggle();
  assert.equal(sourceDetails.children[1].children[2].children[0].children[0].textContent,'Pass comparison');
  assert.equal(sourceDetails.children[1].children[4].children[1].textContent,'12 months');
  context.location.hash='#batches';
  windowEvents.hashchange();
  documentEvents.keydown(slash);
  assert.equal(focused,input);
  context.location.hash='#all';
  windowEvents.hashchange();
  documentEvents.keydown(slash);
  assert.equal(focused,document.querySelector('#search'));
  console.log('Live batch search debounce, cancellation and stale response checks passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
