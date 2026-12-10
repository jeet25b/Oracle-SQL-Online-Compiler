const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
let handler;
const source=fs.readFileSync(path.join(__dirname,'../global-controls.js'),'utf8');
vm.runInNewContext(source.slice(source.indexOf('// Backspace in leading whitespace')),{document:{addEventListener:(type,fn)=>handler=fn},InputEvent:class{}});
function press(value,caret=value.length,options={}){
 const input={value,selectionStart:caret,selectionEnd:caret,matches:()=>true,setRangeText(text,start,end){this.value=this.value.slice(0,start)+text+this.value.slice(end);this.selectionStart=this.selectionEnd=start;},dispatchEvent(){this.changed=true;},...options};
 const event={key:'Backspace',target:input,preventDefault(){this.prevented=true;},stopImmediatePropagation(){}};
 handler(event);return {input,event};
}
test('Backspace returns to previous indentation stop',()=>{
 for(const [before,after] of [['    ','  '],['   ','  '],['  ',''],['\t',''],['\t  ','\t'],['begin\n    ','begin\n  ']]){
  const {input,event}=press(before);assert.equal(input.value,after);assert(event.prevented);assert(input.changed);
 }
 const {input}=press('    IF ready',4);assert.equal(input.value,'  IF ready');
});
test('normal text, selections, and read-only inputs retain native Backspace',()=>{
 for(const [text,options] of [['  salary',{}],['',{ }],['    ',{selectionEnd:2}],['    ',{readOnly:true}],['    ',{disabled:true}]])assert(!press(text,text.length,options).event.prevented);
});
