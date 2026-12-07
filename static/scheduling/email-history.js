/* Read the existing protected message preview inside native disclosures. */
(() => {
  'use strict';
  function initialize(root) {
  root.querySelectorAll('[data-message-url]').forEach(disclosure => {
    const target = disclosure.querySelector('[data-message-target]');
    const status = disclosure.querySelector('[data-message-load-status]');
    const reload = disclosure.querySelector('[data-message-reload]');
    const badge = disclosure.querySelector('[data-message-status]');
    let busy = false, loaded = false;
    async function load() {
      if (busy) return;
      busy = true;
      target.setAttribute('aria-busy', 'true');
      reload.hidden = true;
      status.textContent = 'Loading email...';
      try {
        const response = await fetch(disclosure.dataset.messageUrl, {credentials:'same-origin'});
        if (!response.ok) throw new Error('Unavailable message');
        const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
        const content = doc.querySelector('[data-message-content]');
        const freshBadge = doc.querySelector('[data-message-status]');
        // Login and unrelated redirects are not a successful message response.
        if (content?.dataset.messageId !== disclosure.dataset.messageId || !freshBadge) throw new Error('Unavailable message');
        target.replaceChildren(content);
        badge.replaceChildren(...freshBadge.childNodes);
        loaded = true;
        window.PontoraEmailPreviewSize?.fit(content);
        status.textContent = '';
      } catch {
        status.textContent = 'Could not load this email. Reload details to try again.';
        reload.hidden = false;
      } finally {
        busy = false;
        target.removeAttribute('aria-busy');
      }
    }
    disclosure.addEventListener('toggle', () => {
      if (disclosure.open) {
        if (!loaded) load();
        else window.PontoraEmailPreviewSize?.fit(target);
      }
    });
    reload.addEventListener('click', () => load());
    target.addEventListener('submit', async event => {
      const form = event.target.closest('[data-message-resend]');
      if (!form) return;
      event.preventDefault();
      if (busy) return;
      busy = true;
      const button = form.querySelector('button');
      button.disabled = true;
      status.textContent = 'Queuing email...';
      try {
        const response = await fetch(form.getAttribute('action'), {method:'POST', body:new FormData(form), credentials:'same-origin'});
        const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
        const content = doc.querySelector('[data-message-content]');
        const freshBadge = doc.querySelector('[data-message-status]');
        if (content?.dataset.messageId !== disclosure.dataset.messageId || !freshBadge) throw new Error('Unavailable message');
        target.replaceChildren(content);
        badge.replaceChildren(...freshBadge.childNodes);
        window.PontoraEmailPreviewSize?.fit(content);
        status.textContent = response.ok ? 'Email queued.' : '';
      } catch {
        status.textContent = 'Could not confirm the result. Reload details before trying again.';
        reload.hidden = false;
      } finally { busy = false; }
    });
    // Native details can be opened before this deferred script has initialized.
    if (disclosure.open) load();
  });
  }
  initialize(document);
  document.querySelectorAll('[data-email-history]').forEach(history => {
    const list = history.querySelector('[data-email-list]');
    const status = history.querySelector('[data-email-list-status]');
    const filters = history.querySelectorAll('[data-email-filter]');
    let busy = false;
    history.addEventListener('click', async event => {
      const link = event.target.closest('[data-email-filter], [data-email-more]');
      if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button) return;
      event.preventDefault();
      if (busy) return;
      busy = true;
      list.setAttribute('aria-busy', 'true');
      const append = link.hasAttribute('data-email-more');
      const url = new URL(link.href);
      const selected = url.searchParams.get('email_status') || 'all';
      const before = url.searchParams.get('before') || '';
      url.hash = '';
      url.searchParams.set('email_history', '1');
      status.textContent = 'Loading emails...';
      try {
        const response = await fetch(url, {credentials:'same-origin'});
        if (!response.ok) throw new Error('Unavailable history');
        const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
        const page = doc.querySelector('[data-email-page]');
        if (!page || page.dataset.emailStatus !== selected || page.dataset.emailBefore !== before) throw new Error('Unavailable history');
        initialize(page);
        const first = page.querySelector('summary');
        if (append) {
          link.remove();
          list.append(page);
          first?.focus({preventScroll:true});
        } else {
          list.replaceChildren(page);
          filters.forEach(filter => {
            if (filter.dataset.emailFilter === selected) filter.setAttribute('aria-current', 'true');
            else filter.removeAttribute('aria-current');
          });
        }
        status.textContent = '';
      } catch {
        status.textContent = 'Could not load emails. Try again.';
      } finally {
        busy = false;
        list.removeAttribute('aria-busy');
      }
    });
  });
})();
