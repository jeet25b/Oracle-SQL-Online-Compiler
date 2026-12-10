const test=require('node:test'),assert=require('node:assert/strict');
const core=require('../online-oracle-compiler/workspace-core.js');
test('unusual whitespace and invisible separators become spaces',()=>{
 for(const separator of ['\f','\u00a0','\u1680','\u2000','\u200b','\u200c','\u2060','\ufeff','\u0085'])assert.equal(core.clean('date'+separator+'BEFORE'),'date BEFORE');
});
test('trigger keyword boundaries survive cleaning',()=>{
 const source='CREATE OR REPLACE TRIGGER set_joining_date\vBEFORE INSERT ON employee\fFOR EACH ROW\u200bBEGIN\vIF :NEW.DOJ IS NULL THEN\v:NEW.DOJ := SYSDATE;\vEND IF;\vEND;\n/';
 const actual=core.clean(source);
 assert(actual.includes('set_joining_date\n\tBEFORE'));
 assert(actual.includes('THEN\n\t:NEW.DOJ'));
 assert(actual.includes(';\n\tEND IF;\n\tEND;'));
 assert(actual.includes('employee FOR EACH ROW BEGIN'));
 assert.equal(core.clean(actual),actual);
 assert.equal(core.programComplete(actual),true);
 assert.equal(core.clean('BEGIN\r\n\tNULL;\r\nEND;'),'BEGIN\n\tNULL;\nEND;');
});

test('vertical tabs become newline plus tab while existing indentation is preserved',()=>{
 assert.equal(core.clean('BEGIN\vIF ready THEN\vNULL;'),'BEGIN\n\tIF ready THEN\n\tNULL;');
 assert.equal(core.clean('BEGIN\n  IF ready THEN\v    NULL;'),'BEGIN\n  IF ready THEN\n\t    NULL;');
});
