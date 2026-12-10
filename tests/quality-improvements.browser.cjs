const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const root=process.argv[2]||path.resolve(__dirname,'..');
const read=n=>fs.readFileSync(path.join(root,n),'utf8');
(async()=>{
 const browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH ? {executablePath:process.env.CHROME_PATH} : {})});
 try{
  const page=await browser.newPage({viewport:{width:1280,height:800}});
  await page.setContent('<textarea id="editor" style="width:400px;height:200px">select 1;</textarea>');
  await page.evaluate(()=>{window.styleReads=0;const original=window.getComputedStyle;window.getComputedStyle=(...args)=>{if(new Error().stack.includes('refresh'))window.styleReads++;return original(...args)};});
  const editor=read('global-controls.js').split('// Paint invisible Unicode characters')[1].split('// Keep anchored menus')[0];
  await page.addScriptTag({content:editor.slice(editor.indexOf('\n'))});
  await page.waitForTimeout(1400);
  const before=await page.evaluate(()=>window.styleReads);
  await page.waitForTimeout(1250);
  assert.equal(await page.evaluate(()=>window.styleReads),before,'Idle editor must not read computed styles');
  await page.evaluate(()=>document.querySelector('#editor').value='a\u200bb');
  await page.waitForFunction(()=>document.querySelector('.invisible-character-zero')?.textContent==='\u200b');
  await page.locator('#editor').fill('ordinary text');
  await page.waitForFunction(()=>document.querySelector('.invisible-character-overlay pre').textContent==='ordinary text');
  console.log('PASS idle editor avoids repeated computed styles; programmatic loads and typing update overlays');
  await page.close();
  const n=await browser.newPage();
  await n.setContent('<div data-notification-center><button data-notification-toggle></button><div data-notification-menu hidden><div data-notification-list></div></div><span data-notification-count></span></div>');
  await n.evaluate(()=>{window.requests=0;window.tick=null;window.isHidden=false;Object.defineProperty(document,'hidden',{get:()=>window.isHidden});window.setInterval=fn=>{window.tick=fn;return 1};window.fetch=()=>{window.requests++;return new Promise(resolve=>window.finish=()=>resolve({ok:true,json:async()=>({unread:0,notifications:[]})}))};});
  await n.addScriptTag({content:read('online-oracle-compiler/notifications.js')});
  await n.evaluate(()=>window.tick());assert.equal(await n.evaluate(()=>requests),1,'Do not overlap requests');
  await n.evaluate(()=>window.finish());await n.waitForTimeout(30);
  await n.evaluate(()=>{window.isHidden=true;window.tick()});assert.equal(await n.evaluate(()=>requests),1,'Hidden tab must not poll');
  await n.evaluate(()=>{window.isHidden=false;document.dispatchEvent(new Event('visibilitychange'))});assert.equal(await n.evaluate(()=>requests),2,'Visible tab refreshes');
  await n.close();console.log('PASS notification polling skips hidden tabs and overlapping requests, resumes on visibility');
  const p=await browser.newPage({viewport:{width:1280,height:800}});
  await p.setContent('<html><body class="dashboard-page"><nav><a class="side-link active" href="#a">Classwork</a><a class="side-link" href="#b">Shared Code</a></nav><input placeholder="Search classes"><button>Search</button><span class="notification-count">3</span></body></html>');
  for(const file of ['styles.css','dashboard.css','palette.css','theme.css'])await p.addStyleTag({content:read('online-oracle-compiler/'+file)});
  for(const mode of ['light','dark']){
   await p.evaluate(m=>document.documentElement.dataset.theme=m,mode);await p.waitForTimeout(250);
   const normal=await p.locator('.side-link.active').evaluate(el=>getComputedStyle(el).backgroundColor);
   await p.locator('.side-link:not(.active)').hover();
   const hover=await p.locator('.side-link:not(.active)').evaluate(el=>getComputedStyle(el).backgroundColor);
   assert.notEqual(normal,hover,mode+' selected differs from hover');
   await p.locator('.side-link.active').hover();await p.waitForTimeout(200);
   assert.equal(await p.locator('.side-link.active').evaluate(el=>getComputedStyle(el).backgroundColor),normal,mode+' selection survives hover');
   await p.locator('input').focus();assert.equal(await p.locator('input').evaluate(el=>getComputedStyle(el).outlineStyle),'solid');
  }
  await p.emulateMedia({reducedMotion:'reduce'});
  assert.equal(await p.locator('.side-link').first().evaluate(el=>getComputedStyle(el).transitionDuration),'1e-05s');
  await p.setViewportSize({width:390,height:844});assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  await p.close();console.log('PASS light/dark selected versus hover, keyboard focus, reduced motion and narrow viewport');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
