const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),http=require('node:http');
const {chromium}=require(path.resolve(path.dirname(process.execPath),'../node_modules/playwright'));
const root=process.cwd();
const server=http.createServer((req,res)=>{
 const url=new URL(req.url,'http://localhost');
 if(url.pathname==='/'){
  let html=fs.readFileSync(path.join(root,'templates/oracle_sql_workspace.html'),'utf8');
  html=html.replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi,'').replace(/\{%[\s\S]*?%\}/g,'').replace(/\{\{[\s\S]*?\}\}/g,'');
  html=html.replace('data-user-id=""',`data-user-id="${url.searchParams.get('user')||'qa-student'}"`).replace('data-student=""','data-student="true"');
  html=html.replace('</body>',`<script src="/portal/assets/compiler-introduction.js"></script><script src="/portal/assets/compiler-header.js"></script></body>`);
  if(url.searchParams.has('busy'))html=html.replace('</body>','<dialog id="busyDialog" open><button>Existing connection help</button></dialog></body>');
  res.setHeader('Content-Type','text/html;charset=utf-8');res.end(html);return;
 }
 const file=url.pathname.startsWith('/portal/assets/')?path.join(root,'online-oracle-compiler',path.basename(url.pathname)):path.join(root,path.basename(url.pathname));
 if(!fs.existsSync(file)){res.statusCode=404;res.end();return;}
 res.setHeader('Content-Type',file.endsWith('.css')?'text/css':file.endsWith('.js')?'text/javascript':'text/plain');res.end(fs.readFileSync(file));
});
(async()=>{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe'});
 const address=`http://127.0.0.1:${server.address().port}`;
 try{
  for(const mode of ['light','dark']){
   const context=await browser.newContext({viewport:{width:1365,height:900},permissions:['clipboard-read','clipboard-write']});
   const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
   await page.route('https://**',r=>r.abort());
   await page.goto(address);await page.evaluate(mode=>document.documentElement.dataset.theme=mode,mode);
   await page.locator('.compiler-help-menu > summary').click();await page.getByRole('button',{name:'Compiler introduction',exact:true}).click();
   const dialog=page.locator('#compilerIntroduction');await dialog.waitFor({state:'visible'});
   assert.match(await dialog.innerText(),/Welcome to Oracle SQL Compiler/);
   await page.getByRole('button',{name:'3. Try your first query',exact:true}).click();
   await page.getByRole('button',{name:'Copy practice query',exact:true}).click();
   assert.match(await page.evaluate(()=>navigator.clipboard.readText()),/SELECT 'Hello, Oracle!'/);
   assert.equal(await page.locator('#sqlEditor').inputValue(),'');
   const colors=await dialog.evaluate(d=>({bg:getComputedStyle(d).backgroundColor,fg:getComputedStyle(d).color}));
   console.log(mode+' dialog colors: '+JSON.stringify(colors));assert.notEqual(colors.bg,colors.fg);
   await page.setViewportSize({width:390,height:780});
   assert.equal(await dialog.evaluate(d=>d.scrollWidth<=d.clientWidth+1),true);
   await page.screenshot({path:path.join(process.env.TEMP,'compiler-introduction-'+mode+'.png')});
   await page.keyboard.press('Escape');assert.equal(await dialog.isVisible(),false);
   await page.reload();await page.waitForTimeout(2100);assert.equal(await dialog.isVisible(),false);
   await page.locator('.compiler-help-menu > summary').click();
   await page.getByRole('button',{name:'Compiler introduction',exact:true}).click();assert.equal(await dialog.isVisible(),true);
   await page.getByRole('button',{name:'5. Explore, practise, and keep your work',exact:true}).click();
   await page.getByRole('button',{name:'Start practising',exact:true}).click();
   assert.equal(await page.locator('.compiler-help-menu > summary').evaluate(e=>e===document.activeElement),true);
   assert.deepEqual(errors,[]);await context.close();
   console.log('PASS '+mode+': manual introduction, step navigation, copy, untouched editor, mobile fit, Escape, remembered dismissal, reopen, finish and focus restoration.');
  }
  const page=await browser.newPage();await page.route('https://**',r=>r.abort());
  await page.goto(address+'/?busy=1');await page.waitForTimeout(2200);assert.equal(await page.locator('#compilerIntroduction').isVisible(),false);
  await page.evaluate(()=>document.querySelector('#busyDialog').close());await page.locator('.compiler-help-menu > summary').click();await page.getByRole('button',{name:'Compiler introduction',exact:true}).click();await page.locator('#compilerIntroduction').waitFor({state:'visible'});
  await page.keyboard.press('Escape');await page.goto(address+'/?user=another-student');await page.locator('.compiler-help-menu > summary').click();await page.getByRole('button',{name:'Compiler introduction',exact:true}).click();await page.locator('#compilerIntroduction').waitFor({state:'visible'});
  console.log('PASS: conceptual introduction remains available manually; automatic onboarding is tested separately.');await page.close();
 }finally{await browser.close();await new Promise(resolve=>server.close(resolve));}
})().catch(e=>{console.error(e);server.close();process.exitCode=1});
