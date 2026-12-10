const test=require('node:test'),assert=require('node:assert/strict');
const assist=require('../online-oracle-compiler/editor-assist.js');
test('Enter indents IF and ELSIF conditions before THEN',()=>{
 for(const sql of ['  if :new.salary < :old.salary','  ELSIF salary > 0',"  IF message = 'THEN'",'  IF salary > 0 -- condition']){
  const result=assist.indentation(sql,sql.length);
  assert.equal(result.insert,'\n    ',sql);
  assert.equal(result.caret,sql.length+5);
 }
});
test('completed IF body and END IF retain their indentation',()=>{
 for(const sql of ['  IF ready THEN null;','  END IF;'])assert.equal(assist.indentation(sql,sql.length).insert,'\n  ');
 assert.equal(assist.indentation('  IF ready THEN',15).insert,'\n    ');
});
