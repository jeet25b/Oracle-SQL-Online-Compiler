const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('online-oracle-compiler/oracle-sql-ide.js','utf8');
const a=source.indexOf('      const refreshPlan=data.metadataRefresh;');
const b=source.indexOf('      return data;',a);
const block=source.slice(a,b);
test('statement completes while its object refresh is still pending, including in a batch',async()=>{
 for(const terminalQueue of [null,{}]){
  let release,started=false,completed=false;
  const refresh=new Promise(resolve=>{release=()=>{completed=true;resolve();};});
  const context=vm.createContext({terminalQueue,data:{metadataRefresh:{names:['T']}},refreshDatabaseNavigator:()=>{started=true;return refresh;}});
  const result=await vm.runInContext('(async()=>{'+block+'return "statement complete";})()',context);
  assert.equal(result,'statement complete');assert.equal(started,true);assert.equal(completed,false);
  release();await refresh;
 }
});
test('statements without metadata changes do not launch an object refresh',async()=>{
 let calls=0;
 const context=vm.createContext({data:{metadataRefresh:{full:false,names:[]}},refreshDatabaseNavigator:()=>calls++});
 await vm.runInContext('(async()=>{'+block+'})()',context);
 assert.equal(calls,0);
});
