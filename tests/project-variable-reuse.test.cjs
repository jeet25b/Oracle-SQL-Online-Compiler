const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const template = fs.readFileSync('templates/teacher-project-runner.html', 'utf8');
const source = template.slice(template.indexOf('function projectVariableKey('), template.indexOf('function showRun('));
function setup(storage = new Map(), user = '1') {
  const labels = [];
  const children = [];
  const context = {
    projectVariableStorageKey: `project-variable-values:${user}`, projectVariableMemory: Object.create(null),
    variableFields: { querySelectorAll: () => labels, append: (...items) => children.push(...items) },
    localStorage: {getItem: key => storage.get(key), setItem: (key, value) => storage.set(key, value), removeItem: key => storage.delete(key)},
    document: {createElement: () => ({addEventListener(event, fn) {this[event] = fn;}})},
    resume: {insertAdjacentElement: (position, item) => children.push(item)},
    saveCheckDraft() {},
  };
  vm.createContext(context); vm.runInContext(source, context);
  return {context, labels, children};
}
function field(kind, name) {
  const input = {value: ''}, select = kind === 'bind' ? {value: 'VARCHAR2'} : null;
  return {dataset: {kind, name}, querySelector: tag => tag === 'input' ? input : select};
}
test('new files and reloads reuse matching names and bind types without crossing accounts or variable kinds', () => {
  const storage = new Map();
  const first = setup(storage);
  first.context.rememberProjectVariables([{kind: 'substitution', name: 'EMP_ID', value: '101', datatype: 'VARCHAR2'}, {kind: 'bind', name: 'SALARY', value: '5000', datatype: 'NUMBER'}]);
  const next = setup(storage);
  next.labels.push(field('substitution', 'emp_id'), field('bind', 'salary'), field('bind', 'EMP_ID'), field('substitution', 'CITY'));
  next.context.fillProjectVariables();
  assert.equal(next.labels[0].querySelector('input').value, '101');
  assert.equal(next.labels[1].querySelector('input').value, '5000');
  assert.equal(next.labels[1].querySelector('select').value, 'NUMBER');
  assert.equal(next.labels[2].querySelector('input').value, '');
  assert.equal(next.labels[3].querySelector('input').value, '');
  const other = setup(storage, '2'); other.labels.push(field('substitution', 'EMP_ID'));
  other.context.fillProjectVariables(); assert.equal(other.labels[0].querySelector('input').value, '');
});
test('edits replace remembered values, preserve other variables, and clear removes saved values and visible fields', () => {
  const storage = new Map(), {context, labels, children} = setup(storage);
  context.rememberProjectVariables([{kind: 'bind', name: 'ID', value: '1', datatype: 'NUMBER'}, {kind: 'substitution', name: 'CITY', value: 'Delhi', datatype: 'VARCHAR2'}]);
  context.rememberProjectVariables([{kind: 'bind', name: 'id', value: '2', datatype: 'NUMBER'}]);
  labels.push(field('bind', 'ID'), field('substitution', 'CITY')); context.fillProjectVariables();
  assert.equal(labels[0].querySelector('input').value, '2'); assert.equal(labels[1].querySelector('input').value, 'Delhi');
  context.appendProjectVariableReuseControls(); children[1].click();
  assert.equal(storage.size, 0); assert.equal(labels[0].querySelector('input').value, '');
  assert.equal(labels[0].querySelector('select').value, 'VARCHAR2');
});
test('blocked or malformed browser storage does not prevent variable entry or reuse in the current page', () => {
  const {context, labels} = setup(new Map([['project-variable-values:1', '{bad json']]));
  assert.doesNotThrow(() => context.fillProjectVariables());
  context.localStorage = {getItem() {throw Error('blocked');}, setItem() {throw Error('blocked');}};
  context.rememberProjectVariables([{kind: 'substitution', name: 'ID', value: '', datatype: 'VARCHAR2'}]);
  labels.push(field('substitution', 'ID')); labels[0].querySelector('input').value = 'old';
  context.fillProjectVariables(); assert.equal(labels[0].querySelector('input').value, '');
});
test('continue remembers and submits the same collected values; storage is scoped to the signed-in user', () => {
  assert.match(template, /project-variable-values:\{\{ request.user.pk \}\}/);
  assert.match(template, /const rememberedVariables=collectProjectVariables\(\);rememberProjectVariables\(rememberedVariables\)/);
  assert.match(template, /variables:rememberedVariables/);
});
