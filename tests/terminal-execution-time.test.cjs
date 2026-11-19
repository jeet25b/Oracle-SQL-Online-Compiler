const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const core = require('../online-oracle-compiler/workspace-core.js');
const source = fs.readFileSync('online-oracle-compiler/oracle-sql-ide.js', 'utf8');
function renderer(style = 'website') {
  const node = () => ({ children: [], style: {}, setAttribute(name,value){this[name]=value;}, append(...items) { this.children.push(...items); } });
  const output = { insertBefore() {}, scrollHeight: 0 };
  const context = { window: { CompilerWorkspace: core }, document: { createElement: node },
    $: selector => selector === '#terminalOutput' ? output : null,
    createTerminalCsvButton:()=>null, outputStyle: style, renderSyntaxHighlight: text => text, renderTable: node, trimTerminalBuffer() {} };
  vm.createContext(context);
  vm.runInContext(source.slice(source.indexOf('  function appendTerminalResult('), source.indexOf('  function connectionDiagnosis(')), context);
  return context.appendTerminalResult;
}
test('execution time follows row feedback in website and SQLCL text output', () => {
  for (const style of ['website', 'sqlplus']) {
    const entry = renderer(style)('SELECT 1 FROM dual', {columns:[{name:'ID'}],rows:[[1]],durationMs:120}, null);
    assert.equal(entry.children.at(-1).textContent, 'Execution time: 120 ms');
    assert.equal(entry.children.at(-1).className, 'terminal-execution-time');
  }
});
test('zero duration and errors are timed, but pending output and unknown duration are not', () => {
  const render = renderer();
  assert.equal(render('BAD SQL', {durationMs:0}, 'Oracle error').children.at(-1).textContent, 'Execution time: 0 ms');
  for (const data of [{pending:true,durationMs:120}, {}, {durationMs:null}, {durationMs:NaN}]) {
    assert.ok(!render('SELECT 1 FROM dual', data, null).children.some(node => node.className === 'terminal-execution-time'));
  }
});


test('response timing distinguishes request latency from statement execution',()=>{
 const entry=renderer()('SELECT 1 FROM dual',{durationMs:291,clientDurationMs:1250,requestTimings:{serverMs:800,statementMs:291,queueMs:0,schemaHistoryMs:200,portalHistoryMs:309}},null);
 const timing=entry.children.at(-1);
 assert.equal(timing.textContent,'Execution time: 291 ms · Response: 1250 ms · History: 200 ms · Activity: 309 ms · Server: 800 ms');
 assert.match(timing['data-theme-tooltip'],/Schema history: 200 ms/);
});
