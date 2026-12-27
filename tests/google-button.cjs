// Synthetic GIS contract regression: no Google or application network requests.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

(async () => {
  const elements = new Map(), timers = new Map(), requests = [];
  let configuration, button, submittedForm, timerId = 0, sessionUser = null;
  const windowListeners = {};
  const element = tag => ({tag,hidden:false, textContent:'', value:'', checked:false, children:[],
    classList:{add(){},remove(){}}, append(child){this.children.push(child);}, replaceChildren(){this.children=[];}, submit(){submittedForm=this;},
    addEventListener(){}, setAttribute(){}, getBoundingClientRect(){return {width:300};}});
  const document = {hidden:false, querySelector(selector) {
    if (!elements.has(selector)) elements.set(selector,element());
    return elements.get(selector);
  }, createElement:element, addEventListener(){}, body:element()};
  const context = {document, console, URLSearchParams, URL, AbortSignal,
    CustomEvent:class {}, location:{hash:'',search:''}, history:{replaceState(){}},
    window:{dispatchEvent(){},addEventListener(name,handler){windowListeners[name]=handler;},google:{accounts:{id:{
      initialize(value){configuration=value;},renderButton(target,value){button=value;}
    }}}},
    setTimeout(callback,delay){const id=++timerId;timers.set(id,{callback,delay});return id;},
    clearTimeout(id){timers.delete(id);},setInterval(){},
    fetch:async(path,options)=>{
      requests.push({path,options});
      const data = path==='/api/session' ? {user:sessionUser} : path==='/api/auth/config' ? {googleEnabled:true,googleClientId:'synthetic.apps.googleusercontent.com'} :
        path==='/api/auth/google/start' ? {nonce:'synthetic-browser-nonce-1234567890'} :
        {items:[],unreadCount:0,nextBefore:null};
      return {ok:true,headers:{get:name=>name==='content-type'?'application/json; charset=utf-8':null},json:async()=>data};
    }};
  const source=fs.readFileSync('src/announcements.js','utf8').replace('export {user as sessionUser};','');
  await vm.runInNewContext(`(async()=>{${source}\nglobalThis.triggerRecovery=()=>recoverCompletedLogin(signInGeneration); await prepareGoogleSignIn();})()`,context);
  assert.equal(configuration.use_fedcm_for_button,true);
  assert.equal(configuration.button_auto_select,false);
  assert.equal(configuration.nonce,'synthetic-browser-nonce-1234567890');
  assert.equal(document.querySelector('#retry-signin').hidden,true);
  button.click_listener();
  assert.match(document.querySelector('#signin-status').textContent,/Choose your PW account/);
  const watchdog=[...timers.values()].find(t=>t.delay===20000);
  assert.ok(watchdog);watchdog.callback();
  assert.equal(document.querySelector('#retry-signin').hidden,false);
  const requestsBeforeCallback=requests.length;
  configuration.callback({credential:'synthetic-id-token'});
  assert.equal(submittedForm.action,'/api/auth/google/complete');
  assert.equal(submittedForm.method,'POST');
  assert.equal(submittedForm.children[0].name,'credential');
  assert.equal(submittedForm.children[0].value,'synthetic-id-token');
  assert.equal(requests.some(r=>r.path==='/api/auth/google'),false);
  assert.equal(requests.length,requestsBeforeCallback);
  assert.match(document.querySelector('#signin-status').textContent,/Finishing Google sign-in/);
  assert.equal(timers.size,0);
  const recovery=context.triggerRecovery();
  const recoveryTimer=[...timers.values()].find(t=>t.delay===1000);
  assert.ok(recoveryTimer);
  sessionUser={id:1,name:'Synthetic Agent',role:'agent'};
  recoveryTimer.callback();
  await recovery;
  assert.equal(document.querySelector('#workspace-shell').hidden,false);
  assert.equal(document.querySelector('#login-layout').hidden,true);
  console.log('Google button contract, click feedback and authenticated transition: passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
