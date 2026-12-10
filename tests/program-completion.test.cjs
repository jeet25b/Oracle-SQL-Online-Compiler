const test=require('node:test'),assert=require('node:assert/strict');
const core=require('../online-oracle-compiler/workspace-core.js');
const sql="create or replace trigger trg_check_salary before insert or update on employee for each row begin if :new.salary < 0 then raise_application_error(-20001, 'Salary cannot be negative'); end if; end;";
test('compact and formatted triggers complete only at standalone slash',()=>{
 for(const body of [sql,core.format(sql),'-- comment\n'+sql,sql.replace(/ /g,'\n')]){
  assert.equal(core.programComplete(body),false);
  assert.equal(core.programComplete(body+'\n/'),true);
  assert.equal(core.pastedBatch(body+'\n/').commands.length,1);
 }
 assert.equal(core.programComplete(sql+' /'),false);
});
test('slash inside multiline data or comments cannot submit incomplete program',()=>{
 assert.equal(core.programComplete("create trigger t before update on emp begin p(q'[\n/\n]');"),false);
 assert.equal(core.programComplete('create trigger t before update on emp begin /*\n/\n*/ null;'),false);
 assert.equal(core.programComplete('select 1 from dual;'),null);
});
