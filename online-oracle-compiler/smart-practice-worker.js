/* One case, one new browser Python runtime. No host interpreter. */
'use strict';
importScripts('/portal/vendor/pyodide/pyodide.js');
self.onmessage=async({data})=>{
 let stdout='',stderr='';
 const capture=(name,text)=>{if(stdout.length+stderr.length+text.length>65536)throw Error('Output limit exceeded');if(name==='stdout')stdout+=text;else stderr+=text;};
 try{
  const python=await loadPyodide({indexURL:'/portal/vendor/pyodide/'});
  let lines=String(data.input).replace(/\r\n?/g,'\n').split('\n');if(lines.at(-1)==='')lines.pop();
  python.setStdin({stdin:()=>lines.length?lines.shift():null});
  const out=new TextDecoder(),err=new TextDecoder();
  python.setStdout({write(b){capture('stdout',out.decode(b,{stream:true}));return b.length;}});
  python.setStderr({write(b){capture('stderr',err.decode(b,{stream:true}));return b.length;}});
  python.FS.writeFile('/home/pyodide/main.py',data.source);
  python.runPython("import runpy\ntry:\n    runpy.run_path('/home/pyodide/main.py', run_name='__main__')\nexcept SystemExit as exit:\n    if exit.code not in (None, 0):\n        raise");
  postMessage({done:true,status:'success',stdout,stderr});
 }catch(error){postMessage({done:true,status:'runtime_error',stdout,stderr:(stderr+'\n'+String(error.message||error)).slice(0,12000)});}
};