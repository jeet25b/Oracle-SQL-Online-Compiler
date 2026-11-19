const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const template = fs.readFileSync('templates/teacher-project-runner.html', 'utf8');
const start = template.indexOf("resume.addEventListener('click',");
const source = template.slice(start, template.indexOf('\n', start));
function setup(value, hidden = false) {
  let handler;
  const posts = [];
  const context = {
    activeRun: {id: 7}, assessmentContext: null, correctionWrap: {hidden},
    correction: {value, focus() {this.focused = true;}}, errorNode: {},
    resume: {disabled: false, addEventListener: (_, callback) => {handler = callback;}},
    collectProjectVariables: () => [{kind: 'bind', name: 'ID', value: '2'}],
    rememberProjectVariables() {}, csrf: () => 'csrf',
    fetch: async (url, options) => {posts.push(JSON.parse(options.body)); return {};},
    jsonResponse: async () => ({id: 7, status: 'queued'}), showRun() {},
  };
  vm.runInNewContext(source, context);
  return {context, posts, click: () => handler()};
}
test('empty and whitespace corrections do not retry old SQL', async () => {
  for (const value of ['', '  \n ']) {
    const {context, posts, click} = setup(value);
    await click();
    assert.equal(posts.length, 0);
    assert.match(context.errorNode.textContent, /Enter at least one SQL statement/);
    assert.equal(context.correction.focused, true);
    assert.equal(context.resume.disabled, false);
  }
});
test('edited SQL is submitted exactly as entered', async () => {
  const sql = 'INSERT INTO department VALUES (\'D002\', \'IT\', \'Delhi\');';
  const {posts, click} = setup(sql);
  await click();
  assert.equal(posts[0].correction, sql);
});
test('variable-only continuation omits correction and submits values', async () => {
  const {posts, click} = setup('', true);
  await click();
  assert.equal(Object.hasOwn(posts[0], 'correction'), false);
  assert.equal(posts[0].variables[0].value, '2');
});
