const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),{spawnSync}=require('node:child_process');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const root=path.resolve(process.argv[2]||path.join(__dirname,'..'));
const result=spawnSync(process.env.PYTHON||'python',['-c',`import os,json
os.environ['DJANGO_SETTINGS_MODULE']='oraplay.settings'
import django
django.setup()
from django.template.loader import get_template
from workbench.models import PortalUser
print(json.dumps({language:get_template('native-compiler.html').render({'language':language,'language_label':label,'portal_role':'STUDENT','user':PortalUser(pk=123,username='preview'),'csrf_token':'preview-token'}) for language,label in [('C','C'),('CPP','C++')]}))`],{cwd:root,encoding:'utf8'});
assert.equal(result.status,0,result.stderr);const rendered=JSON.parse(result.stdout);
const programs={C:'#include <stdio.h>\nint main(void){int a,b;printf("First: ");if(scanf("%d",&a)!=1)return 1;printf("Second: ");if(scanf("%d",&b)!=1)return 2;printf("Total=%d\\n",a+b);return 0;}',CPP:'#include <iostream>\nint main(){int a,b;std::cout<<"First: ";if(!(std::cin>>a))return 1;std::cout<<"Second: ";if(!(std::cin>>b))return 2;std::cout<<"Total="<<a+b<<"\\n";return 0;}'};
(async()=>{const browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});try{
 for(const language of ['C','CPP']){
  const page=await browser.newPage({viewport:{width:1440,height:960}}),errors=[],serverKeys=[];let serverInput='';page.on('pageerror',e=>{errors.push(e.message);console.log('PAGE ERROR',e.message);});
  await page.context().route('**/*',async route=>{const u=new URL(route.request().url());if(u.hostname!=='native.test')return route.abort();
   const headers={'Cross-Origin-Resource-Policy':'same-origin','Cross-Origin-Embedder-Policy':'require-corp'};
   if(u.pathname==='/')return route.fulfill({headers:{...headers,'Cross-Origin-Opener-Policy':'same-origin','Cross-Origin-Embedder-Policy':'require-corp'},contentType:'text/html',body:rendered[language]});
   if(u.pathname.startsWith('/api/')){
    let response={ready:true,available:false,message:'Test runner',profile:{},notifications:[],unread:0};
    if(u.pathname==='/api/compiler/native/terminal'){
     const req=route.request().postDataJSON();response={sessionId:'test-session',cursor:serverKeys.length,state:'running'};
     if(req.action==='start')response.terminal='Server prompt: ';
     if(req.action==='input'){serverKeys.push(req.text);serverInput+=req.text;response.terminal=req.text;if(serverInput.includes('\r'))Object.assign(response,{terminal:req.text+'\nanswer=42\r\n',state:'exited',status:'success'});}
     if(req.action==='stop'||req.action==='eof')Object.assign(response,{state:'exited',status:'stopped'});
    }
    return route.fulfill({headers,contentType:'application/json',body:JSON.stringify(response)});
   }
   let file;if(u.pathname.startsWith('/portal/assets/'))file=path.join(root,'online-oracle-compiler',path.basename(u.pathname));else if(u.pathname.startsWith('/portal/vendor/'))file=path.join(root,'online-oracle-compiler',u.pathname.slice('/portal/'.length));else file=path.join(root,path.basename(u.pathname));
   file=path.resolve(file);if(file.startsWith(root+path.sep)&&fs.existsSync(file)&&fs.statSync(file).isFile()){
    const ext=path.extname(file),types={'.css':'text/css','.js':'text/javascript','.json':'application/json','.wasm':'application/wasm'};
    return route.fulfill({headers,contentType:types[ext]||'application/octet-stream',body:fs.readFileSync(file)});
   }return route.abort();
  });
  await page.goto('https://native.test/',{waitUntil:'networkidle'});await page.waitForFunction(()=>document.querySelector('.native-compiler')?.nativeCompiler?.editor&&document.querySelector('.native-compiler')?.nativeTerminal&&!document.querySelector('#nativeRun').disabled);
  assert.equal(await page.evaluate(()=>crossOriginIsolated),true);
  assert.equal(await page.locator('#nativeInput').isVisible(),false,'No separate stdin box in normal runs');
  await page.evaluate(source=>document.querySelector('.native-compiler').nativeCompiler.editor.setValue(source),programs[language]);
  await page.locator('#nativeRun').click();await page.waitForFunction(()=>document.querySelector('#nativeRunStatus').textContent.includes('Waiting for input')||!document.querySelector('.native-compiler').nativeCompiler.busy,{},{timeout:60000});assert.match(await page.locator('#nativeRunStatus').innerText(),/Waiting for input/);
  await page.waitForFunction(()=>{const t=document.querySelector('.native-compiler').nativeTerminal.instance;return t.options.cursorBlink&&!t._core.coreService.isCursorHidden&&t.buffer.active.cursorX===7;});
  assert.match(await page.evaluate(()=>{const b=document.querySelector('.native-compiler').nativeTerminal.instance.buffer.active;return b.getLine(b.baseY+b.cursorY).translateToString(true);}),/^First: $/);
  await page.keyboard.type('12');await page.keyboard.press('Enter');await page.waitForFunction(()=>document.querySelector('.native-compiler').nativeTerminal.text().includes('Second:'),{},{timeout:10000});
  await page.keyboard.type('30');await page.keyboard.press('Enter');await page.waitForFunction(()=>document.querySelector('#nativeRunStatus').textContent==='Completed',{},{timeout:20000});
  await page.waitForFunction(()=>document.querySelector('.native-compiler').nativeTerminal.text().includes('Total=42'));
  await page.waitForFunction(()=>{const t=document.querySelector('.native-compiler').nativeTerminal.instance;return !t.options.cursorBlink&&t._core.coreService.isCursorHidden;});
  const text=await page.evaluate(()=>document.querySelector('.native-compiler').nativeTerminal.text());assert.match(text,/First: 12\s+Second: 30\s+Total=42/);
  for(const mode of ['light','dark']){
   await page.evaluate(mode=>{document.documentElement.dataset.theme=mode;document.dispatchEvent(new CustomEvent('ooc-theme-change'));},mode);
   await page.waitForTimeout(80);
   const colors=await page.evaluate(()=>{const root=document.querySelector('.native-compiler');return {actual:root.nativeTerminal.instance.options.theme.foreground,expected:getComputedStyle(root).color,background:root.nativeTerminal.instance.options.theme.background,surface:getComputedStyle(root).backgroundColor};});assert.equal(colors.actual,colors.expected);assert.equal(colors.background,colors.surface);
   if(process.env.NATIVE_PREVIEW_DIR)await page.screenshot({path:path.join(process.env.NATIVE_PREVIEW_DIR,`native-inline-${language}-${mode}.png`)});
  }
  console.log(`PASS ${language}: real browser compile, repeated prompts, input/output interleaved in terminal, light/dark palette`);
  await page.locator('#nativeRun').click();await page.waitForFunction(()=>document.querySelector('#nativeRunStatus').textContent.includes('Waiting for input')||!document.querySelector('.native-compiler').nativeCompiler.busy,{},{timeout:60000});assert.match(await page.locator('#nativeRunStatus').innerText(),/Waiting for input/);
  await page.evaluate(()=>document.querySelector('.native-compiler').nativeTerminal.instance.paste('5\n7\n'));
  await page.waitForFunction(()=>document.querySelector('#nativeRunStatus').textContent==='Completed',{},{timeout:20000});await page.waitForFunction(()=>document.querySelector('.native-compiler').nativeTerminal.text().includes('Total=12'));
  console.log(`PASS ${language}: multiline paste supplies successive stdin reads`);
  await page.locator('#nativeRun').click();await page.waitForFunction(()=>document.querySelector('#nativeRunStatus').textContent.includes('Waiting for input')||!document.querySelector('.native-compiler').nativeCompiler.busy,{},{timeout:60000});assert.match(await page.locator('#nativeRunStatus').innerText(),/Waiting for input/);
  await page.keyboard.press('Control+c');await page.waitForFunction(()=>document.querySelector('#nativeRunStatus').textContent==='Browser program stopped.');
  if(await page.locator('#nativeExecutionTarget option[value=server]').count()){await page.locator('#nativeExecutionTarget').selectOption('server');await page.waitForFunction(()=>!document.querySelector('#nativeRun').disabled);
  await page.locator('#nativeRun').click();await page.waitForFunction(()=>document.querySelector('#nativeRunStatus').textContent.includes('Running — type in the terminal'));
  await page.keyboard.type('41');await page.keyboard.press('Enter');await page.waitForFunction(()=>document.querySelector('#nativeRunStatus').textContent==='Completed');
  assert.equal(serverKeys.join(''),'41\r');await page.waitForFunction(()=>document.querySelector('.native-compiler').nativeTerminal.text().includes('answer=42'));
  console.log(`PASS ${language}: Ctrl+C stops browser run; server receives raw terminal keystrokes in order`);}else console.log(`PASS ${language}: Ctrl+C stops browser run; server execution is absent in browser-only deployment`);
  assert.deepEqual(errors,[]);await page.close();
 }
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exitCode=1});
