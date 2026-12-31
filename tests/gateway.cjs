const assert=require('node:assert/strict');
const fs=require('node:fs');
const mod={exports:{}};
new Function('module','exports','require',fs.readFileSync('api/gateway.js','utf8'))(mod,mod.exports,require);
const {createHandler}=mod.exports;
const config={SST_API_ORIGIN:'https://synthetic-api.onrender.com',SST_PUBLIC_APP_ORIGIN:'https://synthetic-workspace.example',SST_PROXY_SECRET:'synthetic-proxy-secret-not-for-real-use'};
async function invoke(handler,req={}){const headers={};let body;const res={setHeader:(name,value)=>headers[name.toLowerCase()]=value,end:value=>body=Buffer.isBuffer(value)?value.toString():value};await handler({method:'GET',url:'/api/issues',headers:{origin:config.SST_PUBLIC_APP_ORIGIN,'x-sst-request':'1'},...req},res);return {status:res.statusCode,headers,body};}
async function main(){
 const deployment=JSON.parse(fs.readFileSync('vercel.json','utf8'));
 assert.deepEqual(deployment.rewrites,[{source:'/api/:path*',destination:'/api/gateway'}], 'Nested API routes must reach the fixed gateway function');
 const csp=deployment.headers.flatMap(group=>group.headers).find(header=>header.key==='Content-Security-Policy').value;
 assert.match(csp,/style-src-attr 'unsafe-inline'/,'GIS needs inline style attributes for its rendered button');
 assert.match(csp,/sha256-88QphsXJQwxKP9xXR175ZSMzpaq6Swzj9u3QQ\+G2Wig=/,'Allow the observed GIS inline style block');
 assert.match(csp,/form-action 'self'/,'The Google callback may submit only to this workspace origin');
 assert.doesNotMatch(csp,/form-action 'none'/);
 assert(fs.existsSync('api/gateway.js'));
 let sent;
 const handler=createHandler({config,fetcher:async(url,options)=>{sent={url:String(url),options};return new Response(JSON.stringify({ok:true}),{status:200,headers:{'Content-Type':'application/json','Set-Cookie':'__Host-sst_session=synthetic; Secure; HttpOnly; Path=/'}});}});
 const originalTimeout=AbortSignal.timeout;const timeouts=[];
 try {
   AbortSignal.timeout=ms=>{timeouts.push(ms);return originalTimeout(ms);};
   await invoke(handler,{url:'/api/auth/config'});
   await invoke(handler,{url:'/api/session'});
 } finally { AbortSignal.timeout=originalTimeout; }
 assert.deepEqual(timeouts,[70000,25000]);
 let result=await invoke(handler,{method:'POST',url:'/api/issues?q=synthetic',headers:{origin:'https://synthetic-workspace.example',cookie:'synthetic-cookie','content-type':'application/json','x-sst-request':'1','x-sst-proxy-secret':'client-controlled','authorization':'not-forwarded'},body:{title:'Synthetic'}});
 assert.equal(result.status,200);assert.equal(sent.url,config.SST_API_ORIGIN+'/api/issues?q=synthetic');
 assert.equal(sent.options.headers['X-SST-Proxy-Secret'],config.SST_PROXY_SECRET);
 assert.equal(sent.options.headers.origin,'https://synthetic-workspace.example');
 assert.equal(sent.options.headers['x-sst-request'],'1');
 assert.equal(sent.options.headers.authorization,undefined);assert.equal(sent.options.headers['x-sst-proxy-secret'],undefined);
 assert.equal(result.headers['cache-control'],'no-store');assert(result.headers['set-cookie']);
 result=await invoke(handler,{method:'POST',url:'/api/auth/google/complete',headers:{origin:config.SST_PUBLIC_APP_ORIGIN,'content-type':'application/x-www-form-urlencoded'},body:{credential:'synthetic credential'}});
 assert.equal(sent.options.headers['content-type'],'application/x-www-form-urlencoded');
 assert.equal(sent.options.headers['x-sst-request'],'1');
 assert.equal(sent.options.body.toString(),'credential=synthetic+credential');
 result=await invoke(createHandler({config,fetcher:async()=>new Response(JSON.stringify({ok:true}),{status:303,headers:{location:'/?login=complete#updates','set-cookie':'__Host-sst_session=synthetic; Secure; HttpOnly; Path=/; SameSite=Lax'}})}),
   {method:'POST',url:'/api/auth/google/complete',headers:{origin:config.SST_PUBLIC_APP_ORIGIN,'content-type':'application/x-www-form-urlencoded'},body:{credential:'synthetic'}});
 assert.equal(result.status,303);assert.equal(result.headers.location,'/?login=complete#updates');assert(result.headers['set-cookie']);
 assert.match(result.headers['set-cookie'][0],/SameSite=Lax/);
 for(const [method,url] of [['GET','/api/auth/config'],['POST','/api/auth/google/start'],['POST','/api/issues/read'],['POST','/api/users/status']]){
   const nested=await invoke(handler,{method,url,body:method==='POST'?{synthetic:true}:undefined});
   assert.equal(nested.status,200);assert.equal(sent.url,config.SST_API_ORIGIN+url);
 }
 assert.equal((await invoke(handler,{url:'/api/../../private'})).status,400);
 assert.equal((await invoke(handler,{url:'https://untrusted.example/api/issues'})).status,400);
 assert.equal((await invoke(handler,{method:'DELETE'})).status,405);
 assert.equal((await invoke(handler,{method:'POST',headers:{origin:'https://attacker.example','x-sst-request':'1'},body:{}})).status,403);
 const fallbackCookie=await invoke(createHandler({config,fetcher:async()=>({status:200,headers:{getSetCookie:()=>[],get:key=>key==='set-cookie'?'__Host-sst_session=fallback; Path=/; Secure; HttpOnly':key==='content-type'?'application/json':null},arrayBuffer:async()=>new Uint8Array()})}));
 assert.deepEqual(fallbackCookie.headers['set-cookie'],['__Host-sst_session=fallback; Path=/; Secure; HttpOnly']);
 const pairedCookies=['__Host-sst_google=; Path=/; Secure; Max-Age=0','__Host-sst_session=fallback; Path=/; Secure; HttpOnly'];
 const pairedFallback=await invoke(createHandler({config,fetcher:async()=>({status:200,headers:{getSetCookie:()=>[],get:key=>key==='set-cookie'?pairedCookies.join(', '):key==='content-type'?'application/json':null},arrayBuffer:async()=>new Uint8Array()})}));
 assert.deepEqual(pairedFallback.headers['set-cookie'],pairedCookies);
 assert.equal((await invoke(handler,{method:'POST',body:'x'.repeat(65537)})).status,413);
 assert.equal((await invoke(createHandler({config:{}}))).status,503);
 assert.equal((await invoke(createHandler({config:{...config,SST_PUBLIC_APP_ORIGIN:undefined}}))).status,503);
 assert.equal((await invoke(createHandler({config:{...config,SST_PUBLIC_APP_ORIGIN:'https://workspace.example/unexpected'}}))).status,503);
 assert.equal((await invoke(handler,{method:'POST',url:'/api/issues',headers:{origin:config.SST_PUBLIC_APP_ORIGIN},body:{}})).status,403);
 assert.equal((await invoke(handler,{method:'POST',url:'/api/auth/google/complete',headers:{origin:config.SST_PUBLIC_APP_ORIGIN,'content-type':'application/json'},body:{}})).status,403);
 assert.equal((await invoke(createHandler({config:{...config,SST_API_ORIGIN:'http://insecure.example'}}))).status,503);
 assert.equal((await invoke(createHandler({config,fetcher:async()=>new Response(null,{status:302,headers:{location:'https://untrusted.example'}})}))).status,502);
 assert.equal((await invoke(createHandler({config,fetcher:async()=>new Response(null,{status:303,headers:{location:'https://untrusted.example'}})}),
   {method:'POST',url:'/api/auth/google/complete',headers:{origin:config.SST_PUBLIC_APP_ORIGIN,'content-type':'application/x-www-form-urlencoded'},body:{credential:'synthetic'}})).status,502);
 result=await invoke(createHandler({config,fetcher:async()=>{throw new Error('private-secret-must-not-leak');}}));
 assert.equal(result.status,502);assert(!result.body.includes('private-secret'));
 console.log('Vercel gateway security/routing/cookie assertions passed.');
}
main().catch(error=>{console.error(error);process.exitCode=1;});
