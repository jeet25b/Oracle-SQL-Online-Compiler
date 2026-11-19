(() => {
  'use strict';
  const registrations = new WeakMap();

  function register(input, initialItems = [], onSelect = null) {
    if (!input) return { setItems() {}, close() {} };
    const existing = registrations.get(input);
    if (existing) {
      existing.setItems(initialItems);
      return existing;
    }

    const nativeList = document.getElementById(input.getAttribute('list'));
    if (nativeList?.tagName === 'DATALIST') nativeList.remove();
    const menuId = input.getAttribute('aria-controls') || `${input.id || 'portal-search'}Suggestions`;
    let menu = document.getElementById(menuId);
    if (menu?.tagName === 'DATALIST') {
      menu.remove();
      menu = null;
    }
    if (!menu) {
      menu = document.createElement('div');
      menu.id = menuId;
    }
    menu.className = 'theme-suggestion-menu';
    menu.setAttribute('role', 'listbox');
    menu.setAttribute('aria-label', 'Matching suggestions');
    menu.hidden = true;
    document.body.append(menu);

    input.removeAttribute('list');
    input.setAttribute('role', 'combobox');
    input.setAttribute('aria-autocomplete', 'list');
    input.setAttribute('aria-expanded', 'false');
    input.setAttribute('aria-controls', menuId);

    let items = [];
    let matches = [];
    let activeIndex = -1;
    let isFocused = false;
    let selecting = false;

    function close() {
      menu.hidden = true;
      input.setAttribute('aria-expanded', 'false');
      input.removeAttribute('aria-activedescendant');
      activeIndex = -1;
    }
    function positionMenu() {
      const rect = input.getBoundingClientRect();
      menu.style.left = `${Math.max(8, rect.left)}px`;
      menu.style.top = `${rect.bottom + 6}px`;
      menu.style.width = `${Math.max(180, rect.width)}px`;
      menu.style.maxWidth = `calc(100vw - ${Math.max(8, rect.left)}px - 8px)`;
    }
    function render() {
      const query = input.value.trim().toLocaleLowerCase();
      matches = items.filter((item) => !query || `${item.label} ${item.detail || ''}`.toLocaleLowerCase().includes(query)).slice(0, 10);
      menu.replaceChildren();
      matches.forEach((item, index) => {
        const option = document.createElement('button');
        option.type = 'button';
        option.id = `${menuId}-option-${index}`;
        option.className = 'theme-suggestion-option';
        option.setAttribute('role', 'option');
        option.setAttribute('aria-selected', String(index === activeIndex));
        const label = document.createElement('span');
        label.textContent = item.label;
        option.append(label);
        if (item.detail) {
          const detail = document.createElement('small');
          detail.textContent = item.detail;
          option.append(detail);
        }
        option.addEventListener('pointerdown', (event) => event.preventDefault());
        option.addEventListener('click', () => {
          input.value = item.value ?? item.label;
          onSelect?.(item);
          selecting = true;
          input.dispatchEvent(new Event('input', { bubbles: true }));
          selecting = false;
          close();
          input.focus();
        });
        menu.append(option);
      });
      const open = isFocused && matches.length > 0;
      menu.hidden = !open;
      input.setAttribute('aria-expanded', String(open));
      if (open) positionMenu();
    }
    function setItems(nextItems) {
      items = (Array.isArray(nextItems) ? nextItems : []).filter((item) => item && item.label)
        .map((item) => ({ ...item, label: String(item.label), detail: String(item.detail || '') }));
      activeIndex = -1;
      render();
    }
    input.addEventListener('focus', () => { isFocused = true; render(); });
    input.addEventListener('blur', () => { isFocused = false; setTimeout(close, 0); });
    input.addEventListener('input', () => { activeIndex = -1; if (!selecting) render(); });
    input.addEventListener('keydown', (event) => {
      if (menu.hidden || !matches.length) return;
      if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        event.preventDefault();
        const direction = event.key === 'ArrowDown' ? 1 : -1;
        activeIndex = activeIndex < 0 ? (direction > 0 ? 0 : matches.length - 1) : (activeIndex + direction + matches.length) % matches.length;
        const options = [...menu.querySelectorAll('[role="option"]')];
        options.forEach((option, index) => option.setAttribute('aria-selected', String(index === activeIndex)));
        input.setAttribute('aria-activedescendant', options[activeIndex].id);
        options[activeIndex].scrollIntoView({ block: 'nearest' });
      } else if (event.key === 'Enter' && activeIndex >= 0) {
        event.preventDefault();
        menu.querySelectorAll('[role="option"]')[activeIndex]?.click();
      } else if (event.key === 'Escape') {
        event.preventDefault();
        close();
      }
    });
    document.addEventListener('pointerdown', (event) => {
      if (event.target !== input && !menu.contains(event.target)) close();
    });
    window.addEventListener('resize', () => { if (!menu.hidden) positionMenu(); });
    window.addEventListener('scroll', () => { if (!menu.hidden) positionMenu(); }, true);

    const api = { setItems, close };
    registrations.set(input, api);
    setItems(initialItems);
    return api;
  }

  window.PortalSearchSuggestions = { register };
  document.querySelectorAll('input[data-search-suggestions]').forEach((input) => register(input));

  // Keep native selects as the source of truth for forms and existing page logic,
  // while giving every visible single-select a searchable menu UI.
  const enhancedSelects = new WeakMap();
  const enhancedMultipleSelects = new WeakSet();
  let selectId = 0;

  function enhanceMultipleSelect(select) {
    if (!(select instanceof HTMLSelectElement) || !select.multiple || !select.hasAttribute('data-searchable-multiple') || enhancedMultipleSelects.has(select)) return;
    const wrapper = document.createElement('div');
    wrapper.className = 'portal-searchable-select portal-searchable-multi-select';
    wrapper.dataset.forSelect = select.id || `portal-multi-select-${++selectId}`;
    wrapper.style.width = '100%';
    const trigger = document.createElement('button');
    trigger.type = 'button';
    trigger.className = 'portal-searchable-select-trigger portal-searchable-multi-trigger';
    trigger.setAttribute('aria-haspopup', 'listbox');
    trigger.setAttribute('aria-expanded', 'false');
    trigger.setAttribute('aria-controls', `${wrapper.dataset.forSelect}-listbox`);
    const menu = document.createElement('div');
    menu.className = 'portal-searchable-select-menu portal-searchable-multi-menu';
    menu.hidden = true;
    const search = document.createElement('input');
    search.type = 'search';
    search.className = 'portal-searchable-select-search';
    search.placeholder = 'Type to search classes…';
    search.setAttribute('aria-label', 'Search classes');
    search.autocomplete = 'off';
    const options = document.createElement('div');
    options.className = 'portal-searchable-select-options';
    options.id = `${wrapper.dataset.forSelect}-listbox`;
    options.setAttribute('role', 'listbox');
    options.setAttribute('aria-multiselectable', 'true');
    options.tabIndex = -1;
    const empty = document.createElement('div');
    empty.className = 'portal-searchable-select-empty';
    empty.textContent = 'No matching classes.';
    empty.hidden = true;
    menu.append(search, options, empty);
    wrapper.append(trigger, menu);
    const requiredMessage = document.createElement('small');
    requiredMessage.className = 'portal-searchable-multi-required';
    requiredMessage.textContent = 'Select at least one class.';
    requiredMessage.hidden = true;
    wrapper.append(requiredMessage);
    select.parentNode.insertBefore(wrapper, select);
    wrapper.append(select);
    select.dataset.required = String(select.required);
    select.required = false;
    select.classList.add('portal-searchable-select-native');
    select.setAttribute('aria-hidden', 'true');
    select.tabIndex = -1;

    function syncLabel() {
      const selected = [...select.selectedOptions].map((option) => option.textContent.trim());
      trigger.textContent = selected.length ? `${selected.length} class${selected.length === 1 ? '' : 'es'} selected` : 'Choose one or more classes';
      trigger.classList.toggle('is-selected', selected.length > 0);
      trigger.removeAttribute('aria-invalid');
      requiredMessage.hidden = selected.length > 0;
      options.querySelectorAll('input[type="checkbox"]').forEach((checkbox) => {
        checkbox.checked = select.options[Number(checkbox.dataset.index)]?.selected || false;
      });
    }
    function filterOptions() {
      const query = search.value.trim().toLocaleLowerCase();
      let visible = 0;
      options.querySelectorAll('.portal-searchable-multi-option').forEach((row) => {
        row.hidden = !!query && !row.dataset.label.toLocaleLowerCase().includes(query);
        if (!row.hidden) visible += 1;
      });
      empty.hidden = visible > 0;
    }
    function renderOptions() {
      options.replaceChildren();
      [...select.options].forEach((nativeOption, index) => {
        const row = document.createElement('label');
        row.className = 'portal-searchable-multi-option';
        row.dataset.label = nativeOption.textContent.trim();
        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.checked = nativeOption.selected;
        checkbox.disabled = nativeOption.disabled;
        checkbox.dataset.index = String(index);
        checkbox.addEventListener('change', () => {
          nativeOption.selected = checkbox.checked;
          select.dispatchEvent(new Event('input', { bubbles: true }));
          select.dispatchEvent(new Event('change', { bubbles: true }));
          syncLabel();
        });
        const text = document.createElement('span');
        text.textContent = nativeOption.textContent.trim();
        row.append(checkbox, text);
        options.append(row);
      });
      filterOptions();
      syncLabel();
    }
    function closeMenu() {
      menu.hidden = true;
      trigger.setAttribute('aria-expanded', 'false');
    }
    function openMenu() {
      menu.hidden = false;
      trigger.setAttribute('aria-expanded', 'true');
      search.value = '';
      filterOptions();
      search.focus();
    }
    trigger.addEventListener('click', () => menu.hidden ? openMenu() : closeMenu());
    search.addEventListener('input', filterOptions);
    search.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') { closeMenu(); trigger.focus(); }
    });
    document.addEventListener('pointerdown', (event) => { if (!wrapper.contains(event.target)) closeMenu(); });
    select.addEventListener('change', syncLabel);
    select.form?.addEventListener('submit', (event) => {
      if (select.dataset.required === 'true' && !select.selectedOptions.length) {
        event.preventDefault();
        menu.hidden = false;
        trigger.setAttribute('aria-expanded', 'true');
        trigger.setAttribute('aria-invalid', 'true');
        search.focus();
      }
    });
    const observer = new MutationObserver(renderOptions);
    observer.observe(select, { childList: true, subtree: true, attributes: true, attributeFilter: ['disabled', 'label', 'selected', 'value'] });
    enhancedMultipleSelects.add(select);
    renderOptions();
  }

  function enhanceSelect(select) {
    if (!(select instanceof HTMLSelectElement) || enhancedSelects.has(select) || select.multiple || select.size > 1 || select.hidden || getComputedStyle(select).display === 'none') return;
    if (select.getAttribute('aria-hidden') === 'true' || select.dataset.searchable === 'off') return;
    const parent = select.parentElement;
    if (!parent) return;

    const wrapper = document.createElement('div');
    wrapper.className = 'portal-searchable-select';
    wrapper.dataset.forSelect = select.id || `portal-select-${++selectId}`;
    const computed = getComputedStyle(select);
    if (computed.width && computed.width !== 'auto') wrapper.style.width = computed.width;
    if (computed.marginInlineStart !== '0px') wrapper.style.marginInlineStart = computed.marginInlineStart;
    if (computed.marginInlineEnd !== '0px') wrapper.style.marginInlineEnd = computed.marginInlineEnd;

    const trigger = document.createElement('button');
    trigger.type = 'button';
    trigger.className = 'portal-searchable-select-trigger';
    trigger.setAttribute('aria-haspopup', 'listbox');
    trigger.setAttribute('aria-expanded', 'false');
    const menu = document.createElement('div');
    menu.className = 'portal-searchable-select-menu';
    menu.hidden = true;
    const search = document.createElement('input');
    search.type = 'search';
    search.className = 'portal-searchable-select-search';
    search.placeholder = 'Type to search…';
    search.setAttribute('aria-label', `Search ${select.getAttribute('aria-label') || select.name || 'options'}`);
    search.autocomplete = 'off';
    const options = document.createElement('div');
    options.className = 'portal-searchable-select-options';
    options.setAttribute('role', 'listbox');
    const empty = document.createElement('div');
    empty.className = 'portal-searchable-select-empty';
    empty.textContent = 'No matching options.';
    empty.hidden = true;
    menu.append(search, options, empty);
    wrapper.append(trigger, menu);
    select.parentNode.insertBefore(wrapper, select);
    wrapper.append(select);

    select.classList.add('portal-searchable-select-native');
    select.setAttribute('aria-hidden', 'true');
    select.tabIndex = -1;
    trigger.setAttribute('aria-controls', `${wrapper.dataset.forSelect}-listbox`);
    options.id = `${wrapper.dataset.forSelect}-listbox`;

    let optionButtons = [];
    function syncLabel() {
      const current = select.options[select.selectedIndex];
      trigger.textContent = current ? current.textContent.trim() : 'Select an option';
      optionButtons.forEach((button) => {
        const active = button.dataset.value === (current?.value ?? '');
        button.setAttribute('aria-selected', String(active));
        button.classList.toggle('is-selected', active);
      });
    }
    function renderOptions() {
      const selectedValue = select.value;
      options.replaceChildren();
      optionButtons = [...select.options].map((nativeOption, index) => {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'portal-searchable-select-option';
        button.setAttribute('role', 'option');
        button.dataset.value = nativeOption.value;
        button.dataset.label = nativeOption.textContent.trim();
        button.disabled = nativeOption.disabled;
        button.textContent = nativeOption.textContent.trim();
        button.setAttribute('aria-selected', String(nativeOption.value === selectedValue));
        button.addEventListener('click', () => {
          select.value = nativeOption.value;
          select.dispatchEvent(new Event('input', { bubbles: true }));
          select.dispatchEvent(new Event('change', { bubbles: true }));
          closeMenu();
          trigger.focus();
        });
        options.append(button);
        return button;
      });
      filterOptions();
      syncLabel();
    }
    function filterOptions() {
      const query = search.value.trim().toLocaleLowerCase();
      let count = 0;
      optionButtons.forEach((button) => {
        const matches = !query || button.dataset.label.toLocaleLowerCase().includes(query);
        button.hidden = !matches;
        if (matches) count += 1;
      });
      empty.hidden = count > 0;
    }
    function closeMenu() {
      menu.hidden = true;
      trigger.setAttribute('aria-expanded', 'false');
    }
    function openMenu() {
      menu.hidden = false;
      trigger.setAttribute('aria-expanded', 'true');
      search.value = '';
      filterOptions();
      search.focus();
    }

    trigger.addEventListener('click', () => menu.hidden ? openMenu() : closeMenu());
    trigger.addEventListener('keydown', (event) => {
      if (event.key === 'ArrowDown' || event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        openMenu();
      }
    });
    search.addEventListener('input', filterOptions);
    search.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        closeMenu();
        trigger.focus();
      } else if (event.key === 'ArrowDown') {
        event.preventDefault();
        options.querySelector('.portal-searchable-select-option:not([hidden]):not(:disabled)')?.focus();
      }
    });
    options.addEventListener('keydown', (event) => {
      const visible = optionButtons.filter((button) => !button.hidden && !button.disabled);
      const index = visible.indexOf(event.target);
      if (event.key === 'Escape') {
        closeMenu();
        trigger.focus();
      } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        event.preventDefault();
        const next = event.key === 'ArrowDown' ? Math.min(index + 1, visible.length - 1) : Math.max(index - 1, 0);
        visible[next]?.focus();
      }
    });
    document.addEventListener('pointerdown', (event) => {
      if (!wrapper.contains(event.target)) closeMenu();
    });
    select.addEventListener('change', syncLabel);
    select.form?.addEventListener('reset', () => setTimeout(syncLabel, 0));
    const observer = new MutationObserver(renderOptions);
    observer.observe(select, { childList: true, subtree: true, attributes: true, attributeFilter: ['disabled', 'label', 'selected', 'value'] });

    // Sync assignments like select.value = "..." used by existing page scripts.
    const valueDescriptor = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value');
    if (valueDescriptor?.get && valueDescriptor?.set) {
      try {
        Object.defineProperty(select, 'value', {
          configurable: true,
          get() { return valueDescriptor.get.call(this); },
          set(value) { valueDescriptor.set.call(this, value); syncLabel(); },
        });
      } catch (_) { /* Native select remains usable if an engine disallows an own accessor. */ }
    }
    enhancedSelects.set(select, { wrapper, renderOptions });
    renderOptions();
  }

  const selectStyle = document.createElement('style');
  selectStyle.textContent = `
    .portal-searchable-select{position:relative;display:inline-block;vertical-align:middle;min-width:0;max-width:100%;box-sizing:border-box}
    .portal-searchable-select-trigger{position:relative;display:block;width:100%;min-height:38px;box-sizing:border-box;padding:9px 34px 9px 11px;border:1px solid var(--border,#334155);border-radius:9px;background:var(--surface-2,#101b2a);color:var(--text,#e2e8f0);font:inherit;text-align:left;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;cursor:pointer}
    .portal-searchable-select-trigger::after{content:'⌄';position:absolute;right:11px;top:50%;transform:translateY(-50%);color:var(--muted,#94a3b8)}
    .portal-searchable-select-trigger:hover,.portal-searchable-select-trigger:focus-visible{border-color:var(--accent-strong,#3b82f6);outline:none}
    .portal-searchable-select-menu{position:absolute;z-index:1000;top:calc(100% + 5px);left:0;right:0;min-width:100%;padding:7px;border:1px solid var(--border,#334155);border-radius:10px;background:var(--surface,#0f1724);box-shadow:0 14px 32px rgba(0,0,0,.32)}
    .portal-searchable-select-menu[hidden],.portal-searchable-select-option[hidden],.portal-searchable-select-empty[hidden]{display:none!important}
    .portal-searchable-select-search{display:block;width:100%;box-sizing:border-box;margin:0 0 6px;padding:9px 10px;border:1px solid var(--border,#334155);border-radius:7px;background:var(--surface-2,#101b2a);color:var(--text,#e2e8f0);font:inherit}
    .portal-searchable-select-options{max-height:240px;overflow:auto}
    .portal-searchable-select-option{display:block;width:100%;padding:8px 9px;border:0;border-radius:6px;background:transparent;color:var(--text,#e2e8f0);font:inherit;text-align:left;white-space:normal;cursor:pointer}
    .portal-searchable-select-option:hover,.portal-searchable-select-option.is-selected,.portal-searchable-select-option:focus-visible{background:color-mix(in srgb,var(--accent-strong,#3b82f6) 18%,var(--surface,#0f1724));outline:none}
    .portal-searchable-select-empty{padding:9px;color:var(--muted,#94a3b8);font-size:13px}
    .portal-searchable-select-native{position:absolute!important;width:1px!important;height:1px!important;padding:0!important;margin:-1px!important;overflow:hidden!important;clip:rect(0,0,0,0)!important;white-space:nowrap!important;border:0!important;opacity:0!important;pointer-events:none!important}
    .portal-searchable-multi-option{display:flex;align-items:flex-start;gap:9px;padding:8px 9px;border-radius:6px;color:var(--text,#e2e8f0);font:inherit;cursor:pointer}.portal-searchable-multi-option[hidden]{display:none!important}.portal-searchable-multi-option:hover{background:color-mix(in srgb,var(--accent-strong,#3b82f6) 18%,var(--surface,#0f1724))}.portal-searchable-multi-option input{margin:3px 0 0;accent-color:var(--accent-strong,#3b82f6)}.portal-searchable-multi-menu{min-width:min(420px,calc(100vw - 36px))}.portal-searchable-multi-trigger.is-selected{border-color:var(--accent-strong,#3b82f6)}
    .portal-searchable-multi-required{display:block;margin-top:5px;color:var(--status-error,#ef4444)}.portal-searchable-multi-required[hidden]{display:none}
  `;
  document.head.append(selectStyle);
  function scanSelects(root = document) {
    root.querySelectorAll?.('select').forEach((select) => select.hasAttribute('data-searchable-multiple') ? enhanceMultipleSelect(select) : enhanceSelect(select));
    if (root instanceof HTMLSelectElement) root.hasAttribute('data-searchable-multiple') ? enhanceMultipleSelect(root) : enhanceSelect(root);
  }
  scanSelects();
  new MutationObserver((records) => records.forEach((record) => record.addedNodes.forEach((node) => {
    if (node.nodeType === Node.ELEMENT_NODE) scanSelects(node);
  }))).observe(document.documentElement, { childList: true, subtree: true });
})();
