/* Embedded program terminal: shared palette, local assets, no host shell. */
(()=>{
'use strict';
const root=document.querySelector('.native-compiler'),host=document.getElementById('nativeLiveTerminal');
if(!root||!host||!window.Terminal||!window.FitAddon)return;
const term=new Terminal({fontFamily:'Hack, Consolas, monospace',fontSize:14,lineHeight:1.35,convertEol:true,scrollback:2000,cursorBlink:false,disableStdin:true,minimumContrastRatio:4.5});
const fit=new FitAddon.FitAddon();term.loadAddon(fit);host.hidden=false;term.open(host);
document.getElementById('nativeOutputPanel').hidden=true;
let handler=()=>{},frame=0,active=false,waiting=false;
function cursor(show){term.options.cursorBlink=show;term.write(show?'\x1b[?25h':'\x1b[?25l');}
function resize(){if(frame)return;frame=requestAnimationFrame(()=>{frame=0;if(!host.getClientRects().length)return;const size=fit.proposeDimensions();if(size&&size.cols>0&&size.rows>0&&(size.cols!==term.cols||size.rows!==term.rows))term.resize(size.cols,size.rows);});}
function theme(){const style=getComputedStyle(root),get=name=>style.getPropertyValue(name).trim()||style.color,background=style.backgroundColor,foreground=style.color;term.options.theme={background,foreground,cursor:foreground,cursorAccent:background,selectionBackground:get('--accent-soft'),selectionForeground:foreground,scrollbarSliderBackground:get('--muted'),scrollbarSliderHoverBackground:get('--accent-strong'),scrollbarSliderActiveBackground:get('--accent-strong'),black:background,brightBlack:get('--muted'),red:get('--status-error'),brightRed:get('--status-error'),green:get('--status-success'),brightGreen:get('--status-success'),yellow:get('--status-warning'),brightYellow:get('--status-warning'),blue:get('--accent-strong'),brightBlue:get('--accent-strong'),magenta:get('--accent'),brightMagenta:get('--accent'),cyan:get('--accent'),brightCyan:get('--accent'),white:foreground,brightWhite:foreground};}
term.onData(data=>handler(data));
term.attachCustomKeyEventHandler(event=>!(event.type==='keydown'&&(event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='c'&&term.hasSelection()));
const observer=new ResizeObserver(resize);observer.observe(host);
const palette=new MutationObserver(theme);palette.observe(document.documentElement,{attributes:true,attributeFilter:['data-theme','data-palette','style','class']});
document.addEventListener('ooc-theme-change',theme);window.addEventListener('resize',resize);
root.nativeTerminal={
 onInput(fn){handler=fn;},
 start(){active=true;waiting=false;term.reset();term.options.disableStdin=false;cursor(false);resize();term.focus();},
 waiting(value=true){waiting=active&&value;cursor(waiting);if(waiting){resize();term.focus();}},
 finish(){active=false;waiting=false;term.options.disableStdin=true;cursor(false);},
 write(value){if(value)term.write(String(value));},
 focus(){resize();term.focus();},
 clear(){term.reset();cursor(active&&waiting);},
 setFontSize(value){term.options.fontSize=value;resize();},
 text(){const buffer=term.buffer.active,lines=[];for(let i=0;i<buffer.length;i++)lines.push(buffer.getLine(i)?.translateToString(true)||'');return lines.join('\n').trimEnd();},
 get instance(){return term;}
};
theme();resize();term.writeln('Run a program, then type here when it asks for input.');cursor(false);
window.addEventListener('pagehide',event=>{if(event.persisted)return;observer.disconnect();palette.disconnect();term.dispose();});
})();
