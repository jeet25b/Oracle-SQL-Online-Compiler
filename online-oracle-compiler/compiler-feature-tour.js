/* Guided control tour. Preparation switches views only; it never executes SQL. */
(() => {
  'use strict';
  const $=s=>document.querySelector(s), host=$('[data-compiler-help-items]');
  if(!host || !$('#sqlEditor'))return;
  const trigger=document.createElement('button');trigger.type='button';trigger.textContent='Guided feature tour';trigger.setAttribute('aria-haspopup','dialog');
  host.querySelector('.compiler-header-label').after(trigger);
  const definitions=[];
  const add=(topic,target,title,text,view,audience='all')=>definitions.push({topic,target,title,text,view,audience});
  add('Connection','.ide-connection','Your database connection','This area shows whether Oracle is connected. Connect opens your database login form; Disconnect ends the database session and stops pending SQLCL execution.');
  add('Navigator','.database-navigator','Database Navigator','Browse the objects in your Oracle schema. This tour points to the real controls so you can find them again.');
  add('Navigator','#navSchemaPicker, #navSchema','Schema','Choose the schema whose objects you want to browse. Your database permissions determine what you can see.');
  add('Navigator','#objectTypeFilterPicker, #objectTypeFilter','Object type','Filter the navigator to tables, views, or another supported database object type.');
  add('Navigator','#objectSearch','Search objects','Find an object by name without scrolling through the full list.');
  add('Navigator','#refreshObjects','Refresh objects','Reload the navigator after changing database objects. This refreshes the object list, not the whole page.');
  add('Navigator','#waitNavigatorRefresh','Wait for Navigator refresh','When enabled, SQL execution waits for the requested object-list refresh to finish.');
  add('Navigator','#databaseObjectTree','Browse object details','Expand an object to inspect its available details and actions. Objects appear after the database connection has loaded.');
  add('Navigator','#collapseNavigator','Collapse Navigator','Collapse the object browser to make more room for code, then expand it again when needed.');
  const sqlcl=(target,title,text)=>add('SQLCL',target,title,text,'sqlplus');
  sqlcl('.terminal-input-wrap','SQLCL command box','Enter SQL or SQLCL commands here. End SQL with a semicolon; finish a PL/SQL block with / on a separate line. Your current text is left untouched by this tour.');
  sqlcl('#terminalRun','Execute SQLCL commands','Execute runs the complete command or batch in the SQLCL box. While disconnected, one paste is kept as a draft and requires an explicit run after connecting.');
  sqlcl('#terminalOutput','SQLCL output','Read command output, query results, Oracle errors and execution times here. SELECT results with rows offer Export CSV beside the row count. Refresh preserves pending batches for the same login; disconnect and logout stop them.');
  sqlcl('#terminalFontDown','Decrease terminal font','Make SQLCL text smaller.');sqlcl('#terminalFontUp','Increase terminal font','Make SQLCL text larger.');
  sqlcl('#sqlplusCleanPaste','Clean pasted code','Normalize unusual or invisible whitespace when pasting into SQLCL.');
  sqlcl('#sqlplusAutoCommit','SQLCL Auto commit','Choose whether successful data changes are committed automatically. With this off, use COMMIT or ROLLBACK for pending data changes.');
  sqlcl('#sqlplusStarterPopupToggle','SQLCL Starter popup','Show or hide starter SQL suggestions when entering commands.');
  sqlcl('[data-terminal-action="copy"]','Copy terminal output','Copy the SQLCL transcript for reuse or review.');
  sqlcl('[data-terminal-action="download"]','Download SQLCL work','Export statements or output using the download choices.');
  sqlcl('[data-terminal-action="open"]','Import a SQL file','Load a .sql or text file into SQLCL. Review its contents before executing it.');
  sqlcl('[data-terminal-action="share"]','Share SQLCL work','Open the sharing options for your terminal work.');
  sqlcl('[data-terminal-action="shortcuts"]','SQLCL shortcuts','Open the keyboard reference for terminal operations.');
  sqlcl('[data-terminal-action="clear"]','Clear the terminal','Clear the displayed terminal output and input. Previously recorded command history remains available.');
  const sheet=(target,title,text)=>add('SQL WorkSheet',target,title,text,'compiler');
  sheet('.code-editor','SQL WorkSheet editor','Write and edit SQL or PL/SQL in this editor. Select text when you want to run only part of your work.');
  sheet('#runStatement','Run statement','Execute the selected SQL or the statement at the cursor. The keyboard shortcut is Ctrl+Enter.');
  sheet('#runScript','Run script','Execute the worksheet as a script containing multiple statements. Use Ctrl+Shift+Enter.');
  sheet('#explainPlan','Explain plan','Request the estimated Oracle execution plan and supported diagnostics for a query. This tour does not request a plan or run your SQL.');
  sheet('.result-tabs','Results, output and plan','Switch between query data, script output, explain plan and history. SELECT results can be exported to CSV when result data is available.');
  sheet('.result-card','Query results','Query rows and columns appear here after execution. Review Oracle errors and timing information in the relevant output area.');
  sheet('#editorResizer','Resize editor and results','Drag this divider, or use its keyboard controls when focused, to change how much room the editor and results receive.');
  sheet('#formatSql','Format SQL','Format your SQL for readability. Review the formatted code before running it.');
  sheet('#convertCaseToggle','Convert case','Choose a case-conversion option for your SQL text.');
  sheet('#editorFontDown','Decrease worksheet font','Make editor text smaller.');sheet('#editorFontUp','Increase worksheet font','Make editor text larger.');
  sheet('#plsqlCleanCode','Clean worksheet code','Normalize unusual or invisible whitespace when pasting code into the worksheet.');
  sheet('#plsqlAutoCommit','Worksheet Auto commit','Control automatic committing for worksheet execution. This setting is separate from SQLCL Auto commit.');
  sheet('#plsqlStarterPopupToggle','Worksheet Starter popup','Enable or disable SQL starter suggestions in the worksheet.');
  sheet('[data-plsql-action="copy"]','Copy worksheet SQL','Copy code from the worksheet.');
  sheet('[data-plsql-action="download"]','Download worksheet work','Choose how to export worksheet statements or results.');
  sheet('[data-plsql-action="open"]','Import worksheet SQL','Load a saved SQL or text file into the worksheet.');
  sheet('[data-plsql-action="share"]','Share worksheet work','Open the sharing options for worksheet code and output.');
  sheet('#saveSqlFile','Save SQL file','Download the current worksheet as a SQL file so you can keep a copy.');
  add('History','#historySearch','Search SQL History','Find previously recorded executions. Available records depend on your account and access.','history');
  add('History','#historySourceFilter','Filter history','Filter history by execution source. The nearby status and date filters narrow the results further.','history');
  add('History','#historyPrev, #historyNext','History pages','Move between pages of recorded executions.','history');
  add('History','#clearHistory','Clear history',document.body.dataset.teacher==='true'?'Open the history-clearing action for the student scope you are permitted to manage.':'Clear your own recorded SQL history using the available action.','history');
  add('Settings','#terminalBufferEntries','Terminal output buffer','Choose how many terminal output entries to retain. This controls output history, not a maximum number of statements per batch.','settings');
  add('Settings','#plsqlFontFamily','Worksheet font','Choose the worksheet font family.','settings');
  add('Settings','#sqlplusFontFamily','SQLCL font','Choose the terminal font family.','settings');
  add('Settings','#outputStyle','Result display style','Choose the available statement output format.','settings');
  add('Settings','#editorPanePercent','Editor and result proportions','Set the relative sizes of the worksheet editor and output panels.','settings');
  add('Settings','#iconNavigation','Navigation appearance','Choose the available compact icon navigation setting.','settings');
  add('Settings','#defaultFullscreen','Default full screen','Choose whether the workspace opens in its full-screen layout.','settings');
  add('Settings','select#teacherEditorAccess','Share your editor','Choose whether your teacher can access your editor using the available student sharing controls.','settings','student');
  add('Settings','#saveCompilerTabAppearance','Teacher: compiler tabs','Teachers can manage available compiler tab labels, order and visibility for their permitted student scope.','settings','manage');
  add('Settings','#independentCompilerSessions','Teacher: independent sessions','Manage the available independent compiler-session setting for students in your scope.','settings','manage');
  add('Shared code','#studentSharedCodeList','Code shared by teachers','Students can view code their teachers have shared with them. This step is included only when this view is available.','sharedCode','student');
  add('Portal','.ide-nav-item[href="/portal/daily-tasks/"]','Daily tasks','Open the portal’s daily practice tasks. The tour explains this link without navigating away.');
  add('Portal','.ide-nav-item[href="/portal/tests/"]','Tests','Open assigned tests from the portal. The tour does not start or submit a test.');
  add('Appearance','.compiler-appearance-menu > summary','Appearance menu','Choose your accent color, light or dark mode, and page brightness from this menu.');
  add('Workspace','#fullscreenBtn','Full screen','Toggle full screen for more workspace. The tour does not change your full-screen preference.');
  add('Workspace','.ide-back-link','Back to portal','Return to your portal dashboard.');
  add('Account','[data-global-profile-menu]','Your account','Open profile options, profile photo, password settings and Sign out. Signing out ends access to the compiler and stops pending batches.');
  add('Help','.compiler-help-menu > summary','Help whenever you need it','Reopen Guided feature tour, read Compiler introduction, use Setup help when enabled, or open Keyboard shortcuts from Help.');
  const panel=document.createElement('div');panel.className='compiler-tour-panel';panel.hidden=true;panel.tabIndex=-1;panel.setAttribute('role','dialog');panel.setAttribute('aria-labelledby','compilerTourTitle');panel.setAttribute('aria-describedby','compilerTourDescription');
  panel.innerHTML='<header><span class="compiler-tour-number" aria-hidden="true"></span><div><p class="compiler-tour-progress" aria-live="polite"></p><h2 id="compilerTourTitle"></h2></div><button type="button" data-tour-close aria-label="Close guided feature tour">×</button></header><div class="compiler-tour-body"><p id="compilerTourDescription"></p><label class="compiler-tour-jump">Jump to a feature<select data-native-select data-searchable="off" aria-label="Tour feature"></select></label></div><footer><button type="button" data-tour-back>Back</button><button type="button" data-tour-next>Next</button></footer>';
  const ring=document.createElement('div');ring.className='compiler-tour-highlight';ring.hidden=true;ring.setAttribute('aria-hidden','true');
  const popovers=typeof panel.showPopover==='function';if(popovers){panel.setAttribute('popover','manual');ring.setAttribute('popover','manual');}
  let steps=[],index=0,active=false,anchor,oldView,oldFocus,navigatorCollapsed=false,positionFrame;
  function findVisible(selector) {
    for (let node of document.querySelectorAll(selector)) {
      const wrapper=node.closest('.navigator-picker,.theme-select,.portal-searchable-select,.pro-editor-mounted');
      if(wrapper && node.matches('select,textarea,input'))node=wrapper.querySelector('.navigator-picker-trigger,.theme-select-trigger,.portal-searchable-select-trigger,.pro-monaco') || wrapper;
      const rect=node.getBoundingClientRect(),style=getComputedStyle(node);
      if(rect.width>3 && rect.height>3 && style.visibility!=='hidden' && style.display!=='none' && Number(style.opacity)!==0)return node;
    }
  }
  function display(element){(document.fullscreenElement || document.body).append(element);element.hidden=false;if(popovers&&!element.matches(':popover-open'))element.showPopover();}
  function hide(element){if(popovers&&element.matches(':popover-open'))element.hidePopover();element.hidden=true;}
  function position(){
    if(!active||!anchor?.isConnected)return;
    let a=anchor.getBoundingClientRect();const edge=10,gap=14;
    panel.style.width=`${Math.min(390,innerWidth-2*edge)}px`;
    panel.style.maxHeight=`${innerHeight-2*edge}px`;
    const clamp=(n,max)=>Math.max(edge,Math.min(n,max));let left,top,side;
    const right=innerWidth-edge-a.right-gap,leftRoom=a.left-gap-edge;
    const below=innerHeight-edge-a.bottom-gap,above=a.top-gap-edge;
    if(right>=280 || leftRoom>=280){
      side=right>=280?'right':'left';const room=side==='right'?right:leftRoom;
      panel.style.width=`${Math.min(390,room)}px`;
      left=side==='right'?a.right+gap:a.left-gap-panel.offsetWidth;
      top=clamp(a.top,innerHeight-panel.offsetHeight-edge);
    }else{
      // On small screens, use the space above or below the actual control.
      // A large region is represented by its heading rather than covered.
      if(Math.max(below,above)<150){
        const heading=anchor.querySelector('h1,h2,.navigator-heading,.terminal-titlebar,.panel-heading');
        if(heading?.getClientRects().length)a=heading.getBoundingClientRect();
        else a={left:Math.max(edge,a.left),right:Math.min(innerWidth-edge,a.right),top:Math.max(edge,a.top),bottom:Math.max(edge,a.top)+Math.min(44,a.height),width:Math.min(a.width,innerWidth-2*edge),height:Math.min(44,a.height)};
      }
      const bottomRoom=innerHeight-edge-a.bottom-gap,topRoom=a.top-gap-edge;
      side=bottomRoom>=topRoom?'bottom':'top';
      const room=Math.max(100,side==='bottom'?bottomRoom:topRoom);
      panel.style.maxHeight=`${Math.min(innerHeight-2*edge,room)}px`;
      left=clamp(a.left,innerWidth-panel.offsetWidth-edge);
      top=side==='bottom'?a.bottom+gap:a.top-gap-panel.offsetHeight;
    }
    const ringLeft=Math.max(2,a.left-4),ringTop=Math.max(2,a.top-4);
    ring.style.cssText=`left:${ringLeft}px;top:${ringTop}px;width:${Math.max(0,Math.min(a.right+4,innerWidth-2)-ringLeft)}px;height:${Math.max(0,Math.min(a.bottom+4,innerHeight-2)-ringTop)}px`;
    const w=panel.offsetWidth,h=panel.offsetHeight;
    panel.dataset.side=side;panel.style.left=`${left}px`;panel.style.top=`${top}px`;
    panel.style.setProperty('--tour-left',`${left}px`);panel.style.setProperty('--tour-top',`${top}px`);panel.style.setProperty('--tour-width',`${w}px`);panel.style.setProperty('--tour-height',`${h}px`);
    panel.style.setProperty('--tour-arrow-y',`${clamp(a.top+a.height/2-top,h-20)}px`);
    panel.style.setProperty('--tour-arrow-x',`${clamp(a.left+a.width/2-left,w-20)}px`);
  }
  function show(){
    const step=steps[index];
    if(step.view){const nav=document.querySelector(`.ide-nav-item[data-view="${step.view}"], .ide-tabs [data-view="${step.view}"]`);if(nav&&!nav.classList.contains('active'))nav.click();}
    // A collapsed navigator is expanded only for the tour and restored on close.
    $('#ideShell')?.classList.remove('navigator-collapsed');
    anchor=findVisible(step.target);
    if(!anchor && step.view)anchor=findVisible(`[data-panel="${step.view}"]`);
    if(!anchor)anchor=findVisible('.ide-header-controls') || trigger;
    anchor.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});
    panel.querySelector('h2').textContent=step.title;panel.querySelector('#compilerTourDescription').textContent=step.text;
    panel.querySelector('.compiler-tour-number').textContent=index+1;
    panel.querySelector('.compiler-tour-progress').textContent=`${step.topic} · ${index+1} of ${steps.length}`;
    panel.querySelector('.compiler-tour-body').scrollTop=0;
    panel.querySelector('select').value=String(index);panel.querySelector('[data-tour-back]').disabled=index===0;
    panel.querySelector('[data-tour-next]').textContent=index===steps.length-1?'Finish tour':'Next';
    display(ring);display(panel);position();panel.focus({preventScroll:true});
  }
  function close(){
    if(!active)return;active=false;hide(panel);hide(ring);
    if(oldView){const nav=document.querySelector(`.ide-nav-item[data-view="${oldView}"]`);if(nav&&!nav.classList.contains('active'))nav.click();}
    $('#ideShell')?.classList.toggle('navigator-collapsed',navigatorCollapsed);
    const focus=oldFocus?.closest('details:not([open])')?.querySelector('summary') || oldFocus;
    if(focus?.isConnected)focus.focus({preventScroll:true});
    document.dispatchEvent(new Event('compiler-feature-tour:closed'));
  }
  function start(){
    if(active)return;
    if(document.querySelector('dialog[open], .setup-guide-panel:not([hidden])'))return;
    const student=document.body.dataset.student==='true';
    const manager=!student && (document.body.dataset.teacher==='true' || document.body.dataset.canManageCompilerTabs==='true');
    steps=definitions.filter(step=>(step.audience==='all' || step.audience==='student' && student || step.audience==='manage' && manager)&&$(step.target)&&(!step.view||[...document.querySelectorAll(`.ide-nav-item[data-view="${step.view}"], .ide-tabs [data-view="${step.view}"]`)].some(nav=>!nav.hidden&&nav.style.display!=='none')));
    if(!steps.length)return;
    oldView=$('.ide-nav-item.active[data-view]')?.dataset.view;oldFocus=document.activeElement;navigatorCollapsed=$('#ideShell')?.classList.contains('navigator-collapsed');
    panel.querySelector('select').replaceChildren(...steps.map((step,i)=>{const option=document.createElement('option');option.value=i;option.textContent=`${i+1}. ${step.topic} — ${step.title}`;return option;}));
    document.querySelectorAll('.compiler-header-menu').forEach(menu=>menu.open=false);
    index=0;active=true;show();
  }
  trigger.addEventListener('click',start);document.addEventListener('compiler-feature-tour:start',start);
  panel.querySelector('[data-tour-close]').addEventListener('click',close);
  panel.querySelector('[data-tour-back]').addEventListener('click',()=>{if(index>0){index--;show();}});
  panel.querySelector('[data-tour-next]').addEventListener('click',()=>{if(index<steps.length-1){index++;show();}else close();});
  panel.querySelector('select').addEventListener('change',event=>{index=Number(event.target.value);show();});
  window.addEventListener('keydown',event=>{if(!active)return;if(event.key==='Escape'){event.preventDefault();event.stopPropagation();close();}else if(event.target===panel&&['ArrowRight','ArrowLeft'].includes(event.key)){event.preventDefault();const next=index+(event.key==='ArrowRight'?1:-1);if(next>=0&&next<steps.length){index=next;show();}}},true);
  const reposition=()=>{cancelAnimationFrame(positionFrame);positionFrame=requestAnimationFrame(position);};
  if(typeof ResizeObserver==='function')new ResizeObserver(reposition).observe(panel);
  window.addEventListener('resize',reposition);document.addEventListener('scroll',event=>{if(!panel.contains(event.target))reposition();},true);
  document.addEventListener('fullscreenchange',()=>{if(active){display(ring);display(panel);position();}});
})();
