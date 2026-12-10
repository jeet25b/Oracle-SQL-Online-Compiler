(()=>{
'use strict';const root=document.getElementById('nativeFileChecker');if(!root)return;const $=id=>document.getElementById(id),language=root.dataset.language,files=new Map(),encoder=new TextEncoder();let batchRunning=false,batchStopped=false,batchResolve=null;let worker,busy=false,loading=false,report=null,preview='',timer,idleTimer,started;
let activeInput=null,liveOutput='',restoring=false;
const storageKey='portal-checker-v1:'+String(document.body.dataset.userId||'local')+':'+language;
let history=[];
const inputMemoryKey=storageKey+':program-inputs';let inputMemory={};try{inputMemory=JSON.parse(localStorage.getItem(inputMemoryKey)||'{}');}catch{}
async function programInputKey(entry,index){const text=NativePrograms.select(files.get(entry),index);const helpers=[...files].filter(([path])=>path!==entry).map(([path,contents])=>[path,contents]).sort((a,b)=>a[0].localeCompare(b[0]));const bytes=encoder.encode(JSON.stringify([language,text.replace(/\r\n/g,'\n'),helpers]));return [...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(value=>value.toString(16).padStart(2,'0')).join('');}
function rememberInput(key,initial,chunks){try{const all=[...Object.entries(inputMemory).filter(([id])=>id!==key),[key,{initial,chunks,at:Date.now()}]].slice(-50);inputMemory=Object.fromEntries(all);localStorage.setItem(inputMemoryKey,JSON.stringify(inputMemory));$('nfcInputMemoryStatus').textContent='Inputs remembered for this program. They will be reused when the same program is uploaded again.';}catch{$('nfcInputMemoryStatus').textContent='Inputs could not be remembered: browser storage is unavailable or full.';}}
const supported=()=>isSecureContext&&crossOriginIsolated&&typeof SharedArrayBuffer==='function'&&typeof Worker==='function';
const source=path=>language==='C'?/\.c$/i.test(path):/\.(cpp|cc|cxx|c)$/i.test(path);
function status(text){$('nfcStatus').textContent=text;$('nfcSelectionStatus').textContent=text;saveWorkspace();}

let programSignature='',availablePrograms=[];
function refreshPrograms(locked){
 const entry=$('nfcEntry').value,text=files.get(entry)||'',signature=entry+'\0'+text;
 if(signature!==programSignature){
  programSignature=signature;let error='';
  try{availablePrograms=NativePrograms.definitions(text);}catch(exc){availablePrograms=[];error=exc.message;}
  $('nfcProgram').replaceChildren();$('nfcProgramChoices').replaceChildren();
  if(!availablePrograms.length){const option=document.createElement('option');option.value='';option.textContent='No main() program available';$('nfcProgram').append(option);}
  availablePrograms.forEach((program,index)=>{
   const label='Program '+(index+1)+' — main() at line '+program.line;
   const option=document.createElement('option');option.value=String(index);option.textContent=label;$('nfcProgram').append(option);
   const row=document.createElement('label'),check=document.createElement('input');row.className='nfc-checkbox';check.type='checkbox';check.value=String(index);check.checked=true;check.addEventListener('change',invalidate);row.append(check,document.createTextNode(label));$('nfcProgramChoices').append(row);
  });
  $('nfcProgramHelp').textContent=error||(!availablePrograms.length?'Upload a source file containing main().':availablePrograms.length+' program(s) found. Select one program or choose multiple programs to run in source order.');
 }
 const multiple=$('nfcRunMode').value==='multiple';
 $('nfcSingleWrap').hidden=multiple;$('nfcMultiplePrograms').hidden=!multiple;
 $('nfcProgram').disabled=locked||multiple||!availablePrograms.length;
 $('nfcMultiplePrograms').disabled=locked||!multiple||!availablePrograms.length;
 $('nfcRunMode').disabled=locked||!availablePrograms.length;
 const planned=multiple?[...$('nfcProgramChoices').querySelectorAll('input:checked')].length:availablePrograms.length?1:0;
 $('nfcRunPrograms').disabled=locked||!supported()||!planned;
 $('nfcRunPrograms').textContent=multiple?'Run selected programs':'Run selected program';
}
function controls(){
 const locked=busy||loading;
 $('nfcRetry').disabled=locked||!report?.programs?.some(p=>p.status!=='success');
 $('nfcContinue').disabled=locked||!report?.selectedPrograms?.some(n=>!report.programs?.some(p=>p.number===n&&p.status==='success'));
 const hasSource=[...files.keys()].some(source);
 for(const id of ['nfcFiles','nfcReuseInputs','nfcForgetInputs','nfcProgramInput','nfcBuildMode','nfcStandard','nfcWarnings','nfcWerror','nfcClear'])$(id).disabled=locked;
 $('nfcBuildMode').disabled=locked||files.size<2;
 if(files.size<2)$('nfcBuildMode').value='related';
 $('nfcEntry').disabled=locked||!hasSource||files.size<2;
 $('nfcCheck').disabled=locked||!supported()||!hasSource;
 refreshPrograms(locked);
 $('nfcStop').disabled=!busy;$('nfcDownload').disabled=locked||!report;
 $('nfcBuildHelp').textContent=files.size<2?'Build mode is automatic for one file. Upload multiple files to choose a build mode.':$('nfcBuildMode').value==='independent'?'Only the selected source and uploaded headers are included. Other source files are excluded.':'All uploaded sources are compiled and linked together. The project must have one main().';
 $('nfcEntryHelp').textContent=hasSource?(files.size===1?'The only source file is selected automatically. Upload more files to enable this selector.':'Select an uploaded source file containing main().'):(files.size?'Only headers are loaded. Add a '+(language==='C'?'.c':'.cpp, .cc or .cxx')+' source file.':'Upload source files above, then select the file containing main().');
 $('nfcActionHelp').textContent=!hasSource?'Check project needs a loaded source file. Stop is available during checking; Download report is available after a check.':busy?'Checking now. Stop check is available.':report?'Check complete. You can download the report or check again. Stop is inactive because no check is running.':'Ready to check. Stop is available during checking; Download report becomes available after a check.';
}
function invalidate(){report=null;$('nfcDiagnostics').replaceChildren();$('nfcReport').textContent='Files or settings changed. Check the project again.';controls();saveWorkspace();}
function show(path,line){preview=path;$('nfcPreviewName').textContent=path+(line?' · line '+line:'');$('nfcPreview').textContent=files.get(path)||'';if(line){$('nfcPreview').scrollTop=Math.max(0,(line-3)*21);$('nfcPreview').focus();}renderList();}
function renderList(){const list=$('nfcFileList');list.replaceChildren();for(const [path,text]of files){const li=document.createElement('li'),view=document.createElement('button'),remove=document.createElement('button');view.type=remove.type='button';view.textContent=path+' · '+encoder.encode(text).length+' bytes';view.dataset.selected=String(path===preview);view.addEventListener('click',()=>show(path));remove.textContent='Remove';remove.setAttribute('aria-label','Remove '+path);remove.disabled=busy||loading;remove.addEventListener('click',()=>{files.delete(path);if(preview===path){preview='';$('nfcPreview').textContent='';$('nfcPreviewName').textContent='';}invalidate();render();});li.append(view,remove);list.append(li);}}
function render(){
 const previous=$('nfcEntry').value,candidates=[...files.keys()].filter(source);$('nfcEntry').replaceChildren();
 if(!candidates.length){const option=document.createElement('option');option.value='';option.textContent='Choose a source file first';$('nfcEntry').append(option);}
 for(const path of candidates){const option=document.createElement('option');option.value=option.textContent=path;$('nfcEntry').append(option);}
 if(candidates.includes(previous))$('nfcEntry').value=previous;
 else if(candidates.length)$('nfcEntry').value=candidates.find(path=>/\bmain\s*\(/.test(files.get(path)))||candidates[0];
 renderList();controls();
}
async function loadSelection(event){
 const selected=Array.from(event.target.files||[]);if(!selected.length)return;
 loading=true;controls();let added=0;const errors=[],imports=[];
 try{
  for(const file of selected){
   try{
    const filename=/\.txt$/i.test(file.name)?file.name.replace(/\.txt$/i,language==='C'?'.c':'.cpp'):file.name;
    if(!/^[A-Za-z0-9_][A-Za-z0-9_. -]*\.(c|cpp|cc|cxx|h|hpp|hh|hxx)$/i.test(filename)||filename.length>120)throw Error('Select C/C++ source or header files with supported filenames.');
    if(language==='C'&&!/\.(c|h)$/i.test(filename))throw Error('Use the C++ checker for C++ files.');
    if([...files.keys()].some(name=>name.toLowerCase()===filename.toLowerCase()))throw Error('Already loaded. Remove it before replacing.');
    if(file.size>65536)throw Error('Maximum 64 KB per project.');
    const text=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
    if(text.includes('\0'))throw Error('Binary/NUL content is not supported.');
    if(files.size>=20||[...files.values()].reduce((n,t)=>n+encoder.encode(t).length,encoder.encode(text).length)>65536)throw Error('Maximum 20 files and 64 KB total.');
    files.set(filename,text);added++;if(filename!==file.name)imports.push(file.name+' imported as '+filename);
   }catch(error){errors.push(file.name+': '+error.message);}
  }
  if(added)invalidate();
  status(files.size+' files selected.'+(imports.length?' '+imports.join('; ')+'.':'')+(errors.length?' Skipped '+errors.join(' '):' Check compiles and links without running.'));
 }finally{
  loading=false;render();
  if(!preview&&files.size)show($('nfcEntry').value||files.keys().next().value);
 }
}
for(const id of ['nfcFiles']){
 $(id).addEventListener('click',event=>{if(!busy&&!loading)event.currentTarget.value='';});
 $(id).addEventListener('change',loadSelection);
}
$('nfcEntry').addEventListener('change',()=>{if(files.has($('nfcEntry').value))show($('nfcEntry').value);});

function diagnostics(data){const list=$('nfcDiagnostics');list.replaceChildren();for(const d of data||[]){const li=document.createElement('li');li.dataset.severity=d.severity;const text=`${d.file}:${d.line}:${d.column} — ${d.severity}: ${d.message}`;if(files.has(d.file)){const button=document.createElement('button');button.type='button';button.textContent=text;button.addEventListener('click',()=>show(d.file,d.line));li.append(button);}else li.textContent=text;list.append(li);}}
function finish(state,message,data={}){if(!busy)return;busy=false;clearTimeout(timer);if(state==='stopped'||state==='time_or_resource_limit'||state==='runner_error'){worker?.terminate();worker=null;}clearTimeout(idleTimer);if(worker)idleTimer=setTimeout(()=>{worker?.terminate();worker=null;},120000);const summary=state==='success'?message:(message||'Build failed.').split(/\r?\n/)[0];report={...report,status:state,durationMs:Math.round(performance.now()-started),diagnostics:data.diagnostics||report.diagnostics||[],stderr:data.stderr||report.stderr||'',message};diagnostics(report.diagnostics);$('nfcReport').textContent=message+'\n\n'+report.stderr+'\n\nCompiler: Clang 22.1.8 / wasm32-wasi\nSettings: '+JSON.stringify(report.options)+'\nFiles: '+report.files.map(f=>f.path).join(', ');status(summary+' · '+report.durationMs+' ms · program not executed');archiveReport();renderList();controls();saveWorkspace();}
$('nfcCheck').addEventListener('click',()=>{if(busy||loading||!supported())return;try{if(NativePrograms.definitions(files.get($('nfcEntry').value)||'').length>1){processPrograms(false);return;}}catch(error){status(error.message);return;}const entry=$('nfcEntry').value;if(!files.has(entry))return;busy=true;started=performance.now();report={name:$('nfcTitle').value.trim()||'Project check',language,entryPath:entry,createdAt:new Date().toISOString(),files:[...files].filter(([path])=>$('nfcBuildMode').value!=='independent'||path===entry||!source(path)).map(([path,contents])=>({path,contents})),options:{buildMode:$('nfcBuildMode').value,standard:$('nfcStandard').value,profile:'debug',warnings:$('nfcWarnings').value,warningsAsErrors:$('nfcWerror').checked,optimizationReport:false},clientReported:true,executed:false};controls();renderList();status('Preparing browser compiler…');clearTimeout(idleTimer);timer=setTimeout(()=>finish('time_or_resource_limit','Check timed out. Stop or retry after checking your connection.'),120000);try{worker??=new Worker('/portal/assets/native-wasm-worker.js?v=20261122-terminal13');worker.onmessage=event=>{if(!busy)return;const d=event.data;if(d.type==='progress'){status(d.text);return;}if(d.type==='compiling'){status(report.options.buildMode==='independent'?'Checking selected source with uploaded headers…':'Compiling and linking related source files…');clearTimeout(timer);timer=setTimeout(()=>finish('time_or_resource_limit','Compilation time limit reached.'),60000);}if(d.type==='diagnostics'){report.diagnostics=d.diagnostics;report.stderr=(d.stderr||'').slice(0,65536);diagnostics(d.diagnostics);}if(d.type==='done')finish(d.status,d.status==='success'?(report.options.buildMode==='independent'?'Build passed — selected source compiled and linked.':'Build passed — related files compiled and linked.'):d.message||'Build failed.',{...d,stderr:(d.stderr||'').slice(0,65536)});};worker.onerror=event=>{event.preventDefault();finish('runner_error','Browser compiler failed: '+event.message);};worker.postMessage({source:files.get(entry),language,options:report.options,mode:'check',entryPath:entry,files:report.files,buffer:new SharedArrayBuffer(4112)});}catch(error){finish('runner_error',error.message);}});

async function processPrograms(execute=true,resumeKind=null){
 if(busy||loading||!supported())return;
 const entry=$('nfcEntry').value;if(!files.has(entry))return;
 let mains;try{mains=NativePrograms.definitions(files.get(entry));}catch(error){status(error.message);return;}
 if(!mains.length){status('No top-level main() definition found in the selected source.');return;}
 if(mains.length>20){status('Maximum 20 main() programs per run.');return;}
 const runMode=$('nfcRunMode').value;
 let plan=runMode==='single'?[Number($('nfcProgram').value)]:[...$('nfcProgramChoices').querySelectorAll('input:checked')].map(input=>Number(input.value));
 const previousReport=resumeKind?report:null;
 if(previousReport){execute=previousReport.action==='run';plan=resumeKind==='retry'?previousReport.programs.filter(p=>p.status!=='success').map(p=>p.number-1):previousReport.selectedPrograms.filter(n=>!previousReport.programs.some(p=>p.number===n&&p.status==='success')).map(n=>n-1);}
 if(!plan.length||plan.some(index=>!Number.isInteger(index)||index<0||index>=mains.length)){status('Select at least one available program.');return;}
 const stdin=$('nfcProgramInput').value;if(encoder.encode(stdin).length>32768){status('Maximum 32 KB of program input.');return;}
 busy=true;batchRunning=true;batchStopped=false;clearTimeout(idleTimer);worker?.terminate();worker=null;
 const runStarted=performance.now();
 report={name:$('nfcTitle').value.trim()||'Sequential programs',language,entryPath:entry,createdAt:new Date().toISOString(),files:[...files].filter(([path])=>$('nfcBuildMode').value!=='independent'||path===entry||!source(path)).map(([path,contents])=>({path,contents})),options:{buildMode:$('nfcBuildMode').value,standard:$('nfcStandard').value,warnings:$('nfcWarnings').value,warningsAsErrors:$('nfcWerror').checked},action:execute?'run':'check',runMode,selectedPrograms:plan.map(index=>index+1),programs:[],clientReported:true,executed:false};
 if(previousReport){report.selectedPrograms=previousReport.selectedPrograms;report.programs=previousReport.programs.filter(p=>!plan.includes(p.number-1));}
 report.status='running';report.compiler='Clang 22.1.8 / WASI';report.sourceSnapshot=report.files;
 $('nfcDiagnostics').replaceChildren();controls();renderList();
 function renderPrograms(){renderProgress();saveWorkspace();
  $('nfcReport').textContent=report.programs.map(program=>'Program '+program.number+' (main at line '+program.line+') — '+program.status+'\nOutput:\n'+(program.stdout||'(no output)')+(program.stderr?'\nErrors:\n'+program.stderr:'')+(program.message?'\n'+program.message:'')+'\n').join('\n');
 }
 try{
  for(const [position,index] of plan.entries()){
   if(batchStopped)break;
   const memoryId=await programInputKey(entry,index);
   const remembered=$('nfcReuseInputs').checked?inputMemory[memoryId]:null;
   const programStdin=stdin||remembered?.initial||'';
   const rememberedInputs=stdin?[]:(remembered?.chunks||[]);
   if(remembered)$('nfcInputMemoryStatus').textContent='Reusing remembered input for program '+(index+1)+'. Additional input will be requested if needed.';
   report.currentProgram=index+1;report.currentState='compiling';renderProgress();status('Program '+(index+1)+' ('+(position+1)+' of '+plan.length+'): compiling…');
   const result=await new Promise(resolve=>{
    let settled=false,localWorker,remaining=5000,activeAt=0,inputLog=[];
    const inputBuffer=new SharedArrayBuffer(32784);
    const arm=()=>{activeAt=performance.now();clearTimeout(timer);timer=setTimeout(()=>done({status:'timeout',message:'Program exceeded the 5-second execution limit.',executed:true}),remaining);};
    const done=data=>{if(settled)return;settled=true;activeInput=null;$('nfcInputPanel').hidden=true;clearTimeout(timer);localWorker?.terminate();worker=null;batchResolve=null;resolve({...data,input:programStdin,interactiveInputs:inputLog});};
    batchResolve=done;
    timer=setTimeout(()=>done({status:'compile_timeout',message:'Compilation deadline reached.',executed:false}),120000);
    try{
     localWorker=new Worker('/portal/assets/native-wasm-worker.js?v=20261122-terminal13');worker=localWorker;
     localWorker.onmessage=({data})=>{
      if(data.type==='running'){
       status('Program '+(index+1)+' ('+(position+1)+' of '+plan.length+'): running…');
       liveOutput='';$('nfcLiveOutput').textContent='';report.currentState='running';renderProgress();$('nfcInputPanel').hidden=false;$('nfcInputControls').hidden=true;arm();
      }else if(data.type==='output'){
       liveOutput=(liveOutput+data.text).slice(-65536);$('nfcLiveOutput').textContent=liveOutput;
      }else if(data.type==='input_needed'){
       remaining=Math.max(1,remaining-(performance.now()-activeAt));clearTimeout(timer);activeInput=inputBuffer;
       report.currentState='waiting for input';renderProgress();saveWorkspace();
       $('nfcInputPanel').hidden=false;$('nfcInputControls').hidden=false;$('nfcLiveOutput').textContent=liveOutput;$('nfcLiveInput').focus();status('Program '+(index+1)+': waiting for input.');
      }else if(data.type==='input_replayed'){
       if(data.input!==undefined)inputLog.push(data.input);
      }else if(data.type==='input_resumed'){
       if(data.input!==undefined)inputLog.push(data.input);activeInput=null;$('nfcInputControls').hidden=true;report.currentState='running';renderProgress();$('nfcInputPanel').hidden=false;arm();
      }else if(data.type==='done')done(data);
     };
     localWorker.onerror=event=>{event.preventDefault();done({status:'runner_error',message:event.message,executed:false});};
     localWorker.postMessage({mode:execute?'run_main':'check_main',programIndex:index,language,entryPath:entry,files:report.files,options:report.options,stdin:programStdin,rememberedInputs,inputBuffer});
    }catch(error){done({status:'runner_error',message:error.message,executed:false});}
   });
   if(execute&&result.executed&&(programStdin||result.interactiveInputs?.length)&&encoder.encode(programStdin+(result.interactiveInputs||[]).join('')).length<=32768)rememberInput(memoryId,programStdin,result.interactiveInputs||[]);
   report.programs.push({...result,number:index+1,line:mains[index].line});
   report.executed=report.executed||!!result.executed;renderPrograms();
  }
 }finally{
  busy=false;batchRunning=false;clearTimeout(timer);batchResolve=null;worker?.terminate();worker=null;
  report.status=batchStopped?'stopped':report.programs.every(program=>program.status==='success')?'success':'completed_with_errors';
  report.durationMs=Math.round(performance.now()-runStarted);delete report.currentProgram;delete report.currentState;renderProgress();archiveReport();saveWorkspace();
  status((batchStopped?'Stopped. ':'Finished. ')+report.programs.length+' of '+plan.length+' programs processed. See output below.');
  renderList();controls();
 }
}
$('nfcRetry').addEventListener('click',()=>processPrograms(true,'retry'));
$('nfcContinue').addEventListener('click',()=>processPrograms(true,'continue'));
$('nfcRunPrograms').addEventListener('click',()=>processPrograms(true));
$('nfcStop').addEventListener('click',()=>{
 if(batchRunning){batchStopped=true;batchResolve?.({status:'stopped',message:'Stopped by user.'});}
 else finish('stopped','Check stopped.');
});
$('nfcClear').addEventListener('click',()=>{if(busy||loading)return;if(files.size&&!confirm('Clear all selected project files?'))return;files.clear();$('nfcFiles').value='';preview='';$('nfcPreview').textContent='';$('nfcPreviewName').textContent='';invalidate();render();status('Choose source files to begin.');});
for(const id of ['nfcRunMode','nfcProgram','nfcProgramInput','nfcEntry','nfcBuildMode','nfcStandard','nfcWarnings','nfcWerror','nfcTitle'])$(id).addEventListener('change',invalidate);

const savedFields=['nfcReuseInputs','nfcTitle','nfcEntry','nfcBuildMode','nfcStandard','nfcWarnings','nfcWerror','nfcRunMode','nfcProgram','nfcProgramInput'];
function renderProgress(){
 const list=$('nfcProgress'),terminal=$('nfcInputPanel');terminal.remove();list.replaceChildren();
 const numbers=report?.selectedPrograms||availablePrograms.map((_,i)=>i+1);
 for(const number of numbers){const result=report?.programs?.find(p=>p.number===number),li=document.createElement('li'),button=document.createElement('button');button.type='button';button.className='ui-secondary-action';const state=report?.currentProgram===number?report.currentState:result?.status||'not started';button.textContent='Program '+number+' — '+state;button.addEventListener('click',()=>{const line=availablePrograms[number-1]?.line;show($('nfcEntry').value,line);if(result)$('nfcReport').textContent=JSON.stringify(result,null,2);});li.append(button);if(report?.currentProgram===number){li.append(terminal);terminal.querySelector('#nfcTerminalHeading').textContent='Program '+number+' terminal';terminal.querySelector('#nfcTerminalState').textContent=report.currentState||'Running';}list.append(li);}if(!terminal.parentNode){terminal.hidden=true;list.after(terminal);}
}
function saveWorkspace(){
 if(restoring)return;
 try{const fields=Object.fromEntries(savedFields.map(id=>[id,$(id).type==='checkbox'?$(id).checked:$(id).value]));const choices=[...$('nfcProgramChoices').querySelectorAll('input:checked')].map(input=>input.value);localStorage.setItem(storageKey,JSON.stringify({version:1,files:[...files],fields,choices,preview,report,history,reportText:$('nfcReport').textContent,status:$('nfcStatus').textContent}));$('nfcStorageStatus').textContent='Workspace and practice history saved on this device for this account. Results are not teacher-verified grades.';}catch(error){$('nfcStorageStatus').textContent='Workspace could not be saved: browser storage is unavailable or full. Download your report before leaving.';}
}
function renderHistory(){const list=$('nfcHistory');list.replaceChildren();history.forEach(item=>{const li=document.createElement('li'),button=document.createElement('button');button.type='button';button.className='ui-secondary-action';button.textContent=item.createdAt+' — '+item.name+' — '+item.status;button.addEventListener('click',()=>{$('nfcReport').textContent=JSON.stringify(item,null,2);});li.append(button);list.append(li);});}
function archiveReport(){if(!report)return;history=[JSON.parse(JSON.stringify(report)),...history].slice(0,10);renderHistory();}
function restoreWorkspace(){
 restoring=true;
 try{const raw=localStorage.getItem(storageKey);if(!raw)return;const state=JSON.parse(raw);if(state.version!==1||!Array.isArray(state.files)||state.files.length>20)return;let bytes=0;for(const pair of state.files){if(!Array.isArray(pair)||pair.length!==2||typeof pair[0]!=='string'||typeof pair[1]!=='string')throw Error('Invalid saved workspace');bytes+=encoder.encode(pair[1]).length;}if(bytes>65536)throw Error('Saved workspace too large');files.clear();state.files.forEach(([name,text])=>files.set(name,text));
 for(const id of savedFields)if(id!=='nfcEntry'&&id!=='nfcProgram'&&state.fields?.[id]!==undefined){if($(id).type==='checkbox')$(id).checked=!!state.fields[id];else $(id).value=state.fields[id];}
 render();if(files.has(state.fields?.nfcEntry)){$('nfcEntry').value=state.fields.nfcEntry;controls();}
 if(state.fields?.nfcProgram!==undefined)$('nfcProgram').value=state.fields.nfcProgram;
 for(const input of $('nfcProgramChoices').querySelectorAll('input'))input.checked=state.choices?.includes(input.value)??true;
 report=state.report||null;history=Array.isArray(state.history)?state.history.slice(0,10):[];
 if(report?.status==='running'){report.status='interrupted';delete report.currentProgram;delete report.currentState;}
 $('nfcReport').textContent=state.reportText||'Restored workspace.';if(files.has(state.preview))show(state.preview);renderProgress();renderHistory();controls();$('nfcStatus').textContent=report?.status==='interrupted'?'Restored after interruption. Continue remaining programs restarts the interrupted program; successful programs are preserved.':'Restored '+files.size+' files and saved selections. The browser file picker is empty, but your loaded source contents are available.';
 }catch(error){$('nfcStorageStatus').textContent='Saved workspace could not be restored.';}finally{restoring=false;}
}
function sendInput(end){if(!activeInput)return;const bytes=encoder.encode($('nfcLiveInput').value+'\n');if(bytes.length>32768){status('Input must be at most 32 KB.');return;}const header=new Int32Array(activeInput,0,4);new Uint8Array(activeInput,16).set(bytes);Atomics.store(header,1,bytes.length);Atomics.store(header,0,end?2:1);Atomics.notify(header,0);activeInput=null;$('nfcLiveInput').value='';$('nfcInputControls').hidden=true;}
$('nfcSendInput').addEventListener('click',()=>sendInput(false));$('nfcEndInput').addEventListener('click',()=>sendInput(true));
$('nfcForgetInputs').addEventListener('click',()=>{inputMemory={};try{localStorage.removeItem(inputMemoryKey);$('nfcInputMemoryStatus').textContent='Remembered program inputs cleared.';}catch{$('nfcInputMemoryStatus').textContent='Could not clear browser storage.';}});
$('nfcClearHistory').addEventListener('click',()=>{history=[];renderHistory();saveWorkspace();});
root.addEventListener('change',event=>{if(event.target.id==='nfcLiveInput')return;renderProgress();saveWorkspace();});root.addEventListener('input',event=>{if(event.target.id!=='nfcLiveInput')saveWorkspace();});
$('nfcDownload').addEventListener('click',()=>{if(!report)return;const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'})),link=document.createElement('a');link.href=url;link.download=language.toLowerCase()+'-project-check.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});window.addEventListener('pagehide',()=>{saveWorkspace();worker?.terminate();clearTimeout(timer);clearTimeout(idleTimer);});render();restoreWorkspace();if(!supported())status('Browser checking requires HTTPS and cross-origin isolation. Use your portal HTTPS address.');
})();
