/* First-visit compiler orientation. Never edits SQL or executes database commands. */
(() => {
  'use strict';
  const toolbar = document.querySelector('[data-compiler-help-items]') || document.querySelector('.ide-header-controls, .topbar-actions');
  if (!toolbar || !document.querySelector('#sqlEditor, #editor')) return;
  const storageKey = `oracle-compiler-introduction:v1:${document.body.dataset.userId || 'browser'}`;
  const example = "SELECT 'Hello, Oracle!' AS message FROM dual;";
  const steps = [
    {title:'Welcome to Oracle SQL Compiler', text:'Your browser is your SQL workspace. Write queries, run them against an Oracle database, and see the results here. SQL lets you read and change data; PL/SQL lets you write blocks of database logic.', points:['A schema is your database workspace: it contains your tables and other objects.','Your portal sign-in and your Oracle database connection are separate.','This introduction explains the workspace. You can reopen it at any time.']},
    {title:'1. Connect to your Oracle schema', text:'Check the connection status at the top of the compiler. If you are disconnected, use the connection control and enter the schema username, database password, and connection string supplied by your teacher or database provider.', points:['Already connected? You can start writing SQL.','Need help finding connection details? Open Setup help when your teacher has enabled it.','A FreeSQL personal schema can also provide connection details for practice. Your portal account password is not your database password.'], link:true},
    {title:'2. Choose SQL WorkSheet or SQLCL', text:'SQL WorkSheet is the editor for writing and editing SQL or PL/SQL. SQLCL is the terminal-style view for entering commands and reading text output.', points:['Use SQL WorkSheet when you want to edit a query before running it.','Run statement executes the selected SQL or the current statement. Run script executes a sequence of statements.','In SQLCL, finish a SQL statement with a semicolon. For a PL/SQL block, put / on its own line after END;.']},
    {title:'3. Try your first query', text:'Copy this query, close the introduction, and paste it into SQL WorkSheet or SQLCL. Then run it after connecting. This example reads a greeting and does not change your tables.', points:['SELECT chooses what to display. AS message names the output column.','DUAL is Oracle’s one-row table, useful for trying expressions.','Expected result: one row with MESSAGE = Hello, Oracle!'], example:true},
    {title:'4. Read results and fix errors', text:'A SELECT query returns columns and rows in the results area. Other statements may show a success message or a number of affected rows. SQLCL also displays text output.', points:['An ORA- message identifies an Oracle error. Read the message and line information, correct the SQL, and try again.','ORA-00942 often means a table does not exist in your schema or you do not have access. ORA-00001 means a unique value is duplicated.','INSERT, UPDATE, and DELETE change data. With Auto commit off, COMMIT saves those changes and ROLLBACK undoes uncommitted changes. CREATE, ALTER, and DROP commit implicitly.']},
    {title:'5. Explore, practise, and keep your work', text:'Use the object navigator to inspect your tables and other database objects. History helps you find statements you have already run. The file and download controls let you keep a copy of your SQL.', points:['Start with SELECT, WHERE, ORDER BY, and JOIN before moving to PL/SQL.','Use the teacher’s table names and sample schema for class exercises; sample tables are not present in every schema.','Keep your SQL files. To repeat this introduction, choose Help → Compiler introduction in the top toolbar.']}
  ];
  const trigger = document.createElement('button');
  trigger.type = 'button'; trigger.className = 'compiler-intro-trigger'; trigger.textContent = 'Compiler introduction';
  trigger.setAttribute('aria-haspopup','dialog'); trigger.setAttribute('aria-controls','compilerIntroduction');
  const heading = toolbar.querySelector('.compiler-header-label');
  if (heading) heading.after(trigger); else toolbar.prepend(trigger);
  const dialog = document.createElement('dialog');
  dialog.id = 'compilerIntroduction'; dialog.className = 'compiler-intro';
  dialog.setAttribute('aria-labelledby','compilerIntroTitle'); dialog.setAttribute('aria-describedby','compilerIntroDescription');
  dialog.innerHTML = `<header><span class="compiler-intro-eyebrow">GET STARTED WITH ORACLE</span><button type="button" data-intro-close aria-label="Close compiler introduction">×</button></header><nav aria-label="Introduction steps"></nav><div class="compiler-intro-content"><p class="compiler-intro-progress" aria-live="polite"></p><h2 id="compilerIntroTitle" tabindex="-1"></h2><p id="compilerIntroDescription"></p><ul></ul><div class="compiler-intro-example" hidden><pre><code></code></pre><button type="button" data-intro-copy>Copy practice query</button></div><p class="compiler-intro-link" hidden><a href="https://freesql.com/" target="_blank" rel="noopener noreferrer">Explore Oracle FreeSQL ↗</a></p><p class="compiler-intro-feedback" role="status" aria-live="polite"></p></div><footer><button type="button" data-intro-close>Skip introduction</button><div><button type="button" data-intro-tour>Show me the buttons</button><button type="button" data-intro-back>Back</button><button type="button" data-intro-next>Next</button></div></footer>`;
  document.body.append(dialog);
  let index = 0, previousFocus, shown = false;
  const select = selector => dialog.querySelector(selector);
  const tabs = steps.map((step, i) => {
    const button = document.createElement('button'); button.type = 'button'; button.textContent = String(i + 1);
    button.setAttribute('aria-label',step.title); button.addEventListener('click',() => {index=i; render();});
    select('nav').append(button); return button;
  });
  function render() {
    const step = steps[index];
    select('h2').textContent = step.title; select('#compilerIntroDescription').textContent = step.text;
    select('ul').replaceChildren(...step.points.map(text => {const li=document.createElement('li');li.textContent=text;return li;}));
    select('.compiler-intro-progress').textContent = `Step ${index+1} of ${steps.length}`;
    select('.compiler-intro-example').hidden = !step.example; select('code').textContent = example;
    select('.compiler-intro-link').hidden = !step.link; select('.compiler-intro-feedback').textContent = '';
    select('[data-intro-back]').disabled = index===0;
    select('[data-intro-next]').textContent = index===steps.length-1 ? 'Start practising' : 'Next';
    tabs.forEach((button,i) => {if(i===index)button.setAttribute('aria-current','step');else button.removeAttribute('aria-current');});
    select('.compiler-intro-content').scrollTop=0;
    select('h2').focus({preventScroll:true});
  }
  function remember() {try {localStorage.setItem(storageKey,'seen');} catch {}}
  function open() {
    if (dialog.open) return;
    shown=true; index=0; previousFocus=document.activeElement;
    (document.fullscreenElement || document.body).append(dialog);
    dialog.showModal(); render();
  }
  function close() {remember(); dialog.close();}
  trigger.addEventListener('click',open);
  select('[data-intro-tour]').addEventListener('click',()=>{dialog.addEventListener('close',()=>document.dispatchEvent(new Event('compiler-feature-tour:start')),{once:true});close();});
  dialog.querySelectorAll('[data-intro-close]').forEach(button => button.addEventListener('click',close));
  dialog.addEventListener('cancel',remember);
  dialog.addEventListener('close',() => {if(previousFocus?.isConnected)(previousFocus.closest('details:not([open])')?.querySelector('summary') || previousFocus).focus({preventScroll:true});});
  select('[data-intro-back]').addEventListener('click',() => {if(index>0){index--;render();}});
  select('[data-intro-next]').addEventListener('click',() => {if(index<steps.length-1){index++;render();}else close();});
  select('[data-intro-copy]').addEventListener('click',async () => {
    try {await navigator.clipboard.writeText(example); select('.compiler-intro-feedback').textContent='Query copied. Paste it into your editor when you are ready.';}
    catch {select('.compiler-intro-feedback').textContent='Select the query above and copy it with your keyboard.';}
  });
  let seen=false; try {seen=localStorage.getItem(storageKey)==='seen';} catch {}
  if (!seen && document.body.dataset.student==='true' && !document.body.classList.contains('oracle-ide-page')) {
    let attempts=0;
    const offer=() => {
      if(shown || attempts++>=180) return;
      const busy=document.hidden || document.body.classList.contains('booting') || document.documentElement.classList.contains('workspace-restoring') || document.querySelector('dialog[open], .setup-guide-panel:not([hidden]), .compiler-tour-panel:not([hidden])') || document.activeElement?.matches('input,textarea,[contenteditable="true"]');
      if(busy){setTimeout(offer,1000);return;}
      open();
    };
    setTimeout(offer,1800);
  }
})();
