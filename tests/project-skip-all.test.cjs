const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const template=fs.readFileSync('templates/teacher-project-runner.html','utf8');
const start=template.indexOf("document.querySelector('#projectSkipAll')?.addEventListener('click',");
const source=template.slice(start,template.indexOf('\n',start));
test('skip all submits current index and explicit automatic skip flag',async()=>{
 let handler,posted;const button={disabled:false,addEventListener:(_,fn)=>handler=fn};
 const context={document:{querySelector:()=>button},activeRun:{id:7,status:'paused',nextIndex:4},
 assessmentContext:null,resume:{disabled:false},csrf:()=>'',errorNode:{},
 fetch:async(url,options)=>{posted=JSON.parse(options.body);return {}},jsonResponse:async()=>({id:7}),showRun(){}};
 vm.runInNewContext(source,context);await handler();
 assert.deepEqual(posted,{skipStatement:true,skipIndex:4,skipIncorrectStatements:true});
 assert.equal(button.disabled,false);assert.equal(context.resume.disabled,false);
 context.assessmentContext={};posted=null;await handler();assert.equal(posted,null);
});
