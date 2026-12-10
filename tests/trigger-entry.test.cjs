const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const root=path.resolve(__dirname,'..');
const assist=require('../online-oracle-compiler/editor-assist.js');
const source=fs.readFileSync(path.join(root,'app.js'),'utf8');
const start=source.indexOf('function oldCommentOnly(');
const end=source.indexOf("document.querySelector('#cliOutput').addEventListener('keydown'",start);
const context={};vm.createContext(context);vm.runInContext(source.slice(start,end),context);
const trigger="create trigger prevent_salary_decrease\nbefore update on employee\nfor each row\nbegin\nif :NEW.salary < :OLD.salary\nthen Raise_Application_error(-20001, 'Salary cannot be decreased!');";
test('trigger Enter waits for slash after internal and final semicolons',()=>{
 for(const prefix of ['', '-- comment\n']){
  assert.equal(context.isSqlPlusInputComplete(prefix+trigger),false);
  assert.equal(context.isSqlPlusInputComplete(prefix+trigger+'\nend if;\nend;'),false);
  assert.equal(context.isSqlPlusInputComplete(prefix+trigger+'\nend if;\nend;\n/'),true);
 }
 assert.equal(context.isSqlPlusInputComplete('select * from employee;'),true);
 assert.equal(context.isSqlPlusInputComplete('begin null; end;'),true);
});
test('error procedure colors signed code and message without coloring ordinary strings red',()=>{
 const tokens=assist.syntaxTokens(trigger);
 for(const text of ['-','20001'])assert.equal(tokens.find(t=>t.text===text).syntax,'number');
 assert.equal(tokens.find(t=>t.kind==='literal').syntax,'error-message');
 assert.equal(assist.syntaxTokens("select 'ordinary' from dual").find(t=>t.kind==='literal').syntax,'string');
});

test('misspelled trigger header does not execute at an internal semicolon',()=>{
 for(const typo of ['tigger','triger','triggr']){
  const draft=trigger.replace('create trigger','create '+typo);
  assert.equal(context.isSqlPlusInputComplete(draft),false);
  assert.match(assist.diagnostics(draft)[0].message,/TRIGGER/);
  const core=require('../online-oracle-compiler/workspace-core.js');
  assert.equal(core.pastedBatch(draft+'\n').commands.length,0);
 }
});
