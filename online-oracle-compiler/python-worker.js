/* Pinned local CPython/Pyodide runtime; never executes on the host. */
'use strict';
importScripts('/portal/vendor/pyodide/pyodide.js');
let runtime;
self.onmessage=async({data})=>{
 try {
  postMessage({type:'status',text:'Loading Python…'});
  runtime=await loadPyodide({indexURL:'/portal/vendor/pyodide/'});
  const control=new Int32Array(data.input,0,4),bytes=new Uint8Array(data.input,16),decoder=new TextDecoder();
  runtime.setStdin({stdin(){
   postMessage({type:'input'});
   while(Atomics.load(control,0)===0){Atomics.wait(control,0,0,100);runtime.checkInterrupt();}
   const state=Atomics.load(control,0);
   if(state===2)return null;
   const text=decoder.decode(bytes.slice(0,Atomics.load(control,1)));
   Atomics.store(control,0,0);postMessage({type:'consumed'});return text;
  },isatty:true});
  let total=0;
  function output(chunk){total+=chunk.length;if(total>200000)throw Error('Output limit reached (200 KB).');postMessage({type:'output',text:chunk});}
  const decoderOut=new TextDecoder();
  runtime.setStdout({write(buffer){output(decoderOut.decode(buffer,{stream:true}));return buffer.length;},isatty:true});
  runtime.setStderr({write(buffer){output(new TextDecoder().decode(buffer));return buffer.length;},isatty:true});
  postMessage({type:'status',text:'Running Python'});
  const files=Array.isArray(data.files)?data.files:[{path:'main.py',contents:data.source}];
  let size=0;for(const file of files){if(!/^[A-Za-z_][A-Za-z0-9_.-]*\.py$/.test(file.path)||typeof file.contents!=='string')throw Error('Invalid Python project file.');size+=new TextEncoder().encode(file.contents).length;if(size>65536||files.length>20)throw Error('Maximum 20 files totalling 64 KB.');runtime.FS.writeFile('/home/pyodide/'+file.path,file.contents);}
  const entry=data.entry||'main.py';if(!files.some(file=>file.path===entry))throw Error('Choose a Python source file.');
  if(data.mode==='check'){
   for(const file of files){runtime.globals.set('_portal_filename',file.path);runtime.runPython("import ast\nast.parse(open('/home/pyodide/' + _portal_filename).read(), filename=_portal_filename)");}
  }else{runtime.globals.set('_portal_entry',entry);runtime.runPython("import runpy\nrunpy.run_path('/home/pyodide/' + _portal_entry, run_name='__main__')");}
  postMessage({type:'done',ok:true});
 } catch(error){postMessage({type:'output',text:'\n'+String(error.message||error)+'\n'});postMessage({type:'done',ok:false});}
};
