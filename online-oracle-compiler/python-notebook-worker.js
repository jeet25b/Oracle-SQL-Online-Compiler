/* Local notebook kernel. Each worker owns a persistent Python namespace. */
'use strict';
importScripts('/portal/vendor/pyodide/pyodide.js');
let runtime,namespace,initializing,activeId=null,execution=0,outputBytes=0,chain=Promise.resolve();
const send=(type,extra={})=>postMessage({type,id:activeId,...extra});
function emit(data){outputBytes+=JSON.stringify(data).length;if(outputBytes>2000000)throw Error('Cell output limit reached (2 MB).');send('display',{output:data});}
async function init(){if(initializing)return initializing;initializing=(async()=>{
 runtime=await loadPyodide({indexURL:'/portal/vendor/pyodide/'});
 runtime.registerJsModule('notebook_display',{emit:json=>emit(JSON.parse(String(json)))});
 runtime.runPython(`
import os as _nb_os
_nb_os.environ['MPLBACKEND'] = 'Agg'
import json as _nb_json, base64 as _nb_base64, io as _nb_io, sys as _nb_sys
from notebook_display import emit as _nb_emit

def _nb_display(value):
    if value is None:
        return
    if hasattr(value, '_repr_png_'):
        png = value._repr_png_()
        if png:
            _nb_emit(_nb_json.dumps({'mime':'image/png','data':_nb_base64.b64encode(png).decode()}))
            return
    if hasattr(value, '_repr_html_'):
        html = value._repr_html_()
        if html:
            _nb_emit(_nb_json.dumps({'mime':'text/html','data':html[:500000]}))
            return
    _nb_emit(_nb_json.dumps({'mime':'text/plain','data':repr(value)[:200000]}))

def _nb_figures():
    if 'matplotlib.pyplot' not in _nb_sys.modules:
        return
    plt = _nb_sys.modules['matplotlib.pyplot']
    for number in plt.get_fignums():
        fig = plt.figure(number)
        image = _nb_io.BytesIO()
        fig.savefig(image, format='png', bbox_inches='tight', dpi=100)
        _nb_emit(_nb_json.dumps({'mime':'image/png','data':_nb_base64.b64encode(image.getvalue()).decode()}))
    plt.close('all')

def _nb_variables(ns):
    rows = []
    for name, value in list(ns.items()):
        if name.startswith('_') or name == 'display':
            continue
        try:
            preview = repr(value)[:160]
        except Exception:
            preview = '<unavailable>'
        rows.append({'name':name,'type':type(value).__name__,'value':preview})
        if len(rows) >= 50:
            break
    return _nb_json.dumps(rows)
`);
 namespace=runtime.runPython("dict(__name__='__main__')");namespace.set('display',runtime.globals.get('_nb_display'));
 runtime.globals.set('_nb_namespace',namespace);
 return runtime;
})();return initializing;}
async function handle(data){activeId=data.id;outputBytes=0;
 try{
  await init();
  if(data.action==='init'){send('ready');return;}
  if(data.action==='upload'){
   if(!/^[A-Za-z0-9_][A-Za-z0-9_. -]{0,119}$/.test(data.name)||data.bytes.byteLength>10485760)throw Error('Use a simple filename, maximum 10 MB.');
   runtime.FS.writeFile('/home/pyodide/'+data.name,new Uint8Array(data.bytes));send('uploaded',{name:data.name});return;
  }
  if(data.action==='download'){
   if(!/^[A-Za-z0-9_][A-Za-z0-9_. -]{0,119}$/.test(data.name))throw Error('Choose a file in the runtime folder.');
   const bytes=runtime.FS.readFile('/home/pyodide/'+data.name);if(bytes.byteLength>10485760)throw Error('Maximum download size is 10 MB.');postMessage({type:'download',id:activeId,name:data.name,bytes:bytes.buffer},[bytes.buffer]);return;
  }
  if(data.action!=='run'||typeof data.code!=='string'||new TextEncoder().encode(data.code).length>65536)throw Error('Maximum cell source is 64 KB.');
  const control=new Int32Array(data.input,0,4),bytes=new Uint8Array(data.input,16);
  runtime.setStdin({stdin(){send('input');while(Atomics.load(control,0)===0)Atomics.wait(control,0,0,100);if(Atomics.load(control,0)===2)return null;const text=new TextDecoder().decode(bytes.slice(0,Atomics.load(control,1)));Atomics.store(control,0,0);return text;},isatty:true});
  const stdout=new TextDecoder(),stderr=new TextDecoder();
  runtime.setStdout({write(buffer){sendStream('stdout',stdout.decode(buffer,{stream:true}));return buffer.length;},isatty:true});
  runtime.setStderr({write(buffer){sendStream('stderr',stderr.decode(buffer,{stream:true}));return buffer.length;},isatty:true});
  send('status',{text:'Loading imports…'});
  await runtime.loadPackagesFromImports(data.code,{messageCallback:text=>send('status',{text}),errorCallback:text=>send('status',{text})});
  send('status',{text:'Running cell…'});execution++;
  const value=await runtime.runPythonAsync(data.code,{globals:namespace,filename:'<cell '+execution+'>'});
  if(value!==undefined&&value!==null){const display=runtime.globals.get('_nb_display');try{display(value);}finally{display.destroy();value?.destroy?.();}}
  runtime.runPython('_nb_figures()');
  const variables=JSON.parse(runtime.runPython('_nb_variables(_nb_namespace)'));
  send('done',{ok:true,execution,variables,files:runtime.FS.readdir('/home/pyodide').filter(name=>!name.startsWith('.')).filter(name=>runtime.FS.isFile(runtime.FS.stat('/home/pyodide/'+name).mode))});
 }catch(error){send('error',{text:String(error.message||error)});send('done',{ok:false,execution});}
}
function sendStream(name,text){outputBytes+=text.length;if(outputBytes>2000000)throw Error('Cell output limit reached (2 MB).');send('stream',{name,text});}
self.onmessage=({data})=>{chain=chain.then(()=>handle(data));};
