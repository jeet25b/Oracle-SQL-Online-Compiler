(() => {
  'use strict';
  const root = document.querySelector('[data-notification-center]');
  if (!root) return;
  const toggle = root.querySelector('[data-notification-toggle]');
  const menu = root.querySelector('[data-notification-menu]');
  const list = root.querySelector('[data-notification-list]');
  const badge = root.querySelector('[data-notification-count]');
  const csrf = toggle.dataset.csrf || '';

  const style = document.createElement('style');
  style.textContent = `
    .notification-center{position:relative}.notification-toggle{position:relative;display:flex;align-items:center;gap:6px;padding:8px 10px;border:1px solid var(--border);border-radius:9px;background:var(--surface);color:var(--text);font:inherit;font-size:12px;cursor:pointer}.notification-count{display:inline-grid;place-items:center;min-width:17px;height:17px;padding:0 4px;border-radius:99px;background:var(--accent-strong);color:var(--on-accent);font-size:10px}.notification-count[hidden],.notification-menu[hidden]{display:none!important}.notification-menu{position:absolute;z-index:1000;top:calc(100% + 7px);right:0;width:min(360px,calc(100vw - 24px));max-height:420px;overflow:auto;padding:12px;border:1px solid var(--border);border-radius:12px;background:var(--surface);color:var(--text);box-shadow:0 14px 38px rgba(0,0,0,.28)}.notification-menu>strong{display:block;padding:2px 4px 10px}.notification-item{display:block;padding:10px 8px;border-top:1px solid var(--border);color:var(--text);text-decoration:none}.notification-item:hover,.notification-item:focus-visible{background:var(--surface-2);outline:none}.notification-item.is-unread{border-left:3px solid var(--accent-strong)}.notification-item small,.notification-item span{display:block;margin-top:3px;color:var(--muted);font-size:11px}.notification-empty{padding:14px 7px;color:var(--muted);font-size:12px}.notification-toggle:hover,.notification-toggle:focus-visible{border-color:var(--accent-strong);outline:none}
  `;
  document.head.append(style);

  function setUnread(count) {
    const unread = Number(count) || 0;
    badge.textContent = unread > 99 ? '99+' : String(unread);
    badge.hidden = unread === 0;
    toggle.setAttribute('aria-label', unread ? `Notifications, ${unread} unread` : 'Notifications');
  }
  function render(data) {
    setUnread(data.unread);
    list.replaceChildren();
    if (!data.notifications?.length) {
      const empty = document.createElement('p');
      empty.className = 'notification-empty';
      empty.textContent = 'You’re all caught up.';
      list.append(empty);
      return;
    }
    for (const item of data.notifications) {
      const link = document.createElement('a');
      link.className = `notification-item${item.read ? '' : ' is-unread'}`;
      link.href = item.url || '/portal/classwork/';
      const title = document.createElement('strong');
      title.textContent = item.title;
      link.append(title);
      if (item.message) {
        const message = document.createElement('span');
        message.textContent = item.message;
        link.append(message);
      }
      const date = document.createElement('small');
      date.textContent = new Date(item.createdAt).toLocaleString();
      link.append(date);
      link.addEventListener('click', () => {
        if (!item.read) fetch(`/api/portal/notifications/${item.id}/read`, { method: 'POST', credentials: 'same-origin', headers: { 'X-CSRFToken': csrf } });
      });
      list.append(link);
    }
  }
  let refreshing = false;
  async function refresh() {
    if (refreshing || document.hidden || navigator.onLine === false) return;
    refreshing = true;
    try {
      const response = await fetch('/api/portal/notifications', { credentials: 'same-origin', cache: 'no-store' });
      if (!response.ok) return;
      render(await response.json());
    } catch (_) { /* Notifications are a progressive enhancement; the page stays usable offline. */ }
    finally { refreshing = false; }
  }
  toggle.addEventListener('click', () => {
    const open = menu.hidden;
    menu.hidden = !open;
    toggle.setAttribute('aria-expanded', String(open));
    if (open) refresh();
  });
  document.addEventListener('pointerdown', (event) => {
    if (!root.contains(event.target)) {
      menu.hidden = true;
      toggle.setAttribute('aria-expanded', 'false');
    }
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !menu.hidden) {
      menu.hidden = true;
      toggle.setAttribute('aria-expanded', 'false');
      toggle.focus();
    }
  });
  refresh();
  window.setInterval(refresh, 60000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
  window.addEventListener('online', refresh);
})();
