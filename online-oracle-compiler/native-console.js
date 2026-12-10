(()=>{
'use strict';const host=document.getElementById('nativePopupTerminal'),status=document.getElementById('nativePopupStatus');
if(!window.opener){status.textContent='Open the console from the C/C++ IDE.';return;}
// Construct xterm in this window, so input/render timers belong to the active popup.
const term=new Terminal({cols:100,rows:20,convertEol:true,fontSize:14,scrollback:2000,cursorBlink:true}),fit=new FitAddon.FitAddon();term.loadAddon(fit);term.open(host);fit.fit();window.nativeConsole=term;
term.onData(text=>window.opener?.postMessage({type:'native-console-input',text},location.origin));
const resize=()=>{try{fit.fit();}catch{}};window.addEventListener('resize',resize);const observer=new ResizeObserver(resize);observer.observe(host);
window.addEventListener('pagehide',()=>{observer.disconnect();term.dispose();window.opener?.postMessage({type:'native-console-closed'},location.origin);});
window.opener.postMessage({type:'native-console-ready'},location.origin);term.focus();
})();
