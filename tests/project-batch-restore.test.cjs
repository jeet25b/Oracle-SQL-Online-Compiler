const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const template=fs.readFileSync('templates/teacher-project-runner.html','utf8');
const start=template.indexOf('async function restoreProjectBatchSelection(');
const source=template.slice(start,template.indexOf('async function restoreFileCheckBase',start));
const batch=[{id:1,status:'completed',nextIndex:4},{id:2,status:'paused',nextIndex:2},{id:13,status:'queued',nextIndex:0}];
async function restore(saved,draft,items=batch){
 const calls=[],initial={id:13,batchRuns:items,readOnlyReport:false};
 const context={assessmentContext:null,sessionStorage:{getItem:()=>JSON.stringify(saved)},
 fetch:async(url,options)=>{calls.push({url,options});return {}},
 jsonResponse:async()=>({id:Number(calls.at(-1).url.split('/').at(-1)),statements:['SELECT 1 FROM dual;'],results:[{status:'success'}]})};
 vm.createContext(context);vm.runInContext(source,context);
 return {result:await context.restoreProjectBatchSelection(initial,draft),calls};
}
test('refresh fetches saved file results instead of last queued upload',async()=>{
 const {result,calls}=await restore({runId:1});assert.equal(result.id,1);assert.equal(result.results.length,1);
 assert.equal(calls[0].options.cache,'no-store');assert.equal(calls[0].options.method,undefined);
});
test('refresh falls back to paused file and restores correction draft selection',async()=>{
 assert.equal((await restore(null)).result.id,2);
 assert.equal((await restore(null,{runId:1})).result.id,1);
});
test('unrelated saved selection cannot load another batch',async()=>{
 assert.equal((await restore({runId:999})).result.id,2);
});
test('completed results restored when later files are queued',async()=>{
 assert.equal((await restore(null,null,[batch[0],batch[2]])).result.id,1);
});
