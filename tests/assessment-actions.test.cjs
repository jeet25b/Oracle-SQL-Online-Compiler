const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const template = fs.readFileSync('templates/teacher-project-runner.html', 'utf8');

test('Run SQL, batch run and draft requests include typed input metadata', async () => {
  const posted = [];
  const context = {
    assessmentContext: {kind: 'test', id: 7}, activeRun: {id: 42},
    csrf: () => 'csrf', jsonResponse: async response => response,
    fetch: async (url, options) => { posted.push(JSON.parse(options.body)); return {}; },
  };
  vm.createContext(context);
  vm.runInContext(template.slice(template.indexOf('async function assessmentAction'), template.indexOf('if(assessmentContext){assessmentContext.state')), context);
  await context.assessmentAction('run', {sql: 'SELECT 1 FROM dual', questionId: '9'});
  await context.assessmentAction('run', {questionAnswers: {'9': 'SELECT 1 FROM dual'}});
  await context.assessmentAction('draft', {sql: 'SELECT', questionId: '9'});
  for (const request of posted) {
    assert.equal(request.inputMethod, 'typed');
    assert.equal(request.runId, 42);
  }
  assert.equal(posted[0].sql, 'SELECT 1 FROM dual');
  assert.equal(posted[1].questionAnswers['9'], 'SELECT 1 FROM dual');
});

test('Run SQL permits retry after a student error but waits for sample setup and running queries', () => {
  const nodes = {};
  const context = {
    assessmentContext: {kind: 'test', allowUnexecutedStatements: true},
    assessmentTimeExpired: false,
    document: {querySelector: selector => nodes[selector] ||= {}},
  };
  vm.createContext(context);
  vm.runInContext(template.slice(template.indexOf('function updateAssessmentControls'), template.indexOf('async function assessmentAction')), context);
  for (const [status, nextIndex, disabled] of [['ready', 2, false], ['paused', 2, false], ['paused', 1, true], ['running', 2, true], ['queued', 2, true]]) {
    context.activeRun = {status, nextIndex, setupStatementCount: 2};
    context.updateAssessmentControls();
    assert.equal(nodes['#assessmentRun'].disabled, disabled, `${status} at ${nextIndex}`);
    assert.equal(nodes['#assessmentRunAll'].disabled, disabled);
  }
  context.activeRun = {status: 'ready'};
  context.assessmentContext.isSubmitted = true;
  context.updateAssessmentControls();
  assert.equal(nodes['#assessmentRun'].disabled, true);
});
