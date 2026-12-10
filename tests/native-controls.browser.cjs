const fs=require('fs'),path=require('path'),assert=require('assert/strict');
const {chromium}=require('C:/Users/Jeetendra/AppData/Local/Temp/portal-checker-playwright/package');
(async()=>{
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
try{
const context=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:1440,height:1000}});
await context.addCookies([JSON.parse(fs.readFileSync(path.join(process.env.TEMP,'native-controls-session.json'),'utf8'))]);
await context.addInitScript(token=>sessionStorage.setItem('compiler-tab-key-v1',token),JSON.parse(fs.readFileSync(path.join(process.env.TEMP,'native-controls-tab.json'),'utf8')));
const page=await context.newPage(),errors=[],missing=[];page.on('pageerror',e=>{errors.push(e.message);console.log('JS error',e.message);});page.on('response',async r=>{if(r.status()>=400&&r.url().includes('/api/compiler/'))console.log('API error',r.status(),await r.text());if(r.status()===404&&/native-|monaco/.test(r.url()))missing.push(r.url());});
for(const language of ['C','CPP']){
 await page.goto('https://127.0.0.1:3000/portal/compiler/'+language+'/');
 await page.waitForSelector('.monaco-editor');
 await page.waitForFunction(()=>!document.querySelector('#nativeRun').disabled);
 await page.locator('#nativeFocus').click();assert(await page.locator('.native-ide').evaluate(el=>el.classList.contains('ide-focus')));await page.keyboard.press('Escape');
 await page.locator('#nativeBuildSettings').click();await page.locator('#nativeProfile').selectOption('balanced');await page.locator('#nativeBuildDone').click();
 await page.locator('#nativeCommandOpen').click();await page.locator('#nativeCommandQuery').fill('standard input');await page.locator('#nativeCommandQuery').press('Enter');assert(await page.locator('#nativeLiveTerminal').isVisible());assert.equal(await page.locator('#nativeInput').isVisible(),false);
 const source=language==='C'?'#include <stdio.h>\nint main(void){int n=7;printf("value=%d\\n",n);return 0;}':'#include <iostream>\nint main(){int n=7;std::cout<<"value="<<n<<"\\n";return 0;}';
 await page.evaluate(s=>document.querySelector('.native-compiler').nativeCompiler.editor.setValue(s),source);
 await page.locator('#nativeRun').click();await page.waitForFunction(()=>document.querySelector('#nativeRunStatus').textContent==='Completed',{},{timeout:180000});assert.match(await page.locator('#nativeStdout').innerText(),/value=7/);console.log(language,'browser compile/run OK');
 await page.locator('#nativeExecutionTarget').selectOption('server');await page.waitForFunction(()=>!document.querySelector('#nativeRun').disabled);await page.locator('#nativeRun').click();await page.waitForFunction(()=>document.querySelector('#nativeRunStatus').textContent==='Completed',{},{timeout:30000});assert.match(await page.locator('#nativeStdout').innerText(),/value=7/);console.log(language,'server compile/run OK');
 await page.waitForFunction(()=>!document.querySelector('#nativeDebugStart').disabled);
 await page.locator('#nativeDebugStart').click();await page.waitForFunction(()=>document.querySelector('.native-compiler').nativeCompiler.debugging&&document.querySelector('#nativeDebugStatus').textContent!=='Checking debugger…');
 await page.waitForFunction(()=>!document.querySelector('[data-debug-action="next"]').disabled,{},{timeout:20000});await page.locator('[data-debug-action="next"]').click();await page.locator('[data-debug-action="stop"]').click();await page.waitForFunction(()=>!document.querySelector('.native-compiler').nativeCompiler.debugging);console.log(language,'debug start/step/stop OK');
 for(const theme of ['light','dark']){await page.evaluate(t=>{if(document.documentElement.dataset.theme!==t)document.querySelector('[data-theme-toggle]').click();},theme);await page.waitForTimeout(400);await page.screenshot({path:path.join(process.env.TEMP,`native-controls-${language}-${theme}.png`)});}
}
assert.deepEqual(missing,[]);assert.deepEqual(errors,[]);console.log('PASS: both languages, browser/server compilation, GDB, layout, build settings, command palette, themes; no missing compiler assets or JS errors.');
}finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
