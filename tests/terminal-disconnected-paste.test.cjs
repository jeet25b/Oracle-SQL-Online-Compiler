const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const core=require('../online-oracle-compiler/workspace-core.js');
const source=fs.readFileSync('online-oracle-compiler/oracle-sql-ide.js','utf8').replace(/\r\n/g,'\n');
const slice=(start,end)=>source.slice(source.indexOf(start),source.indexOf(end,source.indexOf(start)));
function setup(connected=false, execute=async()=>({})) {
 const handlers={},windowHandlers={},messages=[],calls=[],storage=new Map();
 const input={value:'',selectionStart:0,selectionEnd:0,readOnly:false,style:{},focus(){},dispatchEvent(){},setSelectionRange(a,b){this.selectionStart=a;this.selectionEnd=b;},setRangeText(text,start,end){this.value=this.value.slice(0,start)+text+this.value.slice(end);this.selectionStart=this.selectionEnd=start+text.length;},addEventListener:(type,fn)=>{handlers[type]=fn;}};
 const nodes={'#openConnection':{dataset:{connected:String(connected)}},'#terminalRun':{disabled:false},'#terminalPasteNotice':{hidden:true,textContent:''},'#terminalStatus':{},'#terminalOutput':{querySelectorAll:()=>[]},'.terminal-substitution':null};
 const context=vm.createContext({terminalInput:input,manualOracleDisconnect:false,terminalSqlBuffer:'SELECT old FROM dual;',terminalQueueKey:'old-queue',terminalTranscriptKey:'transcript',window:{CompilerWorkspace:core,addEventListener:(event,fn)=>{windowHandlers[event]=fn;}},document:{body:{dataset:{loginId:'login-1'}},addEventListener(){}},$:s=>nodes[s],showToast:text=>messages.push(text),sessionStorage:{getItem:key=>storage.get(key)||null,setItem:(key,value)=>storage.set(key,value),removeItem:key=>storage.delete(key)},Event:class{},InputEvent:class{},inputProvenance:{sqlplus:{text:'',sources:[]}},consumeInternalCopy:()=>false,reportCompilerPaste(){},recordPaste(){},markInputMethod(){},sqlplusCleanPaste:{checked:true},normalizePastedSql:core.clean,executionBusy:false,inputSourceRuns:()=>[],sliceInputSourceRuns:()=>[],currentInputMethod:()=>'',editMetrics:{sqlplus:{inputMethods:new Set()}},terminalCommandHistory:[],terminalHistoryIndex:0,terminalHistoryDraft:'',terminalInputIsComplete:sql=>sql.trim().endsWith(';'),advanceTerminalComments:sql=>sql,execute:async sql=>{calls.push(sql);return execute(sql);},setStatus:()=>{},appendTerminalResult(){},setTimeout});
 vm.runInContext(slice('  let terminalQueue = null;',"  document.addEventListener('keydown', event => {")+slice('  function saveTerminalQueue() {','  async function execute(')+slice('  async function runPastedTerminalBatch(',"  terminalInput.addEventListener('paste'")+slice("  terminalInput.addEventListener('paste', (event) => {","  terminalInput.addEventListener('input', (event) => trackManualEdit('sqlplus'"),context);
 return {context,input,nodes,messages,calls,storage,windowHandlers,run:expression=>vm.runInContext(expression,context),paste:text=>handlers.paste({clipboardData:{getData:()=>text},preventDefault(){}})};
}
test('disconnected paste is one draft, repeat paste is blocked, and neither queues SQL',()=>{
 const h=setup();h.paste('SELECT 1 FROM dual;\nSELECT 2 FROM dual;');
 assert.match(h.input.value,/SELECT 1/);assert.equal(h.run('terminalQueue'),null);assert.equal(h.calls.length,0);assert.match(h.messages.at(-1),/nothing will run automatically/);
 const first=h.input.value;h.paste('SELECT 1 FROM dual;');assert.equal(h.input.value,first);assert.match(h.messages.at(-1),/Only one paste/);
 h.input.value='';h.paste('SELECT 3 FROM dual;');assert.equal(h.input.value,'');
});
test('a connected batch runs in order, and a pasted duplicate cannot be appended',async()=>{
 let release;const h=setup(true,()=>new Promise(resolve=>{release=resolve;}));
 const pending=h.run("runPastedTerminalBatch('SELECT 1 FROM dual;\\nSELECT 2 FROM dual;')");await Promise.resolve();
 h.paste('SELECT 1 FROM dual;');assert.match(h.messages.at(-1),/already running or stopping/);
 release({});await new Promise(resolve=>setImmediate(resolve));assert.equal(h.calls.length,2);release({});await pending;
 assert.deepEqual(h.calls,['SELECT 1 FROM dual;','SELECT 2 FROM dual;']);assert.equal(h.run('terminalQueue'),null);
});
test('disconnect and rapid reconnect cannot restart the remaining batch',async()=>{
 let release;const h=setup(true,()=>new Promise(resolve=>{release=resolve;}));
 const pending=h.run("runPastedTerminalBatch('INSERT INTO T VALUES (1);\\nINSERT INTO T VALUES (2);')");await Promise.resolve();
 h.nodes['#openConnection'].dataset.connected='false';h.run('stopTerminalBatch()');h.nodes['#openConnection'].dataset.connected='true';
 release({});await pending;assert.equal(h.calls.length,1);assert.equal(h.input.value,'');assert.equal(h.run('terminalSqlBuffer'),'');assert.equal(h.run('terminalQueue'),null);
});
test('offline draft does not execute merely because the database connects',async()=>{
 const h=setup();await h.run("runPastedTerminalBatch('SELECT 1 FROM dual;')");
 h.nodes['#openConnection'].dataset.connected='true';assert.equal(h.calls.length,0);assert.equal(h.run('terminalQueue'),null);
});

test('automatic disconnect waits, retries the pending command, and completes the buffer',async()=>{
 let attempts=0;
 const h=setup(true,async()=>{
  if (++attempts===1) {
   h.nodes['#openConnection'].dataset.connected='false';
   setTimeout(()=>{h.nodes['#openConnection'].dataset.connected='true';},20);
   return {retryPending:true};
  }
  return {};
 });
 await h.run("runPastedTerminalBatch('INSERT INTO T VALUES (1);\\nINSERT INTO T VALUES (2);')");
 assert.equal(h.calls.length,3);
 assert.equal(h.calls[0],h.calls[1]);
 assert.match(h.calls[2],/VALUES \(2\)/);
 assert.equal(h.run('terminalBatchCancelled'),false);
 assert.equal(h.run('terminalQueue'),null);
});

test('manual disconnect cancels a batch waiting for automatic recovery',async()=>{
 let attempted;
 const started=new Promise(resolve=>{attempted=resolve;});
 const h=setup(true,async()=>{
  h.nodes['#openConnection'].dataset.connected='false';
  attempted();
  return {retryPending:true};
 });
 const pending=h.run("runPastedTerminalBatch('SELECT 1 FROM dual;\\nSELECT 2 FROM dual;')");
 await started;
 h.context.manualOracleDisconnect=true;
 h.run('stopTerminalBatch()');
 await pending;
 assert.equal(h.calls.length,1);
 assert.equal(h.run('terminalQueue'),null);
});

test('scripts above the removed 100,000 character and 500 statement limits are accepted',async()=>{
 const h=setup();const large='x'.repeat(100001);h.paste(large);assert.equal(h.input.value,large);
 h.input.value='';h.nodes['#openConnection'].dataset.connected='true';h.context.script=Array(501).fill('SELECT 1 FROM dual;').join('\n');await h.run('runPastedTerminalBatch(script)');assert.equal(h.calls.length,501);
});

test('logout cancels immediately and does not leave a recoverable execution queue',async()=>{
 let release;const h=setup(true,()=>new Promise(resolve=>{release=resolve;}));
 const pending=h.run("runPastedTerminalBatch('DELETE FROM T;\\nSELECT 1 FROM dual;')");await Promise.resolve();
 h.windowHandlers.click({target:{closest:()=>({id:'logoutBtn'})}});assert.equal(h.context.manualOracleDisconnect,true);
 release({});await pending;assert.equal(h.calls.length,1);assert.equal(h.input.value,'');
 h.storage.set('old-queue','old SQL');h.windowHandlers.pagehide();assert.equal(h.storage.has('old-queue'),false);
});
test('refresh preserves the next index and in-flight request ID; recovery skips completed commands',async()=>{
 let release;const h=setup(true,()=>new Promise(resolve=>{release=resolve;}));
 const pending=h.run("runPastedTerminalBatch('SELECT 1 FROM dual;\\nSELECT 2 FROM dual;')");await Promise.resolve();
 release({});await new Promise(resolve=>setImmediate(resolve));
 h.run("terminalQueue.request={id:'same-request-id',body:'saved-body'}");h.windowHandlers.pagehide();
 const saved=JSON.parse(h.storage.get('old-queue'));assert.equal(saved.index,1);assert.equal(saved.request.id,'same-request-id');assert.equal(saved.loginId,'login-1');assert.equal(h.run('terminalBatchCancelled'),false);
 release({});await pending;assert.equal(JSON.parse(h.storage.get('old-queue')).request.id,'same-request-id');
 const next=setup(true);next.context.saved=saved;await next.run("runPastedTerminalBatch('',saved)");assert.deepEqual(next.calls,['SELECT 2 FROM dual;']);assert.equal(next.storage.has('old-queue'),false);
});

test('recovery waits for connection, then resumes the same login only',async()=>{
 const h=setup(false);h.storage.set('old-queue',JSON.stringify({loginId:'login-1',commands:['SELECT 1 FROM dual;'],remaining:'',index:0}));
 h.context.restoreTerminalCommandHistory=()=>{};h.context.personalTerminalBufferEntries=null;h.context.defaultTerminalBufferEntries=5000;
 vm.runInContext(slice("  try {\n    const saved = JSON.parse(sessionStorage.getItem(terminalQueueKey)",'  // A browser refresh'),h.context);
 assert.equal(h.calls.length,0);assert.ok(h.run('recoveredTerminalQueue'));
 h.nodes['#openConnection'].dataset.connected='true';h.run('resumeSavedTerminalQueue()');await new Promise(resolve=>setImmediate(resolve));assert.equal(h.calls.length,1);
 const other=setup(true);other.storage.set('old-queue',JSON.stringify({loginId:'previous-login',commands:['DELETE FROM T;'],remaining:'',index:0}));other.context.restoreTerminalCommandHistory=()=>{};other.context.personalTerminalBufferEntries=null;other.context.defaultTerminalBufferEntries=5000;
 vm.runInContext(slice("  try {\n    const saved = JSON.parse(sessionStorage.getItem(terminalQueueKey)",'  // A browser refresh'),other.context);assert.equal(other.calls.length,0);assert.equal(other.storage.has('old-queue'),false);
});

test('storage being blocked does not prevent cancellation',()=>{
 const h=setup();h.context.sessionStorage.removeItem=()=>{throw Error('blocked');};assert.doesNotThrow(()=>h.run('saveTerminalQueue();stopTerminalBatch();'));
});

test('buffered batch does not delay completion for a final object refresh',async()=>{
 let h;const refreshes=[];
 h=setup(true,async()=>{
  h.run("terminalQueue.metadataRefresh={full:false,names:['T','TR']}");
  return {};
 });
 h.context.refreshDatabaseNavigator=async plan=>refreshes.push(plan);
 await h.run("runPastedTerminalBatch('CREATE TABLE T (ID NUMBER);\\nINSERT INTO T VALUES (1);')");
 assert.equal(h.calls.length,2);
 assert.equal(refreshes.length,0);
});
