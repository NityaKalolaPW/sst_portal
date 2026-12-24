// Synthetic GIS contract regression: no Google or application network requests.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

(async () => {
  const elements = new Map(), timers = new Map(), requests = [];
  let configuration, button, timerId = 0, authenticated = false;
  const element = () => ({hidden:false, textContent:'', value:'', checked:false,
    classList:{add(){},remove(){}}, append(){}, replaceChildren(){},
    addEventListener(){}, setAttribute(){}, getBoundingClientRect(){return {width:300};}});
  const document = {hidden:false, querySelector(selector) {
    if (!elements.has(selector)) elements.set(selector,element());
    return elements.get(selector);
  }, createElement:element, addEventListener(){}, body:element()};
  const context = {document, console, URLSearchParams, URL,
    CustomEvent:class {}, location:{hash:''}, history:{replaceState(){}},
    window:{dispatchEvent(){},addEventListener(){},google:{accounts:{id:{
      initialize(value){configuration=value;},renderButton(target,value){button=value;}
    }}}},
    setTimeout(callback,delay){const id=++timerId;timers.set(id,{callback,delay});return id;},
    clearTimeout(id){timers.delete(id);},setInterval(){},
    fetch:async(path,options)=>{
      requests.push({path,options});
      if (path==='/api/auth/google') authenticated = true;
      const data = path==='/api/session' ? {user:authenticated ? {id:1,name:'Synthetic Agent',role:'agent'} : null} : path==='/api/auth/config' ? {googleEnabled:true,googleClientId:'synthetic.apps.googleusercontent.com'} :
        path==='/api/auth/google/start' ? {nonce:'synthetic-browser-nonce-1234567890'} :
        path==='/api/auth/google' ? {user:{id:1,name:'Synthetic Agent',role:'agent'}} : {items:[],unreadCount:0,nextBefore:null};
      return {ok:true,json:async()=>data};
    }};
  const source=fs.readFileSync('src/announcements.js','utf8').replace('export {user as sessionUser};','');
  await vm.runInNewContext(`(async()=>{${source}\nawait prepareGoogleSignIn();})()`,context);
  assert.equal(configuration.use_fedcm_for_button,true);
  assert.equal(configuration.button_auto_select,false);
  assert.equal(configuration.nonce,'synthetic-browser-nonce-1234567890');
  assert.equal(document.querySelector('#retry-signin').hidden,true);
  button.click_listener();
  assert.match(document.querySelector('#signin-status').textContent,/Choose your PW account/);
  const watchdog=[...timers.values()].find(t=>t.delay===20000);
  assert.ok(watchdog);watchdog.callback();
  assert.equal(document.querySelector('#retry-signin').hidden,false);
  await configuration.callback({credential:'synthetic-id-token'});
  const login=requests.find(r=>r.path==='/api/auth/google');
  assert.equal(JSON.parse(login.options.body).credential,'synthetic-id-token');
  assert.equal(login.options.headers['X-SST-Request'],'1');
  assert.equal(document.querySelector('#workspace-shell').hidden,false);
  assert.equal(document.querySelector('#login-layout').hidden,true);
  assert.equal(timers.size,0);
  console.log('Google button contract, click feedback and authenticated transition: passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
