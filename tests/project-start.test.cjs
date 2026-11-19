const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const template = fs.readFileSync('templates/teacher-project-runner.html', 'utf8');
const script = template.split('<script>')[1].split('</script>')[0];

test('complete project checker script parses so button handlers can register', () => {
  assert.doesNotThrow(() => new vm.Script(script));
});

test('start handler posts the selected file with a CSRF token and shows the run', async () => {
  const start = script.indexOf("form.addEventListener('submit',");
  const end = script.indexOf("\nconst configForm", start);
  let handler, posted, shown;
  const button = {disabled: false, textContent: 'Start project check'};
  const studentButton = {disabled: false, textContent: 'Selected student'};
  const file = {name: 'sample.sql', text: async () => 'SELECT 1 FROM dual;'};
  const run = {id: 42, status: 'queued', statements: ['SELECT 1 FROM dual;']};
  const context = {
    projectFileInput: {files: [file]}, projectNameInput: {value: 'sample.sql'}, projectStartStatus: {textContent: ''},
    form: {addEventListener: (name, callback) => {handler = callback;}, querySelector: selector => selector === 'button[type="submit"]' ? button : studentButton},
    document: {querySelector: selector => selector === '#file' ? {files: [file]} : selector === '#projectSandboxMode' ? {value: 'separate'} : selector === '#projectDraftStatus' ? {textContent: ''} : selector === '#projectCheckStudent' ? {value: '7'} : {value: 'Project file'}},
    csrf: () => 'test-csrf', fetch: async (url, options) => {posted = {url, options}; return {};},
    jsonResponse: async () => run, correction: {value: ''}, variableFields: {replaceChildren() {}},
    saveCheckDraft() {}, saveSelectedFile() {}, showRun: result => {shown = result;},
    out: {}, errorNode: {}, activeRun: null,
  };
  vm.runInNewContext(script.slice(start, end), context);
  let prevented = false;
  await handler({preventDefault() {prevented = true;}});
  assert.equal(prevented, true);
  assert.equal(posted.url, '/api/teacher/project-runs');
  assert.equal(posted.options.headers['X-CSRFToken'], 'test-csrf');
  assert.deepEqual(JSON.parse(posted.options.body), {name: 'sample.sql', fileName: 'sample.sql', source: 'SELECT 1 FROM dual;', studentId: '7', sandboxMode: 'separate'});
  assert.equal(shown, run);
  assert.equal(button.disabled, false);
  assert.equal(studentButton.textContent, 'Selected student');
  assert.equal(studentButton.disabled, false);
});


test('sandbox indicator waits for schema confirmation during running checks', () => {
  const start = script.indexOf("const sandboxIndicator=document.querySelector('#projectSandboxIndicator');");
  const end = script.indexOf('},500);', start) + '},500);'.length;
  for (const [status, active, state, label] of [
    ['running', false, 'waiting', 'Preparing your sandbox…'],
    ['queued', false, 'waiting', 'Waiting for sandbox capacity · this check is queued'],
    ['running', true, 'active', 'Sandbox active · reserved for this check'],
    ['completed', false, 'ended', 'Sandbox ended · available to other users'],
  ]) {
    const indicator = {dataset: {}, lastElementChild: {textContent: ''}};
    vm.runInNewContext(script.slice(start, end), {
      document: {querySelector: () => indicator},
      activeRun: {status, sandboxActive: active},
      setInterval: callback => callback(),
    });
    assert.equal(indicator.dataset.state, state);
    assert.equal(indicator.lastElementChild.textContent, label);
  }
});
