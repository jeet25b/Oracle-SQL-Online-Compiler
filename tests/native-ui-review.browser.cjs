const fs=require('fs'),path=require('path'),assert=require('assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const root=process.argv[2]||path.resolve(__dirname,'..'),dir=process.env.NATIVE_PREVIEW_DIR;
const {spawnSync}=require('child_process');
const python=process.env.PYTHON||'python';
const result=spawnSync(python,['-c',`import os,json
os.environ['DJANGO_SETTINGS_MODULE']='oraplay.settings'
import django
django.setup()
from django.template.loader import get_template
from workbench.models import PortalUser
print(json.dumps({language:get_template('native-compiler.html').render({'language':language,'language_label':label,'portal_role':'STUDENT','user':PortalUser(pk=123,username='preview'),'csrf_token':'preview-token'}) for language,label in [('C','C'),('CPP','C++')]}))`],{cwd:root,encoding:'utf8'});
assert.equal(result.status,0,result.stderr);
const rendered=JSON.parse(result.stdout);
(async()=>{const browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});try{
for(const language of ['C','CPP'])for(const mode of ['light','dark']){
 const page=await browser.newPage({viewport:{width:1440,height:960}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.addInitScript(m=>localStorage.setItem('ooc-color-mode',m),mode);
 await page.route('**/*',route=>{const u=new URL(route.request().url());if(u.hostname!=='native.test')return route.abort();if(u.pathname==='/')return route.fulfill({contentType:'text/html',body:rendered[language]});
 if(u.pathname.startsWith('/api/'))return route.fulfill({contentType:'application/json',body:JSON.stringify({ready:false,available:false,message:'Preview runner',profile:{},notifications:[],unread:0})});
 let file;if(u.pathname.startsWith('/portal/assets/'))file=path.join(root,'online-oracle-compiler',path.basename(u.pathname));else if(u.pathname.startsWith('/portal/vendor/'))file=path.join(root,'online-oracle-compiler',u.pathname.slice('/portal/'.length));else file=path.join(root,path.basename(u.pathname));
 if(file.startsWith(path.resolve(root))&&fs.existsSync(file)&&fs.statSync(file).isFile())return route.fulfill({body:fs.readFileSync(file),contentType:file.endsWith('.css')?'text/css':file.endsWith('.js')?'text/javascript':'application/octet-stream'});
 // path.join returns Windows separators; resolve both before containment validation.
 file=path.resolve(file);if(file.startsWith(path.resolve(root)+path.sep)&&fs.existsSync(file)&&fs.statSync(file).isFile())return route.fulfill({body:fs.readFileSync(file),contentType:file.endsWith('.css')?'text/css':file.endsWith('.js')?'text/javascript':'application/octet-stream'});
 return route.abort();});
 await page.goto('https://native.test/',{waitUntil:'networkidle'});
 await page.waitForFunction(()=>!!document.querySelector('.native-compiler').nativeProject);
 const menus=page.locator('.ide-menu'),first=menus.first(),second=menus.nth(1);
 await first.locator('summary').click();assert.equal(await first.getAttribute('open'),'');
 await page.locator('.ide-console-title').click();assert.equal(await first.getAttribute('open'),null,'Outside page click closes menu');
 await first.locator('summary').click();await second.locator('summary').click();assert.equal(await first.getAttribute('open'),null);assert.equal(await second.getAttribute('open'),'');
 await page.keyboard.press('Escape');assert.equal(await second.getAttribute('open'),null);assert.equal(await second.locator('summary').evaluate(el=>el===document.activeElement),true);
 await second.locator('summary').click();await page.locator('#nativeCleanNow').click();assert.equal(await second.getAttribute('open'),null,'Action closes menu');
 assert.equal(await page.locator('#nativeStderr').isVisible(),false);assert.equal(await page.locator('#nativeDiagnosticLabel').isVisible(),false);assert.equal(await page.locator('#nativeBuildDetails').isVisible(),false);assert.equal(await page.locator('.ide-workspace-help').getAttribute('open'),null);
 await page.locator('#nativeConsoleDiagnosticsFocus').click();assert.equal(await page.locator('#nativeBuildDetails').isVisible(),true);assert.equal(await page.locator('#nativeBuildDetails').getAttribute('open'),'');
 await page.evaluate(()=>{document.querySelector('#nativeBuildDetails').hidden=true;document.querySelector('.native-compiler').nativeBuild.renderDiagnostics({stderr:'test.c:3: error: expected semicolon',diagnostics:[]});});
 await page.waitForFunction(()=>document.querySelector('.native-compiler').nativeTerminal.text().includes('expected semicolon'));
 await page.locator('#nativeClearOutput').click();await page.waitForFunction(()=>document.querySelector('#nativeStderr').hidden);
 const colors=await page.locator('.native-ide').evaluate(root=>{const s=getComputedStyle(root),status=getComputedStyle(document.querySelector('.ide-console-status'));return {primary:s.color,status:status.color,size:status.fontSize};});assert.equal(colors.status,colors.primary);assert.equal(colors.size,'12px');
 if(dir)await page.screenshot({path:path.join(dir,`native-${language}-${mode}.png`),fullPage:true});
 assert.deepEqual(errors,[]);console.log(`PASS ${language} ${mode}: outside click/action/Escape dismissal, concise idle console, real errors visible, primary text contrast`);
 await page.close();}
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exitCode=1});
