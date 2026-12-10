const fs=require('fs'),path=require('path'),http=require('http'),assert=require('assert/strict');
const {chromium}=require(path.join(process.env.TEMP,'portal-checker-playwright/package'));
const root=process.cwd();
const server=http.createServer((req,res)=>{
 const pathname=new URL(req.url,'http://localhost').pathname;
 res.setHeader('Cross-Origin-Opener-Policy','same-origin');res.setHeader('Cross-Origin-Embedder-Policy','require-corp');
 let file;
 if(['/C','/CPP'].includes(pathname))file=path.join(process.env.TEMP,'portal-checker-'+pathname.slice(1)+'.html');
 else if(pathname.startsWith('/portal/assets/'))file=path.join(root,'online-oracle-compiler',pathname.slice(15));
 else if(pathname.startsWith('/portal/vendor/'))file=path.join(root,'online-oracle-compiler/vendor',pathname.slice(15));
 if(!file||!fs.existsSync(file)||!fs.statSync(file).isFile()){res.statusCode=404;res.end();return;}
 res.setHeader('Content-Type',file.endsWith('.js')?'text/javascript':file.endsWith('.css')?'text/css':file.endsWith('.html')?'text/html':file.endsWith('.json')?'application/json':'application/octet-stream');
 fs.createReadStream(file).pipe(res);
});

(async()=>{await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});try{
 const context=await browser.newContext();const page=await context.newPage();page.setDefaultTimeout(20000);page.on('pageerror',error=>console.log('PAGE ERROR',error.message));
 for(const language of ['C','CPP']){
 await page.goto('http://127.0.0.1:'+server.address().port+'/'+language);await page.evaluate(()=>localStorage.clear());await page.reload();
 const code=language==='C'?'#include <stdio.h>\nint main(){int a,b;printf("first? ");scanf("%d",&a);printf("second? ");scanf("%d",&b);printf("sum=%d",a+b);return 0;}':'#include <iostream>\nint main(){int a,b;std::cout<<"first? "<<std::flush;std::cin>>a;std::cout<<"second? "<<std::flush;std::cin>>b;std::cout<<"sum="<<a+b;return 0;}';
 await page.locator('#nfcFiles').setInputFiles([{name:'input.txt',mimeType:'text/plain',buffer:Buffer.from(code)}]);await page.waitForFunction(()=>!document.querySelector('#nfcRunPrograms').disabled);
 await page.locator('#nfcTitle').fill('Input practice');await page.locator('#nfcRunPrograms').click();
 await page.waitForFunction(()=>!document.querySelector('#nfcInputControls').hidden||document.querySelector('#nfcStatus').textContent.startsWith('Finished.'),{},{timeout:120000});assert.equal(await page.locator('#nfcInputPanel').isVisible(),true,await page.locator('#nfcReport').innerText());
 assert.ok((await page.locator('#nfcLiveOutput').innerText()).includes('first?'),await page.locator('#nfcLiveOutput').innerText());assert.equal(await page.locator('#nfcProgress > li #nfcInputPanel').count(),1);assert.ok((await page.locator('#nfcTerminalHeading').innerText()).includes('Program 1'));console.log(language,'input prompt and terminal positioned under active program');await page.waitForTimeout(6000);assert.equal(await page.locator('#nfcInputPanel').isVisible(),true);
 await page.locator('#nfcLiveInput').fill('12');await page.locator('#nfcSendInput').click();
 await page.waitForFunction(()=>!document.querySelector('#nfcInputControls').hidden);
 assert.ok((await page.locator('#nfcLiveOutput').innerText()).includes('second?'),await page.locator('#nfcLiveOutput').innerText());console.log(language,'second input prompt displayed');await page.locator('#nfcLiveInput').fill('3');await page.locator('#nfcSendInput').click();
 await page.waitForFunction(()=>document.querySelector('#nfcStatus').textContent.startsWith('Finished.'));
 assert.ok((await page.locator('#nfcReport').innerText()).includes('sum=15'),await page.locator('#nfcReport').innerText());

 await page.locator('#nfcRunPrograms').click();await page.waitForFunction(()=>document.querySelector('#nfcStatus').textContent.startsWith('Finished.'),{},{timeout:120000});assert.ok((await page.locator('#nfcReport').innerText()).includes('sum=15'));
 page.once('dialog',dialog=>dialog.accept());await page.locator('#nfcClear').click();await page.locator('#nfcFiles').setInputFiles([{name:'renamed.txt',mimeType:'text/plain',buffer:Buffer.from(code)}]);await page.waitForFunction(()=>!document.querySelector('#nfcRunPrograms').disabled);await page.locator('#nfcRunPrograms').click();await page.waitForFunction(()=>document.querySelector('#nfcStatus').textContent.startsWith('Finished.'),{},{timeout:120000});assert.ok((await page.locator('#nfcReport').innerText()).includes('sum=15'));await page.locator('#nfcReuseInputs').uncheck();
 console.log('PASS',language,'input replay for repeated run and renamed re-upload, with opt-out');
 console.log(language,'run completed');await page.reload();assert.equal(await page.locator('#nfcTitle').inputValue(),'Input practice');assert.equal(await page.locator('#nfcFileList>li').count(),1);assert.ok((await page.locator('#nfcReport').innerText()).includes('sum=15'));assert.ok(await page.locator('#nfcHistory li').count()>=3);
 const cdp=await context.newCDPSession(page);await cdp.send('Network.setCacheDisabled',{cacheDisabled:true});await page.reload();assert.equal(await page.locator('#nfcFileList>li').count(),1);
 await page.locator('#nfcRunPrograms').click();await page.waitForFunction(()=>!document.querySelector('#nfcInputControls').hidden,{},{timeout:120000});await page.reload();assert.equal(await page.locator('#nfcContinue').isDisabled(),false);await page.locator('#nfcContinue').click();await page.waitForFunction(()=>!document.querySelector('#nfcInputControls').hidden,{},{timeout:120000});await page.locator('#nfcEndInput').click();await page.waitForFunction(()=>document.querySelector('#nfcStatus').textContent.startsWith('Finished.'));
 console.log('PASS',language,'interactive reads, >5s input wait, source/report/history refresh recovery, interruption/continue and EOF');

 await page.locator('#nfcRunPrograms').click();await page.waitForFunction(()=>!document.querySelector('#nfcInputControls').hidden,{},{timeout:120000});await page.locator('#nfcStop').click();await page.waitForFunction(()=>document.querySelector('#nfcStatus').textContent.startsWith('Stopped.'));assert.equal(await page.locator('#nfcRetry').isDisabled(),false);await page.locator('#nfcRetry').click();await page.waitForFunction(()=>!document.querySelector('#nfcInputControls').hidden,{},{timeout:120000});await page.locator('#nfcLiveInput').fill('4 5');await page.locator('#nfcSendInput').click();await page.waitForFunction(()=>document.querySelector('#nfcStatus').textContent.startsWith('Finished.'));assert.ok((await page.locator('#nfcReport').innerText()).includes('sum=9'));
 console.log('PASS',language,'retry stopped program with new interactive input');
 for(const theme of ['light','dark']){await page.evaluate(theme=>{document.documentElement.dataset.theme=theme;document.body.dataset.theme=theme;},theme);await page.screenshot({path:path.join(process.env.TEMP,'checker-workflow-'+language+'-'+theme+'.png'),fullPage:true});}
 }
 }finally{await browser.close();server.close();}})().catch(error=>{console.error(error);process.exitCode=1;server.close();});
