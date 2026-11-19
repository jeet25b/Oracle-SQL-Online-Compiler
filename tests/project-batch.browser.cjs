const fs=require('fs'),path=require('path'),os=require('os'),http=require('http'),assert=require('node:assert/strict'),{spawnSync}=require('child_process');
const {chromium}=require(path.resolve(path.dirname(process.execPath),'../node_modules/playwright'));
const root=path.resolve(__dirname,'..');
const render=spawnSync('python',['-c',`import os, django
from types import SimpleNamespace
os.environ.setdefault('DJANGO_SETTINGS_MODULE','oraplay.settings')
django.setup()
from django.template.loader import render_to_string
user=SimpleNamespace(pk=7,is_authenticated=True,is_staff=False,first_name='Teacher',username='teacher',portal_roles=['TEACHER'])
request=SimpleNamespace(user=user,path='/portal/teacher/project-runs/',session={})
print(render_to_string('teacher-project-runner.html',{'request':request,'user':user,'portal_role':'TEACHER','profile_role':'Teacher','sandbox_configuration':True,'initial_project_check':None,'assessment':None,'project_check_students':[],'csrf_token':'test-csrf'}))`],{cwd:root,encoding:'utf8',env:{...process.env,PYTHONIOENCODING:'utf-8'}});
assert.equal(render.status,0,render.stderr);
const html=render.stdout,qa=fs.mkdtempSync(path.join(os.tmpdir(),'project-batch-qa-'));
let posted,initial=null,corrected=false,polls=0;
function summary(){return [{id:1,fileName:'first.sql',status:corrected?'completed':'paused',nextIndex:corrected?1:0,totalStatements:1},{id:2,fileName:'second.txt',status:!corrected?'queued':polls>=2?'completed':'running',nextIndex:corrected&&polls>=2?1:0,totalStatements:1}];}
function detail(id){const item=summary().find(item=>item.id===id);return {...item,name:item.fileName,sandboxMode:posted?.sandboxMode||initial?.sandboxMode||'separate',batchRuns:summary(),statements:[id===1?'INSERT INTO employee VALUES (1);':'SELECT 1 FROM dual;'],results:id===1&&!corrected?[{index:0,status:'error',statement:'INSERT INTO employee VALUES (1);',error:'ORA-00001: unique constraint violated'}]:[{index:0,status:'success',output:'Done'}],sandboxActive:item.status==='running',activityKind:'file'};}
const server=http.createServer((req,res)=>{
 const url=new URL(req.url,'http://localhost').pathname;
 if(url==='/'){res.setHeader('Content-Type','text/html;charset=utf-8');res.end(html.replace('<script id="initialProjectCheck" type="application/json">null</script>',`<script id="initialProjectCheck" type="application/json">${JSON.stringify(initial)}</script>`));return;}
 if(url==='/api/teacher/project-runs'&&req.method==='POST'){let body='';req.on('data',chunk=>body+=chunk);req.on('end',()=>{posted=JSON.parse(body);res.setHeader('Content-Type','application/json');res.end(JSON.stringify(detail(1)));});return;}
 const match=url.match(/^\/api\/teacher\/project-runs\/(\d+)(\/resume)?$/);
 if(match){const id=Number(match[1]);res.setHeader('Content-Type','application/json');if(match[2]){corrected=true;req.resume();}else polls++;res.end(JSON.stringify(detail(id)));return;}
 if(url.startsWith('/api/')){res.setHeader('Content-Type','application/json');res.end('{}');return;}
 const file=path.join(root,'online-oracle-compiler',path.basename(url));if(!fs.existsSync(file)){res.statusCode=404;res.end();return;}
 res.setHeader('Content-Type',file.endsWith('.css')?'text/css':'application/javascript');res.end(fs.readFileSync(file));
});
(async()=>{await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe'});
 try{for(const theme of ['light','dark']){
  posted=null;initial=null;corrected=false;polls=0;
  const page=await browser.newPage({viewport:{width:1440,height:1100}}),errors=[];page.on('pageerror',error=>errors.push(error.message));
  await page.addInitScript(theme=>localStorage.setItem('ooc-color-mode',theme),theme);
  await page.route('https://fonts.googleapis.com/**',route=>route.abort());await page.route('https://fonts.gstatic.com/**',route=>route.abort());
  await page.goto(`http://127.0.0.1:${server.address().port}/`);
  await page.locator('#file').setInputFiles([{name:'first.sql',mimeType:'text/plain',buffer:Buffer.from('INSERT INTO employee VALUES (1);')},{name:'second.txt',mimeType:'text/plain',buffer:Buffer.from('SELECT 1 FROM dual;')}]);
  assert.equal(await page.locator('#projectBatchList .project-batch-choice').count(),2);
  await page.locator('#projectSandboxMode').selectOption('shared');
  await page.getByRole('button',{name:'Start project check',exact:true}).click();
  await page.waitForFunction(()=>document.querySelector('#projectBatchSummary').textContent.includes('need attention'));
  assert.equal(posted.sandboxMode,'shared');assert.ok((await page.locator('#projectBatchSummary').innerText()).includes('Same sandbox'));assert.equal(posted.files.length,2);assert.equal(posted.files[1].fileName,'second.txt');
  assert.equal(await page.locator('#projectStudentTrigger').innerText(),'No student · my own check');
  assert.ok((await page.locator('#projectRunSteps').innerText()).includes('ORA-00001'));
  await page.locator('#projectCorrection').fill('INSERT INTO employee VALUES (2);');
  await page.locator('#projectCorrection').evaluate(el=>{el.focus();el.setSelectionRange(7,11,'backward');el.dataset.cursorTest='original';el.scrollTop=0;});
  await page.waitForResponse(response=>response.url().endsWith('/api/teacher/project-runs/1'));
  await page.waitForFunction(()=>document.querySelector('#projectCorrection').selectionStart===7&&document.querySelector('#projectCorrection').selectionEnd===11);
  const selection=await page.locator('#projectCorrection').evaluate(el=>({start:el.selectionStart,end:el.selectionEnd,direction:el.selectionDirection,focused:document.activeElement===el,scrollTop:el.scrollTop}));
  assert.deepEqual(selection,{start:7,end:11,direction:'backward',focused:true,scrollTop:0});
  assert.ok((await page.locator('[data-run-id="2"]').innerText()).includes('queued'));
  assert.ok((await page.locator('#projectExecutionHeading').innerText()).includes('File 1/2 · first.sql'));
  assert.equal(await page.locator('#projectCorrection').inputValue(),'INSERT INTO employee VALUES (2);');
  await page.screenshot({path:path.join(qa,`batch-${theme}.png`),fullPage:true});
  const colors=await page.locator('[data-run-id="1"]').evaluate(el=>({bg:getComputedStyle(el).backgroundColor,fg:getComputedStyle(el).color,theme:document.documentElement.dataset.theme}));assert.equal(colors.theme,theme);assert.notEqual(colors.bg,colors.fg);
  await page.locator('[data-run-id="2"]').click();await page.waitForFunction(()=>document.querySelector('[data-run-id="2"]').getAttribute('aria-pressed')==='true');
  assert.ok((await page.locator('#projectExecutionHeading').innerText()).includes('File 2/2 · second.txt'));
  assert.ok((await page.locator('#projectRunStatus').innerText()).includes('Queued'));
  await page.locator('[data-run-id="1"]').click();await page.waitForFunction(()=>document.querySelector('[data-run-id="1"]').getAttribute('aria-pressed')==='true');
  assert.equal(await page.locator('#projectCorrection').inputValue(),'INSERT INTO employee VALUES (2);');await page.locator('#projectResume').click();await page.waitForFunction(()=>document.querySelector('#projectRunStatus').textContent==='completed');
  polls=0;initial=detail(1);await page.reload();await page.waitForFunction(()=>document.querySelectorAll('#projectBatchList button').length===2);assert.equal(await page.locator('#projectRunStatus').innerText(),'completed');
  await page.waitForFunction(()=>document.querySelector('#projectExecutionHeading').textContent.includes('File 2/2 · second.txt'));
  assert.equal(await page.locator('#projectSandboxMode').inputValue(),'shared');
  corrected=false;polls=0;initial=detail(1);await page.reload();await page.locator('#projectSkip').waitFor({state:'visible'});
  let skipRequest;
  await page.route('**/api/teacher/project-runs/1/resume',async route=>{skipRequest=route.request().postDataJSON();corrected=true;const result=detail(1);result.results=[{index:0,status:'error',error:'ORA-00001: unique constraint violated'},{index:0,status:'skipped',statement:'INSERT INTO employee VALUES (1);',output:'Skipped by user; this statement was not retried.'}];await route.fulfill({json:result});});
  await page.locator('#projectSkip').click();await page.waitForFunction(()=>document.querySelector('#projectRunSteps').textContent.includes('SKIPPED'));
  assert.deepEqual(skipRequest,{skipStatement:true,skipIndex:0});assert.ok((await page.locator('#projectRunSteps').innerText()).includes('ORA-00001'));
  assert.deepEqual(errors,[]);await page.close();
 }console.log('PASS: multiple upload, per-file errors, sequential waiting, numbered filename headings, automatic following, correction editing during polling, file switching, resume, refresh, and light/dark themes. Screenshots: '+qa);
 }finally{await browser.close();await new Promise(resolve=>server.close(resolve));}
})().catch(error=>{console.error(error);server.close();process.exitCode=1;});
