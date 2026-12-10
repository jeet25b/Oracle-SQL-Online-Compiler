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
 await page.goto('https://127.0.0.1:3000/portal/compiler/'+language+'/');await page.waitForSelector('.monaco-editor');await page.waitForFunction(()=>!document.querySelector('#nativeRun').disabled);
 for(const theme of ['light','dark']){
  await page.evaluate(t=>{if(document.documentElement.dataset.theme!==t)document.querySelector('[data-theme-toggle]').click();},theme);
  await page.waitForTimeout(400);console.log(theme,await page.locator('#nativeBuildSettings').evaluate(el=>{const root=document.querySelector('.native-compiler'),s=getComputedStyle(root),b=getComputedStyle(el);return {color:b.color,background:b.backgroundColor,text:s.getPropertyValue('--text'),ink:s.getPropertyValue('--ink'),surface:s.getPropertyValue('--surface'),paper:s.getPropertyValue('--paper')};}));
 }
 await page.locator('#nativeCommandOpen').click();await page.locator('#nativeCommandQuery').fill('run history');await page.locator('#nativeCommandQuery').press('Enter');await page.waitForFunction(()=>document.querySelector('#nativeHistoryStatus').textContent.includes('entries'));await page.locator('#nativeHistoryList button').first().click();await page.waitForSelector('#nativeHistoryPreview');assert.match(await page.locator('#nativeHistoryPreview').innerText(),/files/);await page.locator('#nativeHistoryClose').click();
 await page.locator('#nativeCommandOpen').click();await page.locator('#nativeCommandQuery').fill('share code');await page.locator('#nativeCommandQuery').press('Enter');await page.locator('#nativeSharingClose').click();
 await page.locator('#nativeCommandOpen').click();await page.locator('#nativeCommandQuery').fill('new project file');page.once('dialog',d=>d.accept('helper.h'));await page.locator('#nativeCommandQuery').press('Enter');assert.equal(await page.locator('#nativeSourceLabel').innerText(),'helper.h');await page.locator('#nativeProjectFileList button').filter({hasText:language==='C'?'main.c':'main.cpp'}).click();
 await page.locator('#nativeExecutionTarget').selectOption('server');await page.waitForFunction(()=>!document.querySelector('#nativeRun').disabled);
 await page.evaluate(s=>document.querySelector('.native-compiler').nativeCompiler.editor.setValue(s),language==='C'?'#include <stdio.h>\nint main(void){int n;scanf("%d",&n);printf("answer=%d",n+1);return 0;}':'#include <iostream>\nint main(){int n;std::cin>>n;std::cout<<"answer="<<n+1;}');
 await page.locator('#nativeRun').click();await page.waitForFunction(()=>document.querySelector('#nativeRunStatus').textContent.startsWith('Running'));await page.evaluate(()=>document.querySelector('.native-compiler').nativeTerminal.focus());await page.keyboard.type('41');await page.keyboard.press('Enter');await page.waitForFunction(()=>document.querySelector('#nativeRunStatus').textContent==='Completed',{},{timeout:30000});assert.match(await page.locator('#nativeStdout').innerText(),/answer=42/);
 console.log(language,'history, sharing menu, new file, file switching and server live input OK');
}
assert.deepEqual(errors,[]);assert.deepEqual(missing,[]);console.log('PASS menus and live input');
}finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
