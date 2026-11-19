const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const source=fs.readFileSync('online-oracle-compiler/oracle-sql-ide.js','utf8').replace(/\r\n/g,'\n');
const statusCode=source.slice(source.indexOf('  let statusRequest = null;'),source.indexOf('  function updateEditorCursorPosition()'));
function statusHarness(){
 let release;const applied=[],warnings=[];
 const context=vm.createContext({oracleStatusGeneration:1,manualOracleDisconnect:false,navigatorCacheId:'',connectionProblem:null,sessionUI:null,
  fetch:()=>new Promise(resolve=>{release=resolve;}),AbortSignal,
  setStatus(active){applied.push(active);context.oracleStatusGeneration++;},showConnectionProblem:message=>warnings.push(message),clearConnectionProblem(){},updateDatabaseVersion(){},
  $:()=>({textContent:'',classList:{contains:()=>true}}),showToast(){},window:{location:{replace(){}}}});
 vm.runInContext(statusCode,context);
 return {context,applied,warnings,run:()=>vm.runInContext('refreshStatus()',context),
  finish:data=>release({ok:true,status:200,json:async()=>data})};
}
test('late disconnected status cannot overwrite a newer successful connection',async()=>{
 const h=statusHarness(),pending=h.run();
 h.context.oracleStatusGeneration++;h.finish({connected:false});
 assert.equal(await pending,null);assert.deepEqual(h.applied,[]);
});
test('late connected status cannot override manual disconnection',async()=>{
 const h=statusHarness(),pending=h.run();
 h.context.manualOracleDisconnect=true;h.finish({connected:true});
 assert.equal(await pending,false);assert.deepEqual(h.applied,[]);
});
test('current status updates both connected and disconnected state',async()=>{
 for(const connected of [true,false]){
  const h=statusHarness(),pending=h.run();h.finish({connected});
  assert.equal(await pending,connected);assert.deepEqual(h.applied,[connected]);assert.deepEqual(h.warnings,[]);
 }
});
test('overlapping metadata refreshes share one active request and merge a follow-up',async()=>{
 const calls=[],releases=[];
 const a=source.indexOf('  let navigatorPendingRefresh = null;'),b=source.indexOf('  async function performDatabaseNavigatorRefresh(',a);
 const context=vm.createContext({performDatabaseNavigatorRefresh:plan=>{calls.push(plan);return new Promise(resolve=>releases.push(resolve));}});
 vm.runInContext(source.slice(a,b),context);
 const first=vm.runInContext("refreshDatabaseNavigator({names:['T']})",context);
 await Promise.resolve();assert.equal(calls.length,1);
 for(let i=0;i<20;i++)vm.runInContext("refreshDatabaseNavigator({names:['V','TR']})",context);
 assert.equal(calls.length,1);
 releases[0]();await new Promise(resolve=>setImmediate(resolve));
 assert.equal(calls.length,2);assert.deepEqual(Array.from(calls[1].names),['V','TR']);
 releases[1]();await first;
});

test('reconnection clears the obsolete disconnected notice below the terminal',()=>{
 const a=source.indexOf('  function setStatus('),b=source.indexOf('\n  }\n',a)+5;
 const nodes=new Map();
 function $(key){
  if(!nodes.has(key)){
   const classes=new Set();
   nodes.set(key,{dataset:{},textContent:'',hidden:false,setAttribute(){},removeAttribute(){},
    classList:{contains:part=>classes.has(part),toggle(part,on){on?classes.add(part):classes.delete(part);}}});
  }
  return nodes.get(key);
 }
 $('#terminalPasteNotice').textContent='Database disconnected';
 const context=vm.createContext({$,oracleStatusGeneration:0,manualOracleDisconnect:false,terminalQueue:null,disconnectedPasteUsed:true,
 sessionUI:null,navigatorColumnState:new Map(),objectRows:[],renderDatabaseObjects(){},restoreNavigatorObjects:()=>true,
 refreshDatabaseNavigator(){},resumeSavedTerminalQueue(){},stopTerminalBatch(){}});
 vm.runInContext(source.slice(a,b),context);
 context.setStatus(true,'Connected · Oracle');
 assert.equal($('#terminalPasteNotice').hidden,true);
 assert.equal($('#terminalPasteNotice').textContent,'');
 assert.equal($('#terminalStatus').textContent,'Connected to Oracle');
});
