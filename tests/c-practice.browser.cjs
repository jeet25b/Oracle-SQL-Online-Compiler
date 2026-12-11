const fs = require('fs');
const http = require('http');
const path = require('path');
const assert = require('assert/strict');
const { chromium } = require(path.join(process.env.TEMP, 'portal-ui-validation/playwright-core'));

const root = process.cwd();
const config = {
  slug: 'for-loop-counting',
  prefix: '#include <stdio.h>\n\nint main(void) {\n',
  starterCode: '    /* finish the loop */\n',
  suffix: '    return 0;\n}\n',
};
const html = `<!doctype html>
<html lang="en" data-theme="light">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<style>
:root{--text:#172235;--muted:#52647a;--surface:#fff;--surface-2:#f0f3f8;--border:#cbd5e1;--accent-strong:#5b3cc4;--status-success:#126c4c;--status-warning:#815000;--status-error:#b4233d}
:root[data-theme="dark"]{--text:#e7edf6;--muted:#a2b0c1;--surface:#121e2e;--surface-2:#0b1422;--border:#2b3a4d;--accent-strong:#a78bfa;--status-success:#4bd1a4;--status-warning:#ffcf82;--status-error:#ff7b8b}
</style>
<link rel="stylesheet" href="/portal/assets/c-practice.css">
</head>
<body><section class="c-practice content-card" data-user-id="51">
<input type="hidden" name="csrfmiddlewaretoken" value="test-csrf">
<p id="practiceRunnerStatus" role="status">Checking C runner…</p>
<div class="practice-editor-grid">
<section class="practice-pane practice-pane--locked"><h2><span class="practice-lock-icon">🔒</span> Locked program prefix</h2><div class="practice-monaco practice-monaco--prefix" id="practicePrefixEditor"></div></section>
<section class="practice-pane practice-pane--editable"><h2>Your editable code</h2><div class="practice-monaco practice-monaco--editable" id="practiceCodeEditor"></div></section>
<section class="practice-pane practice-pane--locked"><h2><span class="practice-lock-icon">🔒</span> Locked program suffix</h2><div class="practice-monaco practice-monaco--suffix" id="practiceSuffixEditor"></div></section>
</div>
<button id="practiceSubmit" type="button" disabled>Check solution</button>
<p id="practiceFeedback" role="status" aria-live="polite">Ready when you are.</p>
<pre id="practiceDiagnostics" hidden></pre>
</section>
<script id="cPracticeConfig" type="application/json">${JSON.stringify(config).replace(/</g, '\\u003c')}</script>
<script src="/portal/vendor/monaco/vs/loader.js"></script>
<script src="/portal/assets/c-practice.js"></script></body></html>`;

let submitted;
let submitCount = 0;
const server = http.createServer((req, res) => {
  const pathname = req.url.split('?')[0];
  if (pathname === '/practice') {
    res.setHeader('Content-Type', 'text/html;charset=utf-8');
    res.end(html);
    return;
  }
  if (pathname === '/api/compiler/native/status') {
    res.setHeader('Content-Type', 'application/json');
    res.end(JSON.stringify({ ready: true, message: 'Local C/C++ sandbox ready.' }));
    return;
  }
  if (pathname === '/api/portal/c-practice/submit') {
    let body = '';
    req.on('data', chunk => body += chunk);
    req.on('end', () => {
      submitted = JSON.parse(body);
      submitCount++;
      res.setHeader('Content-Type', 'application/json');
      res.end(JSON.stringify(submitCount === 1
        ? { passed: true, passedCases: 2, totalCases: 2, feedback: 'All hidden tests passed.' }
        : { passed: false, passedCases: 1, totalCases: 2, feedback: 'Some checks did not pass yet.' }));
    });
    return;
  }
  let file;
  if (pathname.startsWith('/portal/assets/')) {
    file = path.join(root, 'online-oracle-compiler', pathname.slice('/portal/assets/'.length));
  } else if (pathname.startsWith('/portal/vendor/')) {
    file = path.join(root, 'online-oracle-compiler/vendor', pathname.slice('/portal/vendor/'.length));
  }
  if (!file || !fs.existsSync(file)) {
    res.statusCode = 404;
    res.end();
    return;
  }
  res.setHeader('Content-Type', file.endsWith('.js') ? 'text/javascript;charset=utf-8' : 'text/css;charset=utf-8');
  res.end(fs.readFileSync(file));
});

(async () => {
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const browser = await chromium.launch({
    executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
    headless: true,
  });
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 1000 } });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(`http://127.0.0.1:${server.address().port}/practice`);
    await page.waitForFunction(() => window.monaco && monaco.editor.getModels().length === 3);
    await page.waitForFunction(() => !document.querySelector('#practiceSubmit').disabled);

    const initialModels = await page.evaluate(() => monaco.editor.getModels().map(model => model.getValue()));
    assert.deepEqual(initialModels, [config.prefix, config.starterCode, config.suffix]);
    await page.locator('#practicePrefixEditor').click({ position: { x: 60, y: 25 } });
    await page.keyboard.type('not editable');
    await page.locator('#practiceSuffixEditor').click({ position: { x: 60, y: 25 } });
    await page.keyboard.type('not editable');
    assert.deepEqual(await page.evaluate(() => monaco.editor.getModels().map(model => model.getValue())), initialModels);

    await page.locator('#practiceCodeEditor').click({ position: { x: 40, y: 20 } });
    await page.keyboard.press('Control+A');
    await page.keyboard.type('    printf("solution\\n");\n');
    await page.locator('#practiceSubmit').click();
    await page.waitForFunction(() => document.querySelector('#practiceFeedback').dataset.state === 'passed');
    assert.deepEqual(Object.keys(submitted).sort(), ['editableCode', 'slug']);
    assert.equal(submitted.slug, config.slug);
    assert.match(submitted.editableCode, /solution/);
    assert.doesNotMatch(submitted.editableCode, /#include|int main|return 0/);

    await page.locator('#practiceSubmit').click();
    await page.waitForFunction(() => document.querySelector('#practiceFeedback').dataset.state === 'failed');
    const lightSurface = await page.locator('.practice-pane').first().evaluate(element => getComputedStyle(element).backgroundColor);
    const lightStatus = await page.locator('#practiceFeedback').evaluate(element => getComputedStyle(element).color);
    await page.evaluate(() => {
      document.documentElement.dataset.theme = 'dark';
      document.dispatchEvent(new Event('ooc-theme-change'));
    });
    const darkSurface = await page.locator('.practice-pane').first().evaluate(element => getComputedStyle(element).backgroundColor);
    const darkStatus = await page.locator('#practiceFeedback').evaluate(element => getComputedStyle(element).color);
    assert.notEqual(lightSurface, darkSurface);
    assert.notEqual(lightStatus, darkStatus);
    assert.deepEqual(errors, []);
    console.log('PASS: locked Monaco scaffold regions, editable-only submission, pass/fail feedback, and light/dark theme tokens.');
  } finally {
    await browser.close();
    await new Promise(resolve => server.close(resolve));
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
