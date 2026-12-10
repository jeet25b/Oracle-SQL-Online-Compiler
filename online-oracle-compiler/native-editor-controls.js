/* Shared editor and terminal commands for the C/C++ workspace. */
(()=>{
'use strict';const root=document.querySelector('.native-compiler');if(!root)return;
const source=document.getElementById('nativeSource'),terminalHost=document.getElementById('nativeLiveTerminal'),status=document.getElementById('nativeRunStatus');
const key=`native-appearance:${root.dataset.userId}:${root.dataset.language}`,defaults={editor:14,terminal:14};let sizes={...defaults},target='editor';
const clamp=value=>Math.max(10,Math.min(32,Number(value)||14));
try{const saved=JSON.parse(localStorage.getItem(key)||'null');if(saved)for(const area of ['editor','terminal'])sizes[area]=clamp(saved[area]);}catch{}
function applyFonts(){
 const editor=root.nativeCompiler?.editor;editor?.updateOptions({fontSize:sizes.editor,lineHeight:Math.round(sizes.editor*1.65)});
 source.style.fontSize=sizes.editor+'px';source.style.lineHeight='1.65';root.nativeTerminal?.setFontSize(sizes.terminal);
 for(const area of ['editor','terminal'])root.querySelectorAll(`[data-native-font-label="${area}"]`).forEach(el=>el.textContent=sizes[area]+' px');
 root.querySelectorAll('[data-native-font]').forEach(button=>{const [area,action]=button.dataset.nativeFont.split(':');button.disabled=action==='increase'?sizes[area]>=32:action==='decrease'?sizes[area]<=10:false;});
}
root.querySelectorAll('[data-native-font]').forEach(button=>button.addEventListener('click',()=>{const [area,action]=button.dataset.nativeFont.split(':');sizes[area]=action==='reset'?defaults[area]:clamp(sizes[area]+(action==='increase'?1:-1));try{localStorage.setItem(key,JSON.stringify(sizes));}catch{}applyFonts();status.textContent=(area==='editor'?'Editor':'Terminal')+' font: '+sizes[area]+' px';}));
root.addEventListener('native-editor-ready',applyFonts);applyFonts();
root.addEventListener('focusin',event=>{if(event.target.closest('#nativeEditor'))target='editor';else if(terminalHost.contains(event.target))target='terminal';});
function capture(){const editor=root.nativeCompiler?.editor;if(target==='terminal')return {area:'terminal',selected:root.nativeTerminal?.instance.getSelection()||''};if(editor){const selection=editor.getSelection();return {area:'editor',editor,selection,version:editor.getModel().getVersionId(),selected:editor.getModel().getValueInRange(selection),readOnly:editor.getOption(monaco.editor.EditorOption.readOnly)};}return {area:'source',start:source.selectionStart,end:source.selectionEnd,value:source.value,selected:source.value.slice(source.selectionStart,source.selectionEnd),readOnly:source.readOnly};}
function insert(snapshot,value){if((snapshot.editor&&snapshot.editor.getModel().getVersionId()!==snapshot.version)||(snapshot.area==='source'&&source.value!==snapshot.value))throw Error('Source changed. Select the text again before pasting or cutting.');if(snapshot.readOnly)throw Error('The editor is read-only during this session.');if(snapshot.area==='terminal'){root.nativeTerminal?.instance.paste(value);root.nativeTerminal?.focus();}else if(snapshot.editor){snapshot.editor.pushUndoStop();snapshot.editor.executeEdits('clipboard',[{range:snapshot.selection,text:value,forceMoveMarkers:true}]);snapshot.editor.pushUndoStop();snapshot.editor.focus();}else{source.focus();source.setRangeText(value,snapshot.start,snapshot.end,'end');source.dispatchEvent(new Event('input',{bubbles:true}));}}
const dialog=document.createElement('dialog');dialog.className='ide-command-dialog native-clipboard-dialog';dialog.setAttribute('aria-labelledby','nativeClipboardTitle');
dialog.innerHTML='<div class="ide-command-heading"><h2 id="nativeClipboardTitle">Clipboard</h2><button type="button" class="ide-icon-button" data-clipboard-close aria-label="Close clipboard help" data-theme-tooltip="Close clipboard help">×</button></div><p data-clipboard-help></p><textarea class="native-clipboard-text" aria-label="Clipboard text" spellcheck="false"></textarea><div class="ide-build-actions"><button type="button" class="ide-button" data-clipboard-close>Cancel</button><button type="button" class="ide-button" data-clipboard-insert>Insert</button></div>';
root.append(dialog);let pending=null;
dialog.querySelectorAll('[data-clipboard-close]').forEach(button=>button.addEventListener('click',()=>dialog.close()));
dialog.querySelector('[data-clipboard-insert]').addEventListener('click',()=>{try{insert(pending,dialog.querySelector('textarea').value);dialog.close();status.textContent='Text pasted.';}catch(error){status.textContent=error.message;}});
function fallback(action,snapshot){pending=snapshot;const paste=action==='paste',text=dialog.querySelector('textarea');dialog.querySelector('h2').textContent=paste?'Paste text':'Copy selected text';dialog.querySelector('[data-clipboard-help]').textContent=paste?'Clipboard access is blocked. Paste here with Ctrl+V (Command+V on Mac), then choose Insert.':'Clipboard access is blocked. Press Ctrl+C (Command+C on Mac) to copy the selected text.'+(action==='cut'?' Your source has been left unchanged.':'');text.readOnly=!paste;text.value=paste?'':snapshot.selected;dialog.querySelector('[data-clipboard-insert]').hidden=!paste;dialog.showModal();text.focus();if(!paste)text.select();}
root.querySelectorAll('[data-native-edit]').forEach(button=>button.addEventListener('click',async()=>{
 const action=button.dataset.nativeEdit,snapshot=capture();
 try{
  if(action==='cut'&&snapshot.area==='terminal'){status.textContent='Terminal output is read-only. Use Copy or Paste.';return;}
  if(action!=='copy'&&snapshot.readOnly){status.textContent='The editor is read-only during this session.';return;}
  if(action==='copy'||action==='cut'){
   if(!snapshot.selected){status.textContent='Select text to '+action+'.';return;}
   try{await navigator.clipboard.writeText(snapshot.selected);}catch{fallback(action,snapshot);return;}
   if(action==='cut')insert(snapshot,'');status.textContent=action==='cut'?'Selected text cut.':'Selected text copied.';
  }else{
   let value;try{value=await navigator.clipboard.readText();}catch{fallback(action,snapshot);return;}
   insert(snapshot,value);status.textContent='Text pasted.';
  }
 }catch(error){status.textContent=error.message||'Clipboard action failed.';}
}));
})();
