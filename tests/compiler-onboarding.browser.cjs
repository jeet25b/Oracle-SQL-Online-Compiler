const fs=require('fs'),path=require('path'),assert=require('assert/strict');const {chromium}=require(path.resolve(path.dirname(process.execPath),'../node_modules/playwright'));
(async()=>{const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe'}),accounts=new Map();
async function open(user,mode='dark'){
 const page=await browser.newPage({viewport:{width:1400,height:950}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.exposeFunction('onboardingRequest',(method,stage)=>{const p=accounts.get(user)||{setup:false,tour:false};if(method==='POST'){p[stage]=true;accounts.set(user,p);}return {...p};});
 let html=fs.readFileSync('templates/oracle_sql_workspace.html','utf8').replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi,'').replace(/\{%[\s\S]*?%\}/g,'').replace(/\{\{[\s\S]*?\}\}/g,'').replace(/<link[^>]+>/g,'');await page.setContent(html);
 await page.evaluate(({user,mode})=>{Object.defineProperty(document,'cookie',{get:()=> 'ora_csrf=qa-token'});document.body.dataset.userId=user;document.body.dataset.student='true';document.documentElement.dataset.theme=mode;document.querySelector('#connectionDot').classList.add('connected');window.fetch=async(url,options={})=>({ok:true,json:async()=>url==='/api/compiler/onboarding'?await window.onboardingRequest(options.method||'GET',options.body?JSON.parse(options.body).stage:null):{enabled:false}});},{user,mode});
 for(const f of ['palette.css','theme.css','oracle-sql-ide.css','oracle-sql-ide-extra.css','oracle-sql-ide-layout.css','setup-guide.css','compiler-introduction.css','compiler-feature-tour.css'])await page.addStyleTag({content:fs.readFileSync('online-oracle-compiler/'+f,'utf8')});
 for(const f of ['setup-guide.js','compiler-introduction.js','compiler-header.js','compiler-feature-tour.js','compiler-onboarding.js'])await page.addScriptTag({content:fs.readFileSync('online-oracle-compiler/'+f,'utf8')});return {page,errors};
}
try{
 for(const mode of ['dark','light']){
  const user='new-'+mode;let {page,errors}=await open(user,mode);
  await page.locator('.setup-guide-panel:not([hidden])').waitFor({state:'visible'});assert.equal(await page.locator('.compiler-tour-panel').isVisible(),false);assert.equal(await page.locator('#compilerIntroduction').isVisible(),false);
  await page.locator('[data-guide-next]').click();await page.locator('.compiler-tour-panel').waitFor({state:'visible'});assert.equal(accounts.get(user).setup,true);assert.equal(await page.locator('.setup-guide-panel').isVisible(),false);
  await page.locator('[data-tour-close]').click();await page.waitForFunction(()=>window.CompilerOnboarding.ready);assert.equal(accounts.get(user).tour,true);assert.deepEqual(errors,[]);await page.close();
  ({page,errors}=await open(user,mode));await page.waitForFunction(()=>window.CompilerOnboarding.ready);assert.equal(await page.locator('.setup-guide-panel').isVisible(),false);assert.equal(await page.locator('.compiler-tour-panel').isVisible(),false);assert.deepEqual(errors,[]);await page.close();
  console.log('PASS '+mode+': first-visit setup followed by tour; returning account is not prompted again.');
 }
 let {page}=await open('partial');await page.locator('.setup-guide-panel:not([hidden])').waitFor({state:'visible'});await page.locator('[data-guide-close]').click();await page.locator('.compiler-tour-panel').waitFor({state:'visible'});await page.close();
 ({page}=await open('partial'));await page.locator('.compiler-tour-panel').waitFor({state:'visible'});assert.equal(await page.locator('.setup-guide-panel').isVisible(),false);await page.close();console.log('PASS: refresh resumes the incomplete tour without repeating setup; account progress is separate.');
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exitCode=1});
