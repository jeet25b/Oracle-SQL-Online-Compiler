/* Browser-only compiler. Check builds only; run_main executes one selected main. */
'use strict';
importScripts('/portal/assets/native-programs.js?v=20261122-workflow10');
importScripts('/portal/vendor/clang-wasm/dist/clang-wasm-toolchain.global.js');
self.onmessage=async ({data})=>{
 const started=performance.now();let toolchain;
 try{
  const {language,files,entryPath,options={}}=data;
  if(!['check','check_main','run_main'].includes(data.mode))throw Error('This worker supports project checking only.');
  const standards=language==='C'?['c11','c17','c23']:language==='CPP'?['c++14','c++17','c++20','c++23']:[];
  if(!standards.includes(options.standard))throw Error('Unsupported language standard.');
  if(!Array.isArray(files)||files.length<1||files.length>20)throw Error('Select 1–20 files.');
  const names=new Set();let bytes=0;
  for(const file of files){
   const allowed=language==='C'?/\.(c|h)$/i:/\.(cpp|cc|cxx|h|hpp|hh|hxx)$/i;
   if(typeof file.path!=='string'||!/^[A-Za-z0-9_][A-Za-z0-9_. -]{0,119}$/.test(file.path)||!allowed.test(file.path)||names.has(file.path.toLowerCase()))throw Error('Invalid or duplicate project filename.');
   if(typeof file.contents!=='string'||file.contents.includes('\0'))throw Error('Use UTF-8 source text without NUL.');
   names.add(file.path.toLowerCase());bytes+=new TextEncoder().encode(file.contents).length;
  }
  if(bytes>65536)throw Error('Maximum 64 KB of source text.');
  let entry=files.find(f=>f.path===entryPath);
  if(!entry||!(language==='C'?/\.c$/i:/\.(cpp|cc|cxx)$/i).test(entryPath))throw Error('Choose a primary source file.');
  if(['check_main','run_main'].includes(data.mode))entry={...entry,contents:self.NativePrograms.select(entry.contents,data.programIndex)};
  postMessage({type:'progress',text:'Loading local browser compiler…'});
  toolchain=await self.clangWasmToolchain.createToolchain({baseUrl:new URL('/portal/vendor/clang-wasm/assets/',location.origin).href});
  postMessage({type:'compiling'});
  const flags=['-std='+options.standard,'-I.','-Wall','-Wextra','-pedantic','-ferror-limit','20',...self.clangWasmToolchain.CLANG_DRIVER_DEFAULT_ARGS];
  const optimization={debug:'-O0',balanced:'-O1',release:'-O2',performance:'-O3',size:'-Os'};
  flags.push(optimization[options.profile]||'-O0');
  if(options.optimizationReport)flags.push('-Rpass=loop-vectorize','-Rpass-missed=loop-vectorize');
  if(options.warnings==='strict')flags.push('-Wshadow','-Wconversion','-Wformat=2','-Wundef');
  if(options.warningsAsErrors)flags.push('-Werror');
  const buildMode=options.buildMode||'related';
  if(!['related','independent'].includes(buildMode))throw Error('Choose a supported build mode.');
  const buildFiles=buildMode==='independent'?files.filter(file=>file.path===entryPath||/\.(h|hpp|hh|hxx)$/i.test(file.path)):files;
  const normalized=buildFiles.map(file=>({...file,contents:file.path===entryPath?entry.contents:file.contents,path:file.path.replace(/\.(c|cpp|cc|cxx)$/i,extension=>extension.toLowerCase())}));
  // Browser WASI stdout is not a terminal: disable libc buffering for runs so
  // prompts without a newline reach the UI before a blocking stdin read.
  if(data.mode==='run_main'){
   let helper=language==='C'?'portal_prompt_stdio.c':'portal_prompt_stdio.cpp';while(normalized.some(file=>file.path.toLowerCase()===helper.toLowerCase()))helper='_'+helper;
   normalized.push({path:helper,contents:'#include <stdio.h>\n__attribute__((constructor)) static void portal_prompt_stdio_init(void){setvbuf(stdout,0,_IONBF,0);setvbuf(stderr,0,_IONBF,0); }\n'});
  }
  const buildEntry=entryPath.replace(/\.(c|cpp|cc|cxx)$/i,extension=>extension.toLowerCase());
  const result=await toolchain.lock(()=>toolchain.captureCompilerOutput(()=>toolchain.runtime.compileArtifact(entry.contents,{language,fileName:buildEntry,activePath:buildEntry,workspaceFiles:normalized.map(f=>({path:f.path,content:f.contents})),compileArgs:flags})));
  const stderr=self.clangWasmToolchain.compilerDiagnostics(result.raw).join('\n').slice(0,65536);
  const compatibilityHint=/conio\.h.*file not found/i.test(stderr)?'This example uses conio.h (Turbo C), which is unavailable in the browser WASI compiler. Use a portable version with stdio.h; other examples can still be processed.':null;
  const diagnostics=stderr.split('\n').flatMap(line=>{const m=line.match(/^(.*?):(\d+):(\d+):\s*(warning|error|fatal error|note):\s*(.*)$/);return m?[{file:m[1],line:Number(m[2]),column:Number(m[3]),severity:m[4].includes('error')?'error':m[4],message:m[5]}]:[];});
  postMessage({type:'diagnostics',diagnostics,stderr});
  if(data.mode==='run_main'&&!result.error){
   let stdout='',runtimeStderr='',outputBytes=0,sent=false;
   const header=data.inputBuffer?new Int32Array(data.inputBuffer,0,4):null,shared=header?new Uint8Array(data.inputBuffer,16):null;
   const replay=Array.isArray(data.rememberedInputs)?data.rememberedInputs.slice():[];
   if(replay.some(value=>typeof value!=='string')||new TextEncoder().encode(replay.join('')).length>32768)throw Error('Remembered input exceeds 32 KB.');
   const input=String(data.stdin||'');if(new TextEncoder().encode(input).length>32768)throw Error('Maximum 32 KB of standard input.');
   const output=(kind,chunk)=>{outputBytes+=new TextEncoder().encode(chunk).length;if(outputBytes>65536)throw Error('Program output limit reached.');if(kind==='stdout')stdout+=chunk;else runtimeStderr+=chunk;postMessage({type:'output',stream:kind,text:chunk});};
   postMessage({type:'running'});
   try{
    const run=await toolchain.execute(result.result,{stdin:()=>{
     if(!sent&&input){sent=true;return input;}sent=true;
     if(replay.length){const text=replay.shift();postMessage({type:'input_replayed',input:text});return text;}
     if(!header)return null;
     Atomics.store(header,0,0);postMessage({type:'input_needed'});
     while(Atomics.load(header,0)===0)Atomics.wait(header,0,0);
     const state=Atomics.load(header,0);if(state===2){postMessage({type:'input_resumed'});return null;}
     const text=new TextDecoder().decode(shared.slice(0,Atomics.load(header,1)));postMessage({type:'input_resumed',input:text});return text;
    },stdout:chunk=>output('stdout',chunk),stderr:chunk=>output('stderr',chunk),maxWasmMemoryBytes:268435456});
    postMessage({type:'done',status:run.exitCode===0?'success':'runtime_error',stdout,stderr:runtimeStderr,exitCode:run.exitCode,executed:true,diagnostics,durationMs:Math.round(performance.now()-started)});
   }catch(error){postMessage({type:'done',status:'runtime_error',message:error.message,stdout,stderr:runtimeStderr,executed:true,diagnostics});}
   return;
  }

  postMessage({type:'done',status:result.error?'compile_error':'success',message:result.error?(compatibilityHint||stderr||result.error.message):'Build passed — program not executed.',stderr,diagnostics,executed:false,durationMs:Math.round(performance.now()-started)});
 }catch(error){postMessage({type:'done',status:'runner_error',message:error.message,executed:false});}
 finally{toolchain?.dispose();}
};
