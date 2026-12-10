const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');const root=path.resolve(process.argv[2]||path.join(__dirname,'..'));
const code=fs.readFileSync(path.join(root,'online-oracle-compiler/assessment-guard.js'),'utf8'),css=fs.readFileSync(path.join(root,'online-oracle-compiler/assessment-guard.css'),'utf8');
(async()=>{const browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});try{
for(const kind of ['test','daily_task'])for(const mode of ['light','dark']){
 const page=await browser.newPage();await page.clock.install();page.on('dialog',dialog=>dialog.accept());
 await page.route('https://guard.test/',route=>route.fulfill({contentType:'text/html',body:'<html data-theme="'+mode+'"><body><textarea id="answer"></textarea><select id="question"><option value="1">Question 1</option></select><span id="timer"></span><p id="status"></p></body></html>'}));
 async function setup(){
 await page.goto('https://guard.test/');
 for(const file of ['styles.css','palette.css','theme.css'])await page.addStyleTag({content:fs.readFileSync(path.join(root,'online-oracle-compiler',file),'utf8')});await page.addStyleTag({content:css});await page.addScriptTag({content:code});
 await page.evaluate(kind=>{
 window.server=JSON.parse(sessionStorage.getItem('fake-server')||'null')||{guardId:77,studentId:12,kind,activityId:1,violations:0,maxViolations:3,deadline:new Date(Date.now()+60000).toISOString(),started:false,submitted:false,events:[],result:{}};
 window.offline=false;window.fullscreen=false;window.focused=true;window.hidden=false;window.confirmed=false;window.requests=0;
 Object.defineProperty(document,'fullscreenElement',{configurable:true,get:()=>window.fullscreen?document.documentElement:null});Object.defineProperty(document,'hidden',{configurable:true,get:()=>window.hidden});document.hasFocus=()=>window.focused;
 document.documentElement.requestFullscreen=async()=>{if(window.denyFullscreen)throw Error('Fullscreen denied');window.fullscreen=true;document.dispatchEvent(new Event('fullscreenchange'));};document.exitFullscreen=async()=>{window.fullscreen=false;document.dispatchEvent(new Event('fullscreenchange'));};
 const dto=()=>({...window.server,serverNow:new Date().toISOString(),endpoint:'/guard'});
 window.fetch=async(url,options)=>{
  window.requests++;if(window.offline)throw Error('Offline');const payload=JSON.parse(options.body);
  for(const event of payload.events||[])if(!server.events.includes(event.id)){server.events.push(event.id);server.violations++;}
  if(payload.action==='start')server.started=true;
  if(Date.now()>=Date.parse(server.deadline)||server.violations>=server.maxViolations){server.submitted=true;server.result={message:'Submitted by server'};}
  sessionStorage.setItem('fake-server',JSON.stringify(server));return {ok:true,json:async()=>dto()};
 };
 window.guard=new ProtectedAssessment({security:dto(),editor:document.querySelector('#answer'),question:document.querySelector('#question'),timer:document.querySelector('#timer'),csrf:()=>'',
  message:text=>document.querySelector('#status').textContent=text,read:()=>({editorSQL:document.querySelector('#answer').value,drafts:{1:document.querySelector('#answer').value}}),restore:saved=>document.querySelector('#answer').value=saved.editorSQL||'',save:async()=>{},manualSubmit:async()=>{server.submitted=true;server.result={message:'Manually submitted'};},lock:()=>document.querySelector('#answer').readOnly=true,unlock:()=>document.querySelector('#answer').readOnly=false,confirm:()=>{window.confirmed=true;document.querySelector('#answer').readOnly=true;}});
 },kind);
 }
 await setup();assert.equal(await page.locator('.assessment-guard-dialog').isVisible(),true);
 await page.evaluate(()=>window.denyFullscreen=true);await page.locator('[data-guard-resume]').click();assert.equal(await page.evaluate(()=>server.started),false);assert.equal(await page.locator('.assessment-guard-dialog').isVisible(),true);
 await page.evaluate(()=>window.denyFullscreen=false);await page.locator('[data-guard-resume]').click();await page.waitForFunction(()=>guard.phase==='active');
 const prevented=await page.evaluate(()=>{const event=new Event('paste',{bubbles:true,cancelable:true});document.querySelector('#answer').dispatchEvent(event);return event.defaultPrevented});assert.equal(prevented,true);
 await page.evaluate(async()=>{server.restrictPaste=false;await guard.sync()});assert.equal(await page.evaluate(()=>{const event=new Event('paste',{bubbles:true,cancelable:true});document.querySelector('#answer').dispatchEvent(event);return event.defaultPrevented}),false);await page.evaluate(async()=>{server.restrictPaste=true;await guard.sync()});await page.locator('#answer').fill('SELECT 42 FROM dual;');assert.match(await page.evaluate(()=>localStorage.getItem(guard.key)),/SELECT 42/);
 // Recovery survives refresh and keeps the original attempt identity.
 await setup();assert.equal(await page.locator('#answer').inputValue(),'SELECT 42 FROM dual;');await page.locator('[data-guard-resume]').click();await page.waitForFunction(()=>guard.phase==='active');
 for(let count=1;count<=3;count++){
  await page.clock.fastForward(1700);
  await page.evaluate(()=>{window.hidden=true;window.focused=false;window.fullscreen=false;document.dispatchEvent(new Event('visibilitychange'));window.dispatchEvent(new Event('blur'));document.dispatchEvent(new Event('fullscreenchange'));});
  await page.clock.fastForward(250);await page.waitForFunction(expected=>server.violations===expected,count);
  assert.equal(await page.evaluate(()=>server.violations),count,'One incident for combined focus/tab/fullscreen events');
  if(count<3){await page.evaluate(()=>{window.hidden=false;window.focused=true});await page.locator('[data-guard-resume]').click();await page.waitForFunction(()=>guard.phase==='active');}
 }
 await page.waitForFunction(()=>window.confirmed);assert.equal(await page.evaluate(()=>localStorage.getItem(guard.key)),null);assert.equal(await page.evaluate(()=>guard.controller.signal.aborted),true);
 console.log(`PASS ${kind} ${mode}: fullscreen gate, clipboard restriction, refresh recovery, deduplicated incidents, limit submission and listener cleanup`);
 // A separate attempt must retain cache and unloading protection until retry is acknowledged.
 await page.evaluate(()=>{sessionStorage.clear();localStorage.clear()});await setup();await page.locator('[data-guard-resume]').click();await page.waitForFunction(()=>guard.phase==='active');await page.locator('#answer').fill('offline answer');
 await page.evaluate(()=>{window.offline=true;server.deadline=new Date(Date.now()-1).toISOString();guard.deadline=Date.parse(server.deadline);guard.tick();});await page.waitForFunction(()=>!guard.submitting);
 assert.notEqual(await page.evaluate(()=>localStorage.getItem(guard.key)),null);assert.equal(await page.evaluate(()=>guard.controller.signal.aborted),false);assert.equal(await page.locator('#answer').getAttribute('readonly'),'');
 assert.equal(await page.evaluate(()=>{const event=new Event('beforeunload',{cancelable:true});window.dispatchEvent(event);return event.defaultPrevented}),true);
 await page.evaluate(()=>{window.offline=false;window.dispatchEvent(new Event('online'))});await page.waitForFunction(()=>window.confirmed);assert.equal(await page.evaluate(()=>localStorage.getItem(guard.key)),null);
 const colors=await page.locator('.assessment-guard-dialog').evaluate(element=>{const style=getComputedStyle(element);return {text:style.color,background:style.backgroundColor}});assert.notEqual(colors.text,colors.background);
 console.log(`PASS ${kind} ${mode}: timeout locks editing, failed submission preserves cache/listeners, online retry confirms submission`);
 await page.close();
}
}finally{await browser.close()}})().catch(error=>{console.error(error);process.exitCode=1});
