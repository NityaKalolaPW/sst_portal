const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');

(async()=>{
  const elements=new Map(), timers=new Map(), requests=[];
  let timerId=0, configAttempts=0, initialized=false;
  const element=()=>({hidden:false,textContent:'',value:'',checked:false,
    classList:{add(){},remove(){}},append(){},replaceChildren(){},addEventListener(){},setAttribute(){},getBoundingClientRect(){return {width:300};}});
  const document={hidden:false,querySelector(s){if(!elements.has(s))elements.set(s,element());return elements.get(s);},createElement:element,addEventListener(){},body:element()};
  const context={document,URLSearchParams,URL,AbortSignal,CustomEvent:class{},location:{hash:'',search:''},history:{replaceState(){}},
    window:{dispatchEvent(){},addEventListener(){},google:{accounts:{id:{initialize(){initialized=true;},renderButton(){}}}}},
    setTimeout(fn,delay){const id=++timerId;timers.set(id,{fn,delay});return id;},clearTimeout(id){timers.delete(id);},setInterval(){},
    fetch:async(path,options)=>{
      requests.push({path,options});
      if(path==='/api/auth/config' && ++configAttempts===1) return {ok:false,status:502,headers:{get:()=> 'text/html'},json:async()=>{throw new Error('must not parse HTML');}};
      const data=path==='/api/session'?{user:null}:path==='/api/auth/config'?{googleEnabled:true,googleClientId:'synthetic.apps.googleusercontent.com'}:
        path==='/api/auth/google/start'?{nonce:'synthetic-browser-nonce-1234567890'}:{items:[]};
      return {ok:true,status:200,headers:{get:()=> 'application/json'},json:async()=>data};
    }};
  const source=fs.readFileSync('src/announcements.js','utf8').replace('export {user as sessionUser};','');
  await vm.runInNewContext(`(async()=>{${source}})()`,context);
  await new Promise(resolve=>setImmediate(resolve));
  assert.match(document.querySelector('#signin-status').textContent,/Starting the workspace/);
  const retry=[...timers.values()].find(timer=>timer.delay===2500);
  assert.ok(retry);retry.fn();
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(configAttempts,2);
  assert.equal(initialized,true);
  assert.equal(requests.filter(item=>item.path==='/api/auth/google/start').length,1);
  console.log('Read-only sign-in configuration recovers from temporary 502.');
})().catch(error=>{console.error(error);process.exitCode=1;});
