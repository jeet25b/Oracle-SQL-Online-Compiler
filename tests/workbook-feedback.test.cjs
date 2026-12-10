const test=require('node:test'),assert=require('node:assert/strict');
const core=require('../online-oracle-compiler/workspace-core.js');
const sql='create or replace trigger trg_check_salary before update on employee begin null; end;';
test('worksheet replaces generic success and suppresses row count for CREATE',()=>{
 const data={message:'Statement 1 executed',rowsAffected:0,statementResults:[{statement:sql,message:'Statement 1 executed',rowsAffected:0}]};
 const actual=core.executionFeedback(sql,data);
 assert.equal(actual.message,'Trigger TRG_CHECK_SALARY compiled.');
 assert.equal(actual.rowsAffected,null);
 assert.equal(actual.statementResults[0].message,actual.message);
 assert.equal(data.message,'Statement 1 executed');
 assert.equal(core.executionFeedback('create table employee(id number)',{message:'Statement 1 executed',rowsAffected:0}).message,'Table EMPLOYEE created.');
});
test('worksheet preserves failures and DML results',()=>{
 for(const data of [{error:'compilation failed'},{executionErrors:[{error:'failed'}]}])assert.equal(core.executionFeedback(sql,data),data);
 const dml={message:'1 row updated.',rowsAffected:1};assert.equal(core.executionFeedback('update employee set salary=1',dml),dml);
});
