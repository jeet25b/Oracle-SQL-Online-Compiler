const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

class Element {
  constructor(tag) { this.tag = tag; this.children = []; this.dataset = {}; this.textContent = ''; this.classList = {add() {}}; }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  setAttribute() {}
  addEventListener() {}
}
function render(results, statements, ignoredEntries = []) {
  const template = fs.readFileSync('templates/teacher-project-runner.html', 'utf8');
  const source = template.slice(template.indexOf('function appendDataTable'), template.indexOf('function showRun'));
  const context = { document: { createElement: tag => new Element(tag) } };
  vm.createContext(context);
  vm.runInContext(source, context);
  const target = new Element('ol');
  target.id = 'projectRunSteps';
  context.renderResults(results, target, statements, ignoredEntries);
  return target;
}
function descendants(node, tag) {
  return node.children.flatMap(child => [ ...(child.tag === tag ? [child] : []), ...descendants(child, tag) ]);
}
test('statement 7 displays SQL immediately below its heading and table instead of CSV', () => {
  const sql = 'SELECT * FROM EMPLOYEE;';
  const root = render([{ index: 6, status: 'success', output: '"EMP_ID"\n"E1001"',
    table: { columns: ['EMP_ID'], rows: [['E1001']], rowCount: 1 } }], Array(6).fill('').concat(sql));
  const item = root.children[0];
  assert.match(item.children.find(child => child.tag === 'strong').textContent, /Statement 7:/);
  assert.equal(descendants(item, 'pre')[0].textContent, sql);
  assert.equal(descendants(root, 'table').length, 1);
  assert.equal(descendants(root, 'pre').length, 1);
  assert.ok(descendants(root, 'td').some(cell => cell.textContent === 'E1001'));
});
test('connection entries are excluded and statement/table values remain literal text', () => {
  const root = render([{ type: 'connection' }, { index: 0, status: 'success', statement: '<script>bad()</script>',
    table: { columns: ['NAME'], rows: [['<img src=x onerror=bad()>']] } }], []);
  assert.equal(root.children.length, 1);
  assert.equal(descendants(root, 'pre')[0].textContent, '<script>bad()</script>');
  assert.ok(descendants(root, 'td').some(cell => cell.textContent === '<img src=x onerror=bad()>'));
});


test('ignored text stays between its surrounding statements, including headings and trailing text', () => {
  const root = render([{index: 0, status: 'success'}, {index: 1, status: 'success'}], ['SELECT 1;', 'SELECT 2;'], [
    {text: 'Q1', beforeStatement: 0},
    {text: '<b>middle</b>', beforeStatement: 1},
    {text: 'end', beforeStatement: 2},
  ]);
  assert.deepEqual(root.children.map(item => item.dataset.status), ['ignored', 'success', 'ignored', 'success', 'ignored']);
  assert.equal(root.children[2].children[0].textContent, '<b>middle</b>');
  assert.equal(root.children[4].children[0].textContent, 'end');
});

test('pending statements do not move later ignored text above completed statements', () => {
  const root = render([{index: 0, status: 'success'}], ['SELECT 1;', 'SELECT 2;'], [{text: 'later', beforeStatement: 2}]);
  assert.equal(root.children[0].dataset.status, 'success');
  assert.equal(root.children.length, 1);
});


test('only the latest result for the paused statement is treated as a failure', () => {
  const template = fs.readFileSync('templates/teacher-project-runner.html', 'utf8');
  const source = template.slice(template.indexOf('function projectRunFailure('), template.indexOf('function showRun('));
  const context = {}; vm.createContext(context); vm.runInContext(source, context);
  const error = {index: 5, status: 'error', error: 'Session lost', inputs: []};
  assert.equal(context.projectRunFailure({status:'paused', nextIndex:5, results:[{index:5,status:'input'}, error]}), error);
  assert.equal(context.projectRunFailure({status:'paused', nextIndex:5, results:[error, {index:5,status:'input'}]}), null);
  assert.equal(context.projectRunFailure({status:'running', nextIndex:5, results:[error]}), null);
});


test('lost sessions require a fresh check while SQL errors allow correction', () => {
  const template = fs.readFileSync('templates/teacher-project-runner.html', 'utf8');
  const source = template.slice(template.indexOf('function projectRunNeedsRestart('), template.indexOf('function showRun('));
  const context = {}; vm.createContext(context); vm.runInContext(source, context);
  const run = error => ({status:'paused', nextIndex:5, results:[{index:5,status:'error',error}]});
  assert.equal(context.projectRunNeedsRestart(run('The SQL*Plus session is no longer on this server worker (restart, expiry, or worker change).')), true);
  assert.equal(context.projectRunNeedsRestart(run('This file schema has expired. Start a new file check.')), true);
  assert.equal(context.projectRunNeedsRestart(run('ORA-12899: value too large')), false);
});

function assessmentResults(run, results) {
  const template = fs.readFileSync('templates/teacher-project-runner.html', 'utf8');
  const source = template.slice(template.indexOf('function assessmentExecutionResults'), template.indexOf('function showRun'));
  const context = {};
  vm.createContext(context);
  vm.runInContext(source, context);
  return context.assessmentExecutionResults(run, results);
}

test('assessment progress hides setup and keeps student SQL, results and original indices', () => {
  const results = [{index: 0, status: 'success', statement: 'CREATE TABLE sample (id NUMBER)'},
    {index: 1, status: 'success', inputMethod: 'setup', statement: 'INSERT INTO sample VALUES (1)'},
    {index: 2, status: 'success', statement: 'SELECT * FROM sample', output: '1'},
    {index: 3, status: 'running'}];
  const visible = assessmentResults({activityKind: 'test', setupStatementCount: 2}, results);
  assert.equal(visible.length, 2);
  assert.equal(visible[0].index, 2);
  assert.equal(visible[0].displayIndex, 0);
  assert.equal(visible[1].displayIndex, 1);
  const root = render(visible, ['', '', 'SELECT * FROM sample', 'SELECT 2 FROM dual']);
  assert.match(root.children[0].children.find(child => child.tag === 'strong').textContent, /Statement 1:/);
  assert.equal(descendants(root, 'pre')[0].textContent, 'SELECT * FROM sample');
  assert.equal(root.children[0].dataset.statementIndex, '2');
  assert.equal(results[2].displayIndex, undefined);
});

test('setup-only assessment has no progress statements and file checks retain all statements', () => {
  const results = [{index: 0, status: 'success'}, {index: 1, status: 'running'}];
  assert.equal(assessmentResults({activityKind: 'test', setupStatementCount: 2}, results).length, 0);
  assert.equal(assessmentResults({activityKind: 'file', setupStatementCount: 0}, results), results);
});


test('live progress retains distinct error details for original SQL and failed corrections', () => {
  const original = "INSERT INTO employee VALUES ('E1007');";
  const corrected = "INSERT INTO employee VALUES ('E1011');";
  const root = render([
    {index: 55, status: 'error', statement: original, error: 'ORA-00001: unique constraint violated'},
    {index: 55, status: 'error', statement: corrected, error: 'ORA-02291: parent key not found <employee>'},
    {index: 55, status: 'error', statement: corrected, error: 'Connection lost <retry>'},
  ], []);
  assert.equal(root.children.length, 3);
  assert.equal(descendants(root.children[0], 'pre')[0].textContent, original);
  assert.equal(descendants(root.children[1], 'pre')[0].textContent, corrected);
  for (const [index, message] of ['unique constraint violated', 'parent key not found <employee>', 'Connection lost <retry>'].entries()) {
    const callout = descendants(root.children[index], 'div').find(node => node.className === 'project-run-error-pro');
    assert.ok(callout, 'each failed attempt has its own error callout');
    const text = node => node.textContent + node.children.map(text).join('');
    assert.ok(text(callout).includes(message));
    assert.equal(descendants(callout, 'employee').length, 0);
  }
});
