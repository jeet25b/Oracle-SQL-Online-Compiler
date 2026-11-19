/* First compiler visit: setup, then feature tour. Progress belongs to the account. */
(() => {
  const user=document.body.dataset.userId;
  if(!user || !document.querySelector('#sqlEditor'))return;
  const state=window.CompilerOnboarding={ready:false};
  const key=`compiler-onboarding:v1:${user}`;
  let progress={setup:false,tour:false},pending='',timer,saving=false;
  const csrf=()=>decodeURIComponent(document.cookie.split('; ').find(v=>v.startsWith('ora_csrf='))?.slice(9)||'');
  async function request(stage){
    const response=await fetch('/api/compiler/onboarding',{credentials:'same-origin',cache:'no-store',...(stage?{method:'POST',headers:{'Content-Type':'application/json','X-CSRFToken':csrf()},body:JSON.stringify({stage})}:{})});
    if(!response.ok)throw Error('Onboarding progress unavailable');
    return response.json();
  }
  function busy(stage){
    if(document.hidden || document.documentElement.classList.contains('workspace-restoring'))return true;
    return [...document.querySelectorAll('dialog[open], .setup-guide-panel:not([hidden]), .compiler-tour-panel:not([hidden])')].some(node=>!(stage==='setup' && node.id==='connectDialog'));
  }
  function offer(){
    clearTimeout(timer);
    if(saving || pending)return;
    if(progress.setup && progress.tour){state.ready=true;return;}
    const stage=progress.setup?'tour':'setup';
    if(busy(stage)){timer=setTimeout(offer,500);return;}
    if(stage==='setup'){
      if(!window.CompilerSetupGuide){timer=setTimeout(offer,500);return;}
      pending='setup';window.CompilerSetupGuide.startFirstVisit();
    }else{
      pending='tour';document.dispatchEvent(new Event('compiler-feature-tour:start'));
      if(!document.querySelector('.compiler-tour-panel:not([hidden])')){pending='';timer=setTimeout(offer,500);}
    }
  }
  async function finish(stage){
    if(pending!==stage)return;
    pending='';progress[stage]=true;saving=true;
    try{localStorage.setItem(key,JSON.stringify(progress));}catch{}
    try{await request(stage);}catch{/* Browser progress remains available during a temporary outage. */}
    saving=false;timer=setTimeout(offer,300);
  }
  document.addEventListener('compiler-setup:closed',event=>{if(event.detail?.firstVisit)finish('setup');});
  document.addEventListener('compiler-feature-tour:closed',()=>finish('tour'));
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)offer();});
  (async()=>{
    try{progress=await request();}catch{try{progress={...progress,...JSON.parse(localStorage.getItem(key)||'{}')};}catch{}}
    timer=setTimeout(offer,500);
  })();
})();
