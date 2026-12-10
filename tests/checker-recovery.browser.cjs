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
(async()=>{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1365,height:1000}});
  for(const language of ['C','CPP']){
   await page.goto('http://127.0.0.1:'+server.address().port+'/'+language);
   await page.waitForSelector('#nfcFiles');
   const ext=language==='C'?'c':'cpp';
   if(language==='C'&&process.env.PORTAL_CP_EXAMPLE){
    await page.locator('#nfcFiles').setInputFiles(process.env.PORTAL_CP_EXAMPLE);
    await page.waitForFunction(()=>!document.querySelector('#nfcRunPrograms').disabled);
    assert.equal(await page.locator('#nfcProgram option').count(),17);
    await page.locator('#nfcCheck').click();
    await page.waitForFunction(()=>document.querySelector('#nfcStatus').textContent.startsWith('Finished.'),{},{timeout:180000});
    let ready=page.waitForEvent('download');await page.locator('#nfcDownload').click();let file=await ready;let result=JSON.parse(fs.readFileSync(await file.path(),'utf8'));
    assert.equal(result.action,'check');assert.equal(result.executed,false);assert.equal(result.programs.length,1);assert.equal(result.programs[0].status,'success',JSON.stringify(result.programs));
    await page.locator('#nfcRunMode').selectOption('multiple');await page.locator('#nfcProgramInput').fill('12 3');await page.locator('#nfcRunPrograms').click();
    await page.waitForFunction(()=>document.querySelector('#nfcStatus').textContent.startsWith('Finished.'),{},{timeout:180000});
    ready=page.waitForEvent('download');await page.locator('#nfcDownload').click();file=await ready;result=JSON.parse(fs.readFileSync(await file.path(),'utf8'));
    assert.equal(result.programs.length,17);assert.equal(result.programs[2].status,'compile_error');assert.ok(result.programs[2].message.includes('conio.h'));
    const unexpected=result.programs.filter(program=>program.number!==3&&program.status!=='success');assert.deepEqual(unexpected,[],JSON.stringify(unexpected));
    console.log('PASS actual 17-example lab: selected Check builds separately; 16 portable examples execute; Turbo C example gets isolated compatibility error');
    await page.reload();
   }

   const combined='#include <stdio.h>\nint shared(void){return 7;}\n// int main(){fake();}\nint main(void){printf("first %d\\n",shared());return 0;}\nint main(void){puts("second");return 0;}';
   await page.locator('#nfcFiles').setInputFiles([{name:'programs.txt',mimeType:'text/plain',buffer:Buffer.from(combined)}]);
   await page.waitForFunction(()=>!document.querySelector('#nfcRunPrograms').disabled);
   await page.locator('#nfcRunMode').selectOption('multiple');
   await page.locator('#nfcRunPrograms').click();
   await page.waitForFunction(()=>document.querySelector('#nfcStatus').textContent.startsWith('Finished.'),{},{timeout:180000});
   let downloadReady=page.waitForEvent('download');await page.locator('#nfcDownload').click();let downloaded=await downloadReady;
   let sequential=JSON.parse(fs.readFileSync(await downloaded.path(),'utf8'));
   assert.equal(sequential.programs.length,2);assert.equal(sequential.status,'success',JSON.stringify(sequential.programs));
   assert.equal(sequential.programs[0].stdout,'first 7\n');assert.equal(sequential.programs[1].stdout,'second\n');assert.equal(sequential.executed,true);
   console.log('PASS',language,'multiple main definitions run in source order with shared helpers and separate output');
   await page.locator('#nfcRunMode').selectOption('single');
   await page.locator('#nfcProgram').selectOption('1');
   await page.locator('#nfcRunPrograms').click();
   await page.waitForFunction(()=>document.querySelector('#nfcStatus').textContent.startsWith('Finished.'),{},{timeout:180000});
   downloadReady=page.waitForEvent('download');await page.locator('#nfcDownload').click();downloaded=await downloadReady;
   sequential=JSON.parse(fs.readFileSync(await downloaded.path(),'utf8'));
   assert.equal(sequential.runMode,'single');assert.equal(sequential.programs.length,1);assert.equal(sequential.programs[0].number,2);assert.equal(sequential.programs[0].stdout,'second\n');
   await page.locator('#nfcRunMode').selectOption('multiple');
   await page.locator('#nfcProgramChoices input[value="1"]').uncheck();
   await page.locator('#nfcProgramChoices input[value="0"]').uncheck();
   assert.equal(await page.locator('#nfcRunPrograms').isDisabled(),true);
   await page.locator('#nfcProgramChoices input[value="0"]').check();
   await page.locator('#nfcRunPrograms').click();
   await page.waitForFunction(()=>document.querySelector('#nfcStatus').textContent.startsWith('Finished.'),{},{timeout:180000});
   downloadReady=page.waitForEvent('download');await page.locator('#nfcDownload').click();downloaded=await downloadReady;
   sequential=JSON.parse(fs.readFileSync(await downloaded.path(),'utf8'));
   assert.equal(sequential.runMode,'multiple');assert.deepEqual(sequential.selectedPrograms,[1]);assert.equal(sequential.programs.length,1);assert.equal(sequential.programs[0].stdout,'first 7\n');
   console.log('PASS',language,'single-program selection, selected subset, no-selection guard and report program numbers');

   if(language==='C'){
    await page.reload();
    const recovery='#include <stdio.h>\nint missing(void);\nint main(void){for(;;){}}\nint main(void){return missing();}\nint main(void){puts("after errors");return 0;}';
    await page.locator('#nfcFiles').setInputFiles([{name:'recovery.c',mimeType:'text/plain',buffer:Buffer.from(recovery)}]);
    await page.waitForFunction(()=>!document.querySelector('#nfcRunPrograms').disabled);await page.locator('#nfcRunMode').selectOption('multiple');await page.locator('#nfcRunPrograms').click();
    await page.waitForFunction(()=>document.querySelector('#nfcStatus').textContent.startsWith('Finished.'),{},{timeout:180000});
    downloadReady=page.waitForEvent('download');await page.locator('#nfcDownload').click();downloaded=await downloadReady;sequential=JSON.parse(fs.readFileSync(await downloaded.path(),'utf8'));
    assert.deepEqual(sequential.programs.map(program=>program.status),['timeout','compile_error','success']);assert.equal(sequential.programs[2].stdout,'after errors\n');
    console.log('PASS runtime deadline and compile failure do not prevent subsequent programs');
    await page.locator('#nfcRunPrograms').click();await page.waitForFunction(()=>document.querySelector('#nfcStatus').textContent.includes(': running'));
    await page.locator('#nfcStop').click();await page.waitForFunction(()=>document.querySelector('#nfcStatus').textContent.startsWith('Stopped.'));
    assert.ok((await page.locator('#nfcStatus').innerText()).includes('1 of 3'));
    console.log('PASS stopping sequential execution prevents remaining programs');
   }
   await page.reload();

   assert.equal(await page.locator('#nfcBuildMode').isDisabled(),true);
   await page.locator('#nfcFiles').setInputFiles([{name:'CP-1_programs.txt',mimeType:'text/plain',buffer:Buffer.from('int main(void){return 0;}')}]);
   await page.waitForFunction(()=>!document.querySelector('#nfcCheck').disabled);
   assert.equal(await page.locator('#nfcEntry').inputValue(),'CP-1_programs.'+ext);
   assert.equal(await page.locator('#nfcEntry').isDisabled(),true);
   assert.equal(await page.locator('#nfcBuildMode').isDisabled(),true);
   assert.equal(await page.locator('#nfcStop').isDisabled(),true);
   assert.equal(await page.locator('#nfcDownload').isDisabled(),true);
   await page.locator('#nfcCheck').click();
   await page.waitForFunction(()=>document.querySelector('#nfcStop').disabled,{},{timeout:120000});
   assert.ok((await page.locator('#nfcStatus').innerText()).includes('Build passed'),await page.locator('#nfcStatus').innerText());
   assert.equal(await page.locator('#nfcDownload').isDisabled(),false);
   await page.locator('#nfcFiles').setInputFiles([{name:'extra.h',mimeType:'text/plain',buffer:Buffer.from('#define EXTRA 1')}]);
   await page.waitForFunction(()=>!document.querySelector('#nfcBuildMode').disabled);
   assert.equal(await page.locator('#nfcEntry').isDisabled(),false);
   await page.getByRole('button',{name:'Remove extra.h',exact:true}).click();
   assert.equal(await page.locator('#nfcBuildMode').isDisabled(),true);
   assert.equal(await page.locator('#nfcEntry').isDisabled(),true);
   console.log('PASS',language,'single txt source builds automatically; one/multiple-file controls and report availability behave correctly');
   await page.reload();

   assert.equal(await page.locator('#nfcEntry').isDisabled(),true);
   assert.ok((await page.locator('#nfcEntry').innerText()).includes('Choose a source file first'));
   await page.locator('#nfcFiles').setInputFiles([{name:'only.h',mimeType:'text/plain',buffer:Buffer.from('int helper(void);')}]);
   await page.waitForFunction(()=>document.querySelector('#nfcEntryHelp').textContent.includes('Only headers'));
   assert.equal(await page.locator('#nfcEntry').isDisabled(),true);
   assert.equal(await page.locator('#nfcChooseSource').count(),0);
   await page.locator('#nfcFiles').setInputFiles([{name:'main.'+ext,mimeType:'text/plain',buffer:Buffer.from('int main(void){return 0;}')}]);
   await page.waitForFunction(()=>!document.querySelector('#nfcEntry').disabled);
   assert.equal(await page.locator('#nfcEntry').inputValue(),'main.'+ext);
   await page.locator('#nfcFiles').setInputFiles([
    {name:'other.'+ext,mimeType:'text/plain',buffer:Buffer.from('int helper(void){return 1;}')},
    {name:'notes.pdf',mimeType:'text/plain',buffer:Buffer.from('not a source file')}
   ]);
   await page.waitForFunction(()=>document.querySelector('#nfcSelectionStatus').textContent.includes('Skipped notes.pdf'));
   await page.locator('#nfcEntry').selectOption('other.'+ext);
   assert.equal(await page.locator('#nfcPreviewName').innerText(),'other.'+ext);
   await page.locator('#nfcEntry').selectOption('main.'+ext);
   assert.equal(await page.locator('#nfcEntry').inputValue(),'main.'+ext);
   console.log('PASS',language,'empty/header-only states, uploaded-only sources, selection switching and mixed-file validation');

   await page.goto('http://127.0.0.1:'+server.address().port+'/'+language);
   await page.locator('#nfcFiles').setInputFiles([
    {name:'first.'+ext,mimeType:'text/plain',buffer:Buffer.from('#include "shared.h"\nint main(void){return VALUE;}')},
    {name:'second.'+ext,mimeType:'text/plain',buffer:Buffer.from('#include "shared.h"\nint main(void){return VALUE+1;}')},
    {name:'shared.h',mimeType:'text/plain',buffer:Buffer.from('#define VALUE 0')}
   ]);
   await page.waitForFunction(()=>!document.querySelector('#nfcCheck').disabled);
   assert.deepEqual(await page.locator('#nfcEntry option').allTextContents(),['first.'+ext,'second.'+ext]);
   await page.locator('#nfcBuildMode').selectOption('independent');
   for(const entry of ['first.'+ext,'second.'+ext]){
    await page.locator('#nfcEntry').selectOption(entry);await page.locator('#nfcCheck').click();
    await page.waitForFunction(()=>document.querySelector('#nfcStop').disabled,{},{timeout:120000});
    assert.ok((await page.locator('#nfcStatus').innerText()).includes('Build passed'),await page.locator('#nfcStatus').innerText());
    const downloadReady=page.waitForEvent('download');await page.locator('#nfcDownload').click();const download=await downloadReady;
    const report=JSON.parse(fs.readFileSync(await download.path(),'utf8'));
    assert.equal(report.entryPath,entry);assert.equal(report.options.buildMode,'independent');
    assert.deepEqual(report.files.map(f=>f.path),[entry,'shared.h']);
   }
   await page.locator('#nfcBuildMode').selectOption('related');
   assert.equal(await page.locator('#nfcDownload').isDisabled(),true);
   await page.locator('#nfcCheck').click();
   await page.waitForFunction(()=>document.querySelector('#nfcStop').disabled,{},{timeout:120000});
   assert.ok(!(await page.locator('#nfcStatus').innerText()).includes('Build passed'),'Related files with two main functions must fail');
   console.log('PASS',language,'independent programs build separately with headers; related programs detect duplicate main; reports match chosen build');
   await page.reload();

   const chooserReady=page.waitForEvent('filechooser');
   await page.locator('#nfcFiles').click();
   const chooser=await chooserReady;
   assert.equal(chooser.isMultiple(),true);
   await chooser.setFiles([
    {name:'1 program.'+ext.toUpperCase(),mimeType:'text/plain',buffer:Buffer.from('#include "maths.h"\nint main(void){for(;;){} return add(1,2);}')},
    {name:'maths.h',mimeType:'text/plain',buffer:Buffer.from('int add(int,int);')},
    {name:'maths.'+ext.toUpperCase(),mimeType:'text/plain',buffer:Buffer.from('int add(int a,int b){return a+b;}')}
   ]);
   await page.waitForFunction(()=>!document.querySelector('#nfcCheck').disabled);
   assert.ok((await page.locator('#nfcSelectionStatus').innerText()).includes('3 files selected'));
   assert.equal(await page.locator('#nfcFiles').evaluate(input=>input.files.length),3);
   console.log('PASS',language,'native file picker opens; numeric/spaced filenames and uppercase extensions accepted');
   await page.locator('#nfcCheck').click();
   await page.waitForFunction(()=>document.querySelector('#nfcStop').disabled,{},{timeout:120000});
   assert.ok((await page.locator('#nfcStatus').innerText()).includes('Build passed'),await page.locator('#nfcStatus').innerText());
   console.log('PASS',language,'multi-file compile/link; infinite-loop program was not executed');
   for(const theme of ['light','dark']){
    await page.evaluate(theme=>{document.documentElement.dataset.theme=theme;document.body.dataset.theme=theme;},theme);
    await page.screenshot({path:path.join(process.env.TEMP,'portal-checker-'+language+'-'+theme+'.png'),fullPage:true});
   }
   const download=page.waitForEvent('download');await page.locator('#nfcDownload').click();const item=await download;const report=JSON.parse(fs.readFileSync(await item.path(),'utf8'));assert.equal(report.executed,false);assert.equal(report.status,'success');
   const errors=await page.evaluate(async language=>await new Promise(resolve=>{
    const worker=new Worker('/portal/assets/native-wasm-worker.js');
    worker.onmessage=({data})=>{if(data.type==='done'){worker.terminate();resolve(data);}};
    worker.onerror=event=>{worker.terminate();resolve({status:'worker_error',message:event.message});};
    worker.postMessage({language,mode:'check',entryPath:language==='C'?'broken.c':'broken.cpp',files:[{path:language==='C'?'broken.c':'broken.cpp',contents:'int missing(void); int main(void){return missing();}'}],options:{standard:language==='C'?'c17':'c++20'}});
   }),language);
   assert.equal(errors.status,'compile_error',JSON.stringify(errors));console.log('PASS',language,'missing symbol detected at link time');
  }
 }finally{await browser.close();await new Promise(resolve=>server.close(resolve));}
})().catch(error=>{console.error(error);process.exitCode=1;server.close();});
