(() => {
  const readJsonResponse = async response => {
    const body = await response.text();
    try { return body ? JSON.parse(body) : {}; }
    catch { throw new Error(`The server returned an unexpected response (${response.status}). Refresh the page and try again.`); }
  };

  document.querySelectorAll('[data-select-all-classes], [data-clear-classes]').forEach(button => {
    button.addEventListener('click', () => {
      const scope = button.dataset.selectAllClasses || button.dataset.clearClasses;
      const selector = scope === 'test' ? '[data-test-class]' : '[data-daily-class-select]';
      const select = document.querySelector(selector);
      if (!select) return;
      const shouldSelect = Boolean(button.dataset.selectAllClasses);
      [...select.options].forEach(option => { option.selected = shouldSelect; });
      select.dispatchEvent(new Event('change', { bubbles: true }));
    });
  });

  const taskViews = document.querySelector('[data-daily-task-views]');
  if (taskViews) {
    const cards = [...document.querySelectorAll('[data-daily-task-card]')];
    const buttons = [...taskViews.querySelectorAll('[data-task-view]')];
    const emptyMessage = document.createElement('p');
    emptyMessage.className = 'daily-muted';
    emptyMessage.dataset.taskViewEmpty = '';
    emptyMessage.hidden = true;
    emptyMessage.setAttribute('role', 'status');
    taskViews.after(emptyMessage);
    const storageKey = `portal-daily-task-view:${taskViews.dataset.userId || 'student'}`;
    let activeView = 'total';
    try {
      const savedView = localStorage.getItem(storageKey);
      if (['total', 'pending', 'submitted', 'revision', 'completed'].includes(savedView)) activeView = savedView;
    } catch {}
    const renderView = () => {
      let visibleCount = 0;
      const counts = { total: cards.length, pending: 0, submitted: 0, revision: 0, completed: 0, savedDrafts: 0 };
      cards.forEach(card => { counts[card.dataset.taskState || 'pending'] += 1; });
      counts.savedDrafts = cards.filter(card => card.dataset.taskSaved === 'true').length;
      cards.forEach(card => {
        const visible = activeView === 'total' || (card.dataset.taskState || 'pending') === activeView;
        card.hidden = !visible;
        if (visible) visibleCount += 1;
      });
      document.querySelectorAll('[data-task-group-footer]').forEach(footer => {
        const groupCards = footer.dataset.taskIds.split(',').map(id => cards.find(card => card.dataset.taskId === id)).filter(Boolean);
        footer.hidden = !groupCards.some(card => !card.hidden) || groupCards.every(card => card.dataset.taskState === 'completed');
      });
      buttons.forEach(button => {
        const selected = button.dataset.taskView === activeView;
        button.setAttribute('aria-pressed', String(selected));
        const count = taskViews.querySelector(`[data-view-count="${button.dataset.taskView}"]`);
        if (count) count.textContent = String(counts[button.dataset.taskView]);
      });
      const draftCount = taskViews.querySelector('[data-view-draft-count]');
      if (draftCount) {
        draftCount.textContent = counts.savedDrafts ? `· ${counts.savedDrafts} saved` : '';
        draftCount.hidden = counts.savedDrafts === 0;
      }
      emptyMessage.hidden = visibleCount !== 0;
      emptyMessage.textContent = ({total:'No daily tasks are currently assigned.',pending:'No new tasks are waiting. Choose another view to see your submitted work.',submitted:'No answers are awaiting review.',revision:'No tasks need revision.',completed:'Correct answers will appear here after evaluation.'})[activeView];
    };
    buttons.forEach(button => button.addEventListener('click', () => {
      activeView = button.dataset.taskView;
      try { localStorage.setItem(storageKey, activeView); } catch {}
      renderView();
    }));
    const refreshTaskState = (taskId, state, saved) => {
      const card = cards.find(item => item.dataset.taskId === String(taskId));
      if (!card) return;
      if (state) card.dataset.taskState = state;
      if (saved !== undefined) card.dataset.taskSaved = String(saved);
      const label = card.querySelector('[data-task-status-label]');
      if (label) label.textContent = state === 'completed' ? 'Completed' : state === 'revision' ? 'Needs revision' : state === 'submitted' ? 'Submitted' : card.dataset.taskSaved === 'true' ? 'Answer saved' : 'Pending';
      renderView();
    };
    document.addEventListener('portal:daily-task-answer-saved', event => refreshTaskState(event.detail?.taskId, null, event.detail?.saved ?? true));
    document.addEventListener('portal:daily-task-submitted', event => refreshTaskState(event.detail?.taskId, event.detail?.state || 'submitted', false));
    const focusedCard = cards.find(card => card.id === `daily-task-${taskViews.dataset.focusTask}`);
    if (focusedCard) activeView = focusedCard.dataset.taskState || 'pending';
    renderView();
  }

  const bulkForm = document.querySelector('#dailyTaskBulkActionForm');
  if (bulkForm) {
    const selections = [...document.querySelectorAll('[data-daily-task-select]')];
    const selectAll = bulkForm.querySelector('[data-daily-select-all]');
    const selectedCount = bulkForm.querySelector('[data-daily-selection-count]');
    const confirmSelected = [...bulkForm.querySelectorAll('[data-daily-confirm-selected]')];
    const syncSelection = () => {
      const count = selections.filter(input => input.checked).length;
      selectedCount.textContent = `${count} selected`;
      confirmSelected.forEach(button => { button.disabled = count === 0; });
      selectAll.checked = selections.length > 0 && count === selections.length;
      selectAll.indeterminate = count > 0 && count < selections.length;
    };
    selectAll.addEventListener('change', () => {
      selections.forEach(input => { input.checked = selectAll.checked; });
      syncSelection();
    });
    selections.forEach(input => input.addEventListener('change', syncSelection));
    syncSelection();
  }

  document.querySelectorAll('[data-daily-history]').forEach(root => {
    const form = root.closest('form');
    const answer = form.querySelector('textarea[name="answer"]');
    const historyId = form.querySelector('[name="history_id"]');
    const picker = root.querySelector('[data-history-picker]');
    const search = root.querySelector('[data-history-search]');
    const list = root.querySelector('[data-history-list]');
    const status = root.querySelector('[data-history-status]');
    const latest = root.querySelector('[data-use-latest]');
    const more = root.querySelector('[data-history-more]');
    let controller, timer, lastId;
    const select = record => {
      answer.value = record.sql;
      historyId.value = record.id;
      picker.open = false;
      status.textContent = 'Successful SQL added. Review it, then submit your answer.';
      answer.focus();
    };
    const explainPasteRule = event => {
      if(root.dataset.restrictPaste==='false')return;
      event.preventDefault();
      status.textContent = 'Pasting is limited to successfully executed SQL. Use the successful SQL history picker to add a statement.';
    };
    answer.addEventListener('paste', explainPasteRule);
    answer.addEventListener('drop', explainPasteRule);
    answer.addEventListener('input', () => {
      historyId.value = '';
      status.textContent = 'Answer edited. Your edited text will be submitted.';
    });
    async function load({ append = false, useLatest = false } = {}) {
      clearTimeout(timer);
      controller?.abort();
      const active = new AbortController();
      controller = active;
      latest.disabled = more.disabled = true;
      more.hidden = true;
      status.textContent = 'Loading successful SQL…';
      if (!append && !useLatest) list.replaceChildren();
      const query = new URLSearchParams({ task_id: root.dataset.taskId });
      if (!useLatest && search.value.trim()) query.set('q', search.value.trim());
      if (append && lastId) query.set('before', lastId);
      try {
        const response = await fetch(`/api/portal/daily-tasks/history?${query}`, {
          signal: active.signal, headers: { Accept: 'application/json' }, cache: 'no-store',
        });
        if (response.redirected) throw new Error('Please sign in again to load your history.');
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || 'Could not load SQL history.');
        if (active.signal.aborted) return;
        if (useLatest) {
          if (data.statements.length) select(data.statements[0]);
          else status.textContent = 'No successful SQL yet. Run your answer in the compiler first, or type it below.';
          return;
        }
        data.statements.forEach(record => {
          const button = document.createElement('button');
          button.type = 'button';
          button.className = 'daily-history-option';
          const label = document.createElement('small');
          label.textContent = `${record.source === 'SQL*Plus' ? 'SQLCL' : 'SQL WorkSheet'} · ${new Date(record.executed_at).toLocaleString()} · Use this statement`;
          const preview = document.createElement('pre');
          preview.textContent = record.sql.length > 400 ? `${record.sql.slice(0, 400)}…` : record.sql;
          button.append(label, preview);
          button.addEventListener('click', () => select(record));
          list.append(button);
        });
        lastId = data.statements.at(-1)?.id;
        more.hidden = !data.hasMore;
        status.textContent = list.childElementCount ? 'Choose a statement to fill your answer.' : 'No matching successful statements. Try another search or type your answer below.';
      } catch (error) {
        // Browsers and fetch polyfills do not all report an aborted signal as
        // an AbortError. A superseded search is expected; only show real errors.
        if (!active.signal.aborted && error.name !== 'AbortError') status.textContent = error.message || 'Could not load history. Try again.';
      } finally {
        if (controller === active) latest.disabled = more.disabled = false;
      }
    }
    latest.addEventListener('click', () => load({ useLatest: true }));
    picker.addEventListener('toggle', () => { if (picker.open) load(); });
    search.addEventListener('input', () => {
      controller?.abort();
      clearTimeout(timer);
      timer = setTimeout(() => load(), 250);
    });
    search.addEventListener('keydown', event => {
      if (event.key === 'Enter') { event.preventDefault(); load(); }
    });
    more.addEventListener('click', () => load({ append: true }));
  });
})();

// Keep daily-task answering on the assigned-tasks page instead of navigating away.
document.querySelectorAll('a[href^="/portal/sandbox/daily_task/"]').forEach(link => {
  const match = link.getAttribute('href').match(/daily_task\/(\d+)/); if (!match) return;
  const taskId = match[1], note = link.nextElementSibling, allowUnexecuted = link.dataset.allowUnexecuted === 'true';
  const panel = document.createElement('div'); panel.className = 'daily-inline-sandbox'; panel.dataset.taskId = taskId;
  const durationMinutes = Number(link.dataset.durationMinutes) || 0;
  panel.innerHTML = `<label>SQL answer<textarea rows="7" spellcheck="false" data-inline-answer></textarea></label>${durationMinutes ? '<p class="daily-muted" data-inline-timer role="timer" aria-live="off">Time remaining: --:--</p>' : ''}<div class="daily-inline-actions"><button type="button" class="daily-button" data-inline-run>Run SQL</button><button type="button" class="daily-button" data-inline-save ${allowUnexecuted?'':'disabled'}>Save answer</button><span class="daily-muted" data-inline-status role="status" aria-live="polite"></span></div><div class="daily-inline-output" data-inline-output hidden></div>`;
  link.after(panel); panel.hidden = true; panel.style.display = 'none'; note?.remove();
  let run = null; const answer = panel.querySelector('[data-inline-answer]'); const status = panel.querySelector('[data-inline-status]'); const output = panel.querySelector('[data-inline-output]');
  answer.value = link.dataset.savedAnswer || '';
  if (answer.value.trim()) { link.hidden = true; panel.hidden = false; panel.style.display = ''; }
  const buttons = {run:panel.querySelector('[data-inline-run]'),save:panel.querySelector('[data-inline-save]')};
  let executedAnswer = link.dataset.savedExecuted === 'true' ? answer.value : '';
  const updateSaveState = () => {
    const expired = timer?.dataset.expired === 'true';
    const currentWasExecuted = !!executedAnswer && answer.value.trim() === executedAnswer.trim();
    buttons.save.disabled = expired || (!allowUnexecuted && !currentWasExecuted);
  };
  const timer = panel.querySelector('[data-inline-timer]');
  updateSaveState();
  let startedAt = link.dataset.startedAt ? Date.parse(link.dataset.startedAt) : 0;
  let timerInterval;
  const updateTimer = () => {
    if (!timer || !startedAt) return;
    const remaining = Math.max(0, durationMinutes * 60 - Math.floor((Date.now() - startedAt) / 1000));
    const minutes = Math.floor(remaining / 60), seconds = remaining % 60;
    timer.textContent = remaining ? `Time remaining: ${String(minutes).padStart(2,'0')}:${String(seconds).padStart(2,'0')}` : 'Time limit reached.';
    timer.dataset.expired = String(remaining <= 0);
    if (remaining <= 0) {
      answer.readOnly = true;
      buttons.run.disabled = true;
      buttons.save.disabled = true;
      document.querySelectorAll('[data-daily-submit-group], [data-daily-run-group], [data-daily-save-group]').forEach(button => {
        if (!button.dataset.taskIds.split(',').includes(taskId)) return;
        button.dataset.timeExpired = 'true';
        button.disabled = !button.matches('[data-daily-submit-group]');
      });
      document.querySelectorAll('[data-task-group-footer]').forEach(footer => {
        if (!footer.dataset.taskIds.split(',').includes(taskId)) return;
        const groupStatus = footer.querySelector('[data-group-submit-status]');
        if (groupStatus) groupStatus.textContent = 'Time limit reached. Editing and saving are locked; you can submit your saved answers.';
      });
      status.textContent = 'Time limit reached. Editing and saving are locked; submit your saved task answers below.';
      clearInterval(timerInterval);
    }
  };
  if (timer && startedAt) { updateTimer(); timerInterval = setInterval(updateTimer, 1000); }
  const csrf = () => document.cookie.split('; ').find(item => item.startsWith('ora_csrf='))?.split('=')[1] || '';
  const call = async (action, extra={}) => { const response = await fetch(`/api/portal/sandbox/daily_task/${taskId}`, {method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-CSRFToken':decodeURIComponent(csrf())},body:JSON.stringify({action,runId:run?.id,inputMethod:'typed',...extra})}); const data=await response.json(); if(!response.ok) throw Error(data.error||'Sandbox request failed.'); return data; };
  const refreshRun = async () => { const response=await fetch(`/api/teacher/project-runs/${run.id}`,{credentials:'same-origin',cache:'no-store'}); run=await response.json(); return run; };
  const waitUntilReady = async () => { run=await call('start'); if (run.assessmentStartedAt) { startedAt=Date.parse(run.assessmentStartedAt); if(timer){ updateTimer(); clearInterval(timerInterval); timerInterval=setInterval(updateTimer,1000); } } if (run.durationMinutes) { const remaining=run.durationMinutes*60-Math.floor((Date.now()-startedAt)/1000); if(remaining<=0) updateTimer(); } for(let attempt=0; attempt<60 && run.status!=='ready'; attempt++){ if(['paused','cancelled','completed'].includes(run.status)) break; await new Promise(resolve=>setTimeout(resolve,250)); await refreshRun(); } if(run.status!=='ready') throw Error('Sandbox is not ready yet. Try Run SQL again.'); };
  link.addEventListener('click', async event => { event.preventDefault(); link.hidden=true; panel.hidden=false; panel.style.display=''; if(run) return; status.textContent='Opening task and starting its timer…'; try { await waitUntilReady(); status.textContent='Task opened. Your time limit is running.'; } catch(error) { status.textContent=error.message; } });
  document.addEventListener('portal:daily-task-answer-saved', event => {
    if (String(event.detail?.taskId) !== taskId || event.detail?.saved === false || !answer.value.trim()) return;
    link.hidden = true; panel.hidden = false; panel.style.display = '';
  });
  const ensureReady = async () => { if(!run || ['cancelled','completed','paused'].includes(run.status)) await waitUntilReady(); if(run.status!=='ready') throw Error('Wait for the sandbox setup to finish first.'); };
  const renderResult = (result, target=output) => {
    target.replaceChildren(); target.hidden=!result || (!result.output && !result.error && !result.table);
    if (!result) return;
    if (result.error) { const pre=document.createElement('pre'); pre.className='daily-inline-result-text'; pre.textContent=result.error; target.append(pre); return; }
    const table=result.table;
    if (table && Array.isArray(table.columns) && Array.isArray(table.rows)) {
      const wrap=document.createElement('div'); wrap.className='daily-inline-result-scroll';
      const grid=document.createElement('table'); grid.className='daily-inline-result-table';
      const head=document.createElement('thead'); const headerRow=document.createElement('tr');
      table.columns.forEach(column=>{const th=document.createElement('th');th.textContent=String(column);headerRow.append(th);});head.append(headerRow);grid.append(head);
      const body=document.createElement('tbody'); table.rows.forEach(row=>{const tr=document.createElement('tr');(Array.isArray(row)?row:Object.values(row||{})).forEach(value=>{const td=document.createElement('td');td.textContent=value==null?'NULL':String(value);tr.append(td);});body.append(tr);});grid.append(body);wrap.append(grid);target.append(wrap);
      return;
    }
    const pre=document.createElement('pre'); pre.className='daily-inline-result-text'; pre.textContent=result.output||''; target.append(pre);
  };
  const waitForExecution = async () => { for(let attempt=0; attempt<80 && ['queued','running','pending'].includes(run.status); attempt++){ await new Promise(resolve=>setTimeout(resolve,250)); await refreshRun(); } const result=(run.results||[]).at(-1); renderResult(result); return result; };
  panel.runQuestionBatch = async questionAnswers => {
    await ensureReady();
    const firstIndex = run.nextIndex;
    run = await call('run', {questionAnswers, questionId:Number(taskId)});
    for(let attempt=0;attempt<80&&['queued','running','pending'].includes(run.status);attempt++){await new Promise(resolve=>setTimeout(resolve,250));await refreshRun();}
    const results=(run.results||[]).filter(result=>result.index>=firstIndex&&result.inputMethod==='typed');
    output.replaceChildren(); output.hidden=!results.length;
    results.forEach(result=>{const block=document.createElement('section');block.className='daily-inline-batch-result';const heading=document.createElement('strong');heading.textContent=`Question ${result.questionPosition||''} · ${result.status==='success'?'Executed':'Stopped'}`;const body=document.createElement('div');body.className='daily-inline-output';block.append(heading,body);output.append(block);renderResult(result,body);});
    const succeeded=results.filter(result=>result.status==='success').length;
    status.textContent=run.status==='paused'?`Execution stopped after ${succeeded} successful statement(s). Fix the failing question and run the batch again.`:`Executed ${succeeded} statement(s) in question order.`;
    return results;
  };
  answer.addEventListener('input', () => {
    updateSaveState();
    if (executedAnswer && answer.value.trim() !== executedAnswer.trim()) status.textContent = allowUnexecuted
      ? 'Statement changed. Run SQL again to refresh its execution result.'
      : 'Statement changed. Run SQL again before saving this answer.';
  });
  buttons.run.onclick = async () => { buttons.run.disabled=true; output.hidden=true; try { if(!run || ['cancelled','completed'].includes(run.status)) await waitUntilReady(); run=await call('run',{sql:answer.value,questionId:Number(taskId)}); const result=await waitForExecution(); const failed=run.status==='paused'||result?.status==='error'; const expired=timer?.dataset.expired==='true'; if (!failed && result?.status==='success') executedAnswer=answer.value; updateSaveState(); status.textContent=expired?'Time limit reached. Saving is locked.':failed?'Statement failed. Edit the statement and run SQL again.':result?.status==='success'?'Statement executed successfully.':'Execution did not complete.'; } catch(error){status.textContent=error.message;} finally {buttons.run.disabled=timer?.dataset.expired==='true';} };
  buttons.save.onclick = async () => { try { await ensureReady(); const typed=(run.results||[]).filter(item=>item.status==='success'&&item.inputMethod==='typed');const mapped=typed.filter(item=>String(item.questionId||'')===taskId);const unmapped=typed.filter(item=>!item.questionId);const lastMappedIndex=Math.max(-1,...typed.filter(item=>item.questionId).map(item=>item.index));const result=mapped.at(-1)||unmapped.filter(item=>item.index>lastMappedIndex).at(-1); await call('save_answer',{index:result?.index,questionId:Number(taskId),sql:answer.value}); link.dataset.savedAnswer=answer.value; link.hidden=true; status.textContent='Answer saved.'; document.dispatchEvent(new CustomEvent('portal:daily-task-answer-saved',{detail:{taskId}})); const group=[...document.querySelectorAll('[data-task-group-footer]')].find(footer=>footer.dataset.taskIds.split(',').includes(taskId)); const taskIds=group?.dataset.taskIds.split(',')||[]; const nextId=taskIds[taskIds.indexOf(taskId)+1]; if(nextId) setTimeout(()=>{const nextLink=document.querySelector(`a[href="/portal/sandbox/daily_task/${nextId}/"]`);const nextPanel=document.querySelector(`.daily-inline-sandbox[data-task-id="${nextId}"]`);if(nextLink&&(!nextPanel||nextPanel.hidden))nextLink.click();nextPanel?.querySelector('[data-inline-answer]')?.focus();},500); } catch(error){status.textContent=error.message;} };
});

document.querySelectorAll('[data-daily-run-group]').forEach(button => {
  button.addEventListener('click', async () => {
    const taskIds=button.dataset.taskIds.split(',').filter(Boolean), questionAnswers={};
    taskIds.forEach(taskId=>{const link=document.querySelector(`a[href="/portal/sandbox/daily_task/${taskId}/"]`);const editor=document.querySelector(`.daily-inline-sandbox[data-task-id="${taskId}"] [data-inline-answer]`);const sql=editor?editor.value:(link?.dataset.savedAnswer||'');if(sql.trim())questionAnswers[taskId]=sql;});
    const status=button.parentElement.querySelector('[data-group-submit-status]');
    const runnerId=[...taskIds].reverse().find(taskId=>document.querySelector(`.daily-inline-sandbox[data-task-id="${taskId}"]`));
    const runnerPanel=runnerId?document.querySelector(`.daily-inline-sandbox[data-task-id="${runnerId}"]`):null;
    button.disabled=true;status.textContent='Running all entered question statements in order…';
    try{if(!Object.keys(questionAnswers).length)throw Error('Enter at least one question statement before running the task.');if(!runnerPanel?.runQuestionBatch)throw Error('Could not open the task SQL runner.');const runnerLink=document.querySelector(`a[href="/portal/sandbox/daily_task/${runnerId}/"]`);if(runnerLink)runnerLink.hidden=true;runnerPanel.hidden=false;runnerPanel.style.display='';await runnerPanel.runQuestionBatch(questionAnswers);}catch(error){status.textContent=error.message;}finally{button.disabled=button.dataset.timeExpired==='true';}
  });
});

document.querySelectorAll('[data-daily-save-group]').forEach(button => {
  button.addEventListener('click', async () => {
    const taskIds = button.dataset.taskIds.split(',').filter(Boolean);
    const answers = {};
    taskIds.forEach(taskId => {
      const link = document.querySelector(`a[href="/portal/sandbox/daily_task/${taskId}/"]`);
      const editor = document.querySelector(`.daily-inline-sandbox[data-task-id="${taskId}"] [data-inline-answer]`);
      answers[taskId] = editor ? editor.value : (link?.dataset.savedAnswer || '');
    });
    const status = button.parentElement.querySelector('[data-group-submit-status]');
    button.disabled = true;
    status.textContent = 'Saving task progress…';
    const csrf = document.cookie.split('; ').find(item => item.startsWith('ora_csrf='))?.split('=')[1] || '';
    try {
      const response = await fetch(`/api/portal/daily-tasks/save-group/${button.dataset.taskId}`, {
        method: 'POST', credentials: 'same-origin',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': decodeURIComponent(csrf)},
        body: JSON.stringify({taskIds, answers}),
      });
      const data = await readJsonResponse(response);
      if (!response.ok) throw new Error(data.error || 'Could not save task progress.');
      status.textContent = data.message || 'Task progress saved. It has not been submitted.';
      (data.savedTaskIds || taskIds).forEach(taskId => {
        const link = document.querySelector(`a[href="/portal/sandbox/daily_task/${taskId}/"]`);
        if (link) link.dataset.savedAnswer = answers[taskId];
        document.dispatchEvent(new CustomEvent('portal:daily-task-answer-saved', {detail: {taskId, saved: Boolean(answers[taskId])}}));
      });
    } catch (error) {
      status.textContent = error.message;
    } finally {
      button.disabled = button.dataset.timeExpired === 'true';
    }
  });
});

document.querySelectorAll('[data-daily-submit-group]').forEach(button => {
  button.addEventListener('click', async () => {
    const taskIds = button.dataset.taskIds.split(',').filter(Boolean);
    const answers = {};
    taskIds.forEach(taskId => {
      const editor = document.querySelector(`.daily-inline-sandbox[data-task-id="${taskId}"] [data-inline-answer]`);
      if (button.dataset.timeExpired !== 'true' && editor?.value.trim()) answers[taskId] = editor.value;
    });
    const status = button.parentElement.querySelector('[data-group-submit-status]');
    button.disabled = true;
    status.textContent = 'Submitting task…';
    const csrf = document.cookie.split('; ').find(item => item.startsWith('ora_csrf='))?.split('=')[1] || '';
    try {
      const response = await fetch(`/api/portal/daily-tasks/submit-group/${button.dataset.taskId}`, {
        method: 'POST', credentials: 'same-origin',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': decodeURIComponent(csrf)},
        body: JSON.stringify({taskIds, answers}),
      });
      const data = await readJsonResponse(response);
      if (!response.ok) throw new Error(data.error || 'Could not submit this task.');
      status.textContent = data.message || 'Task submitted.';
      button.disabled = data.questions.every(item => item.state === 'completed');
      data.questions.forEach(item => document.dispatchEvent(new CustomEvent('portal:daily-task-submitted', {
        detail: {taskId: item.taskId, state: item.state || 'submitted'},
      })));
    } catch (error) {
      status.textContent = error.message;
      button.disabled = false;
    }
  });
});

// Feedback choices use the same themed select controls as the rest of the portal.
document.querySelectorAll('[data-feedback-macro]').forEach(select => select.addEventListener('change', () => {
  const feedback = select.closest('form').querySelector('[name="feedback"]');
  if (select.value && feedback) { feedback.value = select.value; feedback.focus(); }
}));
