/* Assessment-only browser guard. Server state remains authoritative. */
(()=>{
'use strict';
class ProtectedAssessment {
 constructor(options){
  this.options=options;this.server=options.security;this.phase='waiting';this.outbox=[];this.pending='';this.submitting=null;this.syncing=null;this.lastIncident=-Infinity;this.cacheWarning=false;this.nextRetry=0;this.retryDelay=1000;
  this.key=`assessment-guard:${this.server.studentId}:${this.server.kind}:${this.server.activityId}:${this.server.guardId}`;
  this.anchor=performance.now();this.serverAnchor=Date.parse(this.server.serverNow);this.deadline=this.server.deadline?Date.parse(this.server.deadline):null;
  try{const saved=JSON.parse(localStorage.getItem(this.key)||'null');if(saved){this.outbox=Array.isArray(saved.events)?saved.events.slice(0,30):[];this.pending=saved.pending||'';if(saved.draft)options.restore(saved.draft);}}catch{}
  this.buildDialog();this.bind();this.render();this.persist();
  if(this.server.submitted){this.confirm(this.server);return;}
  this.show('Start protected assessment',`Fullscreen is required. Leaving fullscreen, changing tabs, or losing focus records a violation. The limit is ${this.server.maxViolations}. On timeout, eligible server-saved work is submitted.`, 'Start in fullscreen');
  this.timer=setInterval(()=>this.tick(),1000);this.heartbeat=setInterval(()=>this.sync().catch(()=>{}),10000);
  this.tick();
 }
 buildDialog(){
  this.dialog=document.createElement('dialog');this.dialog.className='assessment-guard-dialog';this.dialog.setAttribute('aria-labelledby','assessmentGuardTitle');this.dialog.setAttribute('aria-describedby','assessmentGuardDescription');
  this.dialog.innerHTML='<h2 id="assessmentGuardTitle"></h2><p id="assessmentGuardDescription"></p><p class="assessment-guard-count" role="status" aria-live="polite"></p><p class="assessment-guard-network" role="status" aria-live="polite"></p><div class="assessment-guard-actions"><button type="button" class="assessment-guard-action" data-guard-resume>Start in fullscreen</button><button type="button" class="assessment-guard-action" data-guard-retry hidden>Retry submission</button></div>';
  document.body.append(this.dialog);this.resumeButton=this.dialog.querySelector('[data-guard-resume]');this.retryButton=this.dialog.querySelector('[data-guard-retry]');
  this.resumeButton.addEventListener('click',()=>this.resume());this.retryButton.addEventListener('click',()=>this.submit(this.pending||'time_expired'));
  this.dialog.addEventListener('cancel',event=>{if(this.phase!=='confirmed')event.preventDefault();});
 }
 show(title,description,label='Return to fullscreen'){
  this.dialog.querySelector('h2').textContent=title;this.dialog.querySelector('#assessmentGuardDescription').textContent=description;this.resumeButton.textContent=label;
  this.resumeButton.hidden=!!this.pending;this.retryButton.hidden=!this.pending;this.render();if(!this.dialog.open)this.dialog.showModal();
 }
 setMessage(message){this.options.message(message);this.dialog.querySelector('.assessment-guard-network').textContent=message;}
 render(){const count=Math.max(this.server.violations||0,(this.server.violations||0)+this.outbox.length);this.dialog.querySelector('.assessment-guard-count').textContent=`Recorded incidents: ${Math.min(count,this.server.maxViolations)} / ${this.server.maxViolations}`;}
 persist(){if(this.phase==='confirmed')return;try{localStorage.setItem(this.key,JSON.stringify({draft:this.options.read(),events:this.outbox,pending:this.pending}));}catch{if(!this.cacheWarning){this.cacheWarning=true;this.setMessage('Device recovery storage is unavailable. Keep this page open and save progress to the server.');}}}
 async request(action,extra={}){
  const sent=this.outbox.slice();const response=await fetch(this.server.endpoint,{method:'POST',credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json','X-CSRFToken':this.options.csrf()},body:JSON.stringify({action,guardId:this.server.guardId,events:sent,...extra})});
  if(response.redirected||response.status===401)throw Error('Your sign-in expired. Sign in again and reopen the assessment; the device draft is retained.');
  let data;try{data=await response.json();}catch{throw Error('The server did not confirm the request. Reconnect or sign in again, then retry.');}if(!response.ok)throw Error(data.error||'Protection service is unavailable.');
  const ids=new Set(sent.map(event=>event.id));this.outbox=this.outbox.filter(event=>!ids.has(event.id));this.server=data;this.anchor=performance.now();this.serverAnchor=Date.parse(data.serverNow);this.deadline=data.deadline?Date.parse(data.deadline):null;this.render();this.persist();
  if(data.submitted)this.confirm(data);return data;
 }
 async resume(){
  if(this.pending){this.submit(this.pending);return;}this.resumeButton.disabled=true;this.phase='resuming';
  try{
   this.dialog.close();if(!document.fullscreenElement){if(!document.documentElement.requestFullscreen)throw Error('Fullscreen is unavailable. Use a supported desktop browser.');await document.documentElement.requestFullscreen();}
   if(!document.fullscreenElement)throw Error('Fullscreen was not entered. Allow fullscreen to start.');
   const data=await this.request('start');if(data.submitted)return;
   this.phase='active';this.setMessage('Protected assessment active. Answers recover on this device; eligible progress is also saved to the server.');this.persist();
  }catch(error){this.phase='waiting';this.setMessage(error.message);this.show('Fullscreen required','Enter fullscreen to continue. The original server deadline and recorded incidents are preserved.');}
  finally{this.resumeButton.disabled=false;}
 }
 incident(reason){
  if(this.phase!=='active'||this.pending)return;if(performance.now()-this.lastIncident<1500){this.phase='paused';this.show('Assessment paused','Return to fullscreen to continue.');return;}
  this.lastIncident=performance.now();this.outbox.push({id:crypto.randomUUID().replace(/-/g,''),reason});this.persist();
  const count=(this.server.violations||0)+this.outbox.length;
  if(count>=this.server.maxViolations){this.pending='violation_limit';this.phase='pending';this.persist();this.submit(this.pending);}
  else{this.phase='paused';this.show('Assessment paused',`An assessment incident was recorded. Return to fullscreen to continue. ${this.server.maxViolations-count} incident(s) remain before automatic submission.`);this.sync().catch(error=>this.setMessage(error.message));}
 }
 async sync(){
  if(this.phase==='confirmed')return;if(this.submitting)return this.submitting;if(this.syncing)return this.syncing;
  this.syncing=(async()=>{if(this.phase==='active'&&!this.pending)await this.options.save().catch(error=>this.setMessage('Progress sync failed. The device draft is retained. '+error.message));return this.request('status');})().finally(()=>{this.syncing=null;});return this.syncing;
 }
 async submit(reason='manual'){
  if(this.phase==='confirmed')return;if(this.submitting)return this.submitting;
  this.pending=reason;this.phase='pending';this.options.lock();this.persist();this.show('Submitting assessment','Keep this page open until submission is confirmed. If the connection fails, the saved draft and pending submission remain available.');this.retryButton.disabled=true;
  this.submitting=(async()=>{
   const status=await this.request('status');if(status.submitted)return status;
   if(reason==='manual'){
    await this.options.save();await this.options.manualSubmit();return this.request('status');
   }
   return this.request('submit',{reason});
  })().catch(error=>{
   this.nextRetry=performance.now()+this.retryDelay;this.retryDelay=Math.min(30000,this.retryDelay*2);this.setMessage('Submission is not confirmed: '+error.message+' Your device draft is retained.');
   if(reason==='manual'){this.pending='';this.phase='paused';this.options.unlock();this.persist();this.show('Submission needs attention',error.message+' Return to fullscreen to continue.');}
  }).finally(()=>{this.submitting=null;this.retryButton.disabled=false;});return this.submitting;
 }
 confirm(data){
  if(this.phase==='confirmed')return;this.phase='confirmed';clearInterval(this.timer);clearInterval(this.heartbeat);clearTimeout(this.lossTimer);
  this.controller?.abort();this.dialog.close();this.options.confirm(data.result||{});
  try{localStorage.removeItem(this.key);}catch{}
  if(document.fullscreenElement)document.exitFullscreen().catch(()=>{});
 }
 tick(){
  if(this.phase==='confirmed')return;
  if(this.deadline){const remaining=Math.max(0,this.deadline-(this.serverAnchor+performance.now()-this.anchor)),seconds=Math.ceil(remaining/1000);if(this.options.timer)this.options.timer.textContent=String(Math.floor(seconds/60)).padStart(2,'0')+':'+String(seconds%60).padStart(2,'0');if(remaining<=0){if(!this.pending||performance.now()>=this.nextRetry)this.submit('time_expired');return;}}
  if(this.pending&&!this.submitting&&navigator.onLine!==false&&performance.now()>=this.nextRetry)this.submit(this.pending);
 }
 bind(){
  this.controller=new AbortController();const signal=this.controller.signal;
  this.options.editor.addEventListener('input',()=>this.persist(),{signal});this.options.question?.addEventListener('change',()=>this.persist(),{signal});
  document.addEventListener('visibilitychange',()=>{clearTimeout(this.lossTimer);if(document.hidden)this.lossTimer=setTimeout(()=>this.incident('tab_hidden'),150);else this.sync().catch(()=>{});},{signal});
  window.addEventListener('blur',()=>{clearTimeout(this.lossTimer);this.lossTimer=setTimeout(()=>{if(!document.hasFocus())this.incident(document.hidden?'tab_hidden':'focus_lost');},200);},{signal});
  document.addEventListener('fullscreenchange',()=>{if(!document.fullscreenElement){clearTimeout(this.lossTimer);this.lossTimer=setTimeout(()=>this.incident('fullscreen_exit'),150);}},{signal});
  window.addEventListener('online',()=>{if(this.pending)this.submit(this.pending);else this.sync().catch(()=>{});},{signal});
  window.addEventListener('beforeunload',event=>{this.persist();if(this.phase!=='confirmed'){event.preventDefault();event.returnValue='';}},{signal});
  window.addEventListener('pagehide',()=>{clearTimeout(this.lossTimer);this.persist();this.phase='leaving';},{signal});
  for(const name of ['copy','cut','paste','drop','contextmenu'])document.addEventListener(name,event=>{if(this.phase==='active'&&!this.dialog.contains(event.target)){if((name==='paste'||name==='drop')&&this.server.restrictPaste===false)return;event.preventDefault();this.setMessage((name==='paste'||name==='drop')?'Pasting and drag/drop are restricted by your teacher. Type your answer.':'Copy, cut and the context menu are disabled during this assessment.');}},{capture:true,signal});
 }
}
window.ProtectedAssessment=ProtectedAssessment;
})();
