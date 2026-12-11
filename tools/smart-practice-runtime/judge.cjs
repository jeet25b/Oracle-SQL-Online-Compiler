/* Server-owned browser checker; expected outputs never enter the guest. */
'use strict';
const fs=require('node:fs'),path=require('node:path');
const {chromium}=require('./node_modules/playwright-core');
const root=path.resolve(__dirname,'../..'),assets=path.join(root,'online-oracle-compiler');
let browser,finished=false,deadline;
function finish(value){if(finished)return;finished=true;clearTimeout(deadline);process.stdout.write(JSON.stringify(value));}
async function main(){
 let raw='';for await(const chunk of process.stdin){raw+=chunk;if(raw.length>300000)throw Error('Request too large');}
 const data=JSON.parse(raw);if(!['C','CPP','PYTHON'].includes(data.language)||typeof data.source!=='string'||Buffer.byteLength(data.source)>65536||!Array.isArray(data.inputs)||data.inputs.length>5)throw Error('Invalid checker request');
 const executablePath=process.env.SMART_PRACTICE_CHROME||'C:/Program Files/Google/Chrome/Application/chrome.exe';
 browser=await chromium.launch({executablePath,headless:true,chromiumSandbox:true,args:['--disable-background-networking','--js-flags=--max-old-space-size=256']});
 deadline=setTimeout(async()=>{try{await browser.close();}finally{finish({error:'Checker time limit reached'});}},55000);
 const tests=[];
 for(const input of data.inputs){
  const context=await browser.newContext({acceptDownloads:false,serviceWorkers:'block'});
  await context.routeWebSocket('**/*',socket=>socket.close());
  await context.route('**/*',async route=>{
   const url=new URL(route.request().url()),headers={'Cross-Origin-Opener-Policy':'same-origin','Cross-Origin-Embedder-Policy':'require-corp','Cross-Origin-Resource-Policy':'same-origin'};
   if(url.origin!=='https://practice.invalid')return route.abort();
   if(url.pathname==='/')return route.fulfill({headers,contentType:'text/html',body:'<!doctype html><title>Isolated practice check</title>'});
   let file;
   if(['/portal/assets/native-wasm-worker.js','/portal/assets/native-programs.js','/portal/assets/smart-practice-worker.js'].includes(url.pathname))file=path.join(assets,path.basename(url.pathname));
   else if(url.pathname.startsWith('/portal/vendor/clang-wasm/')||url.pathname.startsWith('/portal/vendor/pyodide/')){file=path.resolve(assets,url.pathname.slice('/portal/'.length));if(!file.startsWith(path.join(assets,'vendor')+path.sep))return route.abort();}
   if(!file||!fs.existsSync(file)||!fs.statSync(file).isFile())return route.abort();
   const ext=path.extname(file),types={'.js':'application/javascript','.wasm':'application/wasm','.json':'application/json','.zip':'application/zip'};
   return route.fulfill({headers,contentType:types[ext]||'application/octet-stream',body:fs.readFileSync(file)});
  });
  try{
   const page=await context.newPage();await page.goto('https://practice.invalid/');
   const result=await page.evaluate(({language,source,input})=>new Promise(resolve=>{
    const worker=new Worker(language!=='PYTHON'?'/portal/assets/native-wasm-worker.js':'/portal/assets/smart-practice-worker.js');
    let bytes=0;const end=value=>{clearTimeout(timer);worker.terminate();resolve(value);};
    const timer=setTimeout(()=>end({status:'time_limit',stdout:'',stderr:'Case exceeded 10 seconds'}),10000);
    worker.onerror=()=>end({status:'runtime_error',stdout:'',stderr:'Runtime could not complete'});
    worker.onmessage=({data})=>{
     if(data.type==='output'){bytes+=String(data.text||'').length;if(bytes>65536)end({status:'output_limit',stdout:'',stderr:'Output limit exceeded'});}
     if(data.done===true||data.type==='done')end({status:data.status||'runtime_error',stdout:String(data.stdout||'').slice(0,65536),stderr:String(data.stderr||data.message||'').slice(0,12000)});
    };
    if(language!=='PYTHON'){const entry=language==='CPP'?'main.cpp':'main.c';worker.postMessage({language,mode:'run_main',entryPath:entry,programIndex:0,files:[{path:entry,contents:source}],options:{standard:language==='CPP'?'c++20':'c17',profile:'debug'},stdin:input});}
    else worker.postMessage({source,input});
   }),{language:data.language,source:data.source,input});
   tests.push(result);
  }finally{await context.close();}
 }
 finish({tests});
}
main().catch(error=>finish({error:String(error.message||error).slice(0,400)})).finally(async()=>{clearTimeout(deadline);await browser?.close();});
