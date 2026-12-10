const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),{spawnSync}=require('node:child_process');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');const root=path.resolve(process.argv[2]||path.join(__dirname,'..'));
const result=spawnSync(process.env.PYTHON||'python',['-c',`import os,json
os.environ['DJANGO_SETTINGS_MODULE']=os.environ.get('NATIVE_SETTINGS','oraplay.settings')
import django
django.setup()
from django.template.loader import get_template
from workbench.models import PortalUser
print(json.dumps({language:get_template('native-compiler.html').render({'language':language,'language_label':label,'portal_role':'STUDENT','user':PortalUser(pk=123,username='preview'),'csrf_token':'preview-token'}) for language,label in [('C','C'),('CPP','C++')]}))`],{cwd:root,encoding:'utf8'});assert.equal(result.status,0,result.stderr);const html=JSON.parse(result.stdout);
(async()=>{const browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});try{
for(const language of ['C','CPP'])for(const mode of ['light','dark']){
 const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.addInitScript(mode=>{localStorage.setItem('ooc-color-mode',mode);window.testClipboard='';Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async value=>{window.testClipboard=value},readText:async()=>window.testClipboard}})},mode);
 await page.context().route('**/*',route=>{const u=new URL(route.request().url());if(u.hostname!=='native.test')return route.abort();const headers={'Cross-Origin-Resource-Policy':'same-origin','Cross-Origin-Embedder-Policy':'require-corp'};
 if(u.pathname==='/')return route.fulfill({headers:{...headers,'Cross-Origin-Opener-Policy':'same-origin'},contentType:'text/html',body:html[language]});
 if(u.pathname.startsWith('/api/'))return route.fulfill({contentType:'application/json',body:JSON.stringify({ready:false,available:false,message:'Preview runner',notifications:[],unread:0})});
 let file;if(u.pathname.startsWith('/portal/assets/'))file=path.join(root,'online-oracle-compiler',path.basename(u.pathname));else if(u.pathname.startsWith('/portal/vendor/'))file=path.join(root,'online-oracle-compiler',u.pathname.slice('/portal/'.length));else file=path.join(root,path.basename(u.pathname));file=path.resolve(file);
 if(file.startsWith(root+path.sep)&&fs.existsSync(file)&&fs.statSync(file).isFile())return route.fulfill({headers,contentType:file.endsWith('.css')?'text/css':file.endsWith('.js')?'text/javascript':'application/octet-stream',body:fs.readFileSync(file)});return route.abort();});
 await page.goto('https://native.test/',{waitUntil:'networkidle'});await page.waitForFunction(()=>document.querySelector('.native-compiler')?.nativeCompiler?.editor&&document.querySelector('[data-native-font-label=editor]'));
 const menu=name=>page.locator('.ide-menu>summary').filter({hasText:new RegExp('^'+name+'$')});
 async function font(area,action){await menu('View').click();await page.locator(`[data-native-font="${area}:${action}"]`).click();}
 await font('editor','increase');assert.equal(await page.evaluate(()=>document.querySelector('.native-compiler').nativeCompiler.editor.getOption(monaco.editor.EditorOption.fontSize)),15);
 await font('terminal','increase');assert.equal(await page.evaluate(()=>document.querySelector('.native-compiler').nativeTerminal.instance.options.fontSize),15);
 await page.reload({waitUntil:'networkidle'});await page.waitForFunction(()=>document.querySelector('.native-compiler')?.nativeCompiler?.editor);
 assert.equal(await page.evaluate(()=>document.querySelector('.native-compiler').nativeCompiler.editor.getOption(monaco.editor.EditorOption.fontSize)),15);
 assert.equal(await page.evaluate(()=>document.querySelector('.native-compiler').nativeTerminal.instance.options.fontSize),15);
 await font('editor','decrease');await font('terminal','reset');assert.equal(await page.locator('[data-native-font-label=editor]').textContent(),'14 px');assert.equal(await page.locator('[data-native-font-label=terminal]').textContent(),'14 px');
 async function select(start,end){await page.evaluate(({start,end})=>{const ed=document.querySelector('.native-compiler').nativeCompiler.editor;ed.setSelection(new monaco.Range(1,start,1,end));ed.focus();},{start,end});}
 async function edit(action){await menu('Edit').click();await page.locator(`[data-native-edit=${action}]`).click();}
 await page.evaluate(()=>document.querySelector('.native-compiler').nativeCompiler.editor.setValue('alpha beta'));
 await select(1,6);await edit('copy');assert.equal(await page.evaluate(()=>testClipboard),'alpha');
 await select(11,11);await edit('paste');assert.equal(await page.evaluate(()=>document.querySelector('.native-compiler').nativeCompiler.editor.getValue()),'alpha betaalpha');
 await page.evaluate(()=>document.querySelector('.native-compiler').nativeCompiler.editor.setValue('alpha beta'));
 await select(1,6);await edit('cut');assert.equal(await page.evaluate(()=>document.querySelector('.native-compiler').nativeCompiler.editor.getValue()),' beta');
 await page.evaluate(()=>document.querySelector('.native-compiler').nativeCompiler.editor.trigger('test','undo',null));assert.equal(await page.evaluate(()=>document.querySelector('.native-compiler').nativeCompiler.editor.getValue()),'alpha beta');
 // Denied clipboard access must leave the source intact and provide a usable paste dialog.
 await page.evaluate(()=>{navigator.clipboard.readText=async()=>{throw Error('denied')};navigator.clipboard.writeText=async()=>{throw Error('denied')};});
 await select(1,6);await edit('cut');await page.locator('.native-clipboard-dialog').waitFor({state:'visible'});assert.equal(await page.evaluate(()=>document.querySelector('.native-compiler').nativeCompiler.editor.getValue()),'alpha beta');await page.locator('.native-clipboard-dialog [data-clipboard-close]').first().click();
 await select(11,11);await edit('paste');await page.locator('.native-clipboard-text').fill(' pasted');await page.locator('[data-clipboard-insert]').click();assert.equal(await page.evaluate(()=>document.querySelector('.native-compiler').nativeCompiler.editor.getValue()),'alpha beta pasted');
 await page.evaluate(()=>{document.querySelector('.native-compiler').nativeCompiler.editor.updateOptions({readOnly:true});});
 await select(1,6);await edit('cut');assert.match(await page.locator('#nativeRunStatus').innerText(),/read-only/);assert.equal(await page.evaluate(()=>document.querySelector('.native-compiler').nativeCompiler.editor.getValue()),'alpha beta pasted');
 // Terminal copy/paste uses its own selection and data channel.
 await page.evaluate(async()=>{navigator.clipboard.writeText=async value=>{window.testClipboard=value};navigator.clipboard.readText=async()=>window.testClipboard;const terminal=document.querySelector('.native-compiler').nativeTerminal;terminal.start();await new Promise(resolve=>terminal.instance.write('terminal text',resolve));terminal.instance.select(0,0,8);terminal.focus();});
 await edit('copy');assert.equal(await page.evaluate(()=>testClipboard),'terminal');
 await page.evaluate(()=>{window.testClipboard='42';document.querySelector('.native-compiler').nativeTerminal.instance.onData(data=>window.terminalPaste=data);document.querySelector('.native-compiler').nativeTerminal.focus();});
 await edit('paste');assert.equal(await page.evaluate(()=>window.terminalPaste),'42');
 assert.deepEqual(errors,[]);console.log(`PASS ${language} ${mode}: font controls/persistence, editor Cut/Copy/Paste/Undo, denied-clipboard fallback, read-only guard, terminal clipboard`);await page.close();
}
}finally{await browser.close()}})().catch(error=>{console.error(error);process.exitCode=1});
