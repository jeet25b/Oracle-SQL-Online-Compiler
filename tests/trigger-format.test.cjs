const test=require('node:test'),assert=require('node:assert/strict');
const core=require('../online-oracle-compiler/workspace-core.js');
const assist=require('../online-oracle-compiler/editor-assist.js');
const source="create or replace trigger trg_check_salary before insert or update on employee for each row begin if :new.salary < 0 then raise_application_error(-20001, 'Salary cannot be negative'); end if; end;\n/";
test('trigger header and nested IF format as structured PL/SQL',()=>{
 const actual=core.format(source);
 const expected="CREATE OR REPLACE TRIGGER trg_check_salary BEFORE\n  INSERT OR UPDATE ON employee\n  FOR EACH ROW\nBEGIN\n  IF :NEW.salary < 0 THEN\n    raise_application_error(-20001, 'Salary cannot be negative');\n  END IF;\nEND;\n/";
 assert.equal(actual,expected);
 assert.equal(core.format(actual),actual);
 const significant=s=>assist.scan(s).tokens.map(t=>t.kind==='word'?t.text.toUpperCase():t.text);
 assert.deepEqual(significant(actual),significant(source));
});
test('nested BEGIN and IF indentation remains balanced',()=>{
 const actual=core.format('create trigger t before update on employee for each row begin begin if x > 0 then null; else null; end if; end; end;\n/');
 assert.match(actual,/BEGIN\n  BEGIN\n    IF x > 0 THEN\n      NULL;\n    ELSE\n      NULL;\n    END IF;\n  END;\nEND;/);
});
