/* One composer for staff-triggered booking emails, including calendar modals. */
(() => {
  'use strict';
  function mount(root) {
    root.querySelectorAll('[data-staff-notification]').forEach(module => {
      if (module.dataset.mounted) return;
      module.dataset.mounted = '1';
      const form = module.closest('form');
      const toggle = module.querySelector('input[type=checkbox]');
      const fields = module.querySelector('[data-notification-fields]');
      const template = module.querySelector('[name=notification_template]');
      const message = module.querySelector('[name=customer_message]');
      const recipient = module.querySelector('[data-preview-recipient]');
      const preview = module.querySelector('[data-notification-preview]');
      const button = module.querySelector('[data-notification-preview-toggle]');
      const status = module.querySelector('[data-notification-status]');
      const frame = module.querySelector('iframe');
      let controller, timer, revision = 0;
      function state() {
        const customer = form.elements.namedItem('purchaser_name');
        if (customer && recipient.options.length === 1) {
          recipient.options[0].textContent = customer.value.trim() || 'Customer';
        }
        fields.hidden = !toggle.checked;
        const custom = template.value === 'custom';
        module.dataset.notificationMode = custom ? 'custom' : 'saved';
        module.querySelector('[data-customer-note]').hidden = !custom;
        module.querySelector('[data-notification-saved-message]').hidden = custom;
        message.required = toggle.checked && custom;
        message.disabled = !toggle.checked || !custom;
        if (toggle.hasAttribute('data-notify-customers')) {
          form.querySelector('[name=notify_customers]').value = toggle.checked ? '1' : '0';
        }
      }
      async function refresh(version) {
        if (!toggle.checked || !recipient.value) return;
        controller = new AbortController();
        const active = controller;
        status.textContent = 'Updating preview...';
        // Visibility toggles can leave sandboxed table emails unpainted in Chromium.
        frame.dataset.updating = '';
        const body = new FormData(form);
        body.set('preview_recipient', recipient.value);
        try {
          const response = await fetch(form.action || location.href, {method:'POST', body,
            headers:{'X-Notification-Preview':'1'}, signal:active.signal});
          const data = await response.json();
          if (active.signal.aborted || version !== revision || !module.isConnected) return;
          if (!response.ok) throw new Error(data.error || 'Preview unavailable.');
          module.querySelector('[data-preview-subject]').textContent = data.subject;
          module.querySelector('[data-template-message]').textContent = data.message;
          frame.srcdoc = data.html;
          delete frame.dataset.updating;
          status.textContent = '';
        } catch (error) {
          if (!active.signal.aborted && version === revision) status.textContent = error.message;
        }
      }
      function changed(event) {
        if (event?.target === button) return;
        if (event?.target?.name === 'reason' || event?.target?.name === 'adjustment_note') return;
        state();
        controller?.abort();
        clearTimeout(timer);
        const version = ++revision;
        timer = setTimeout(() => refresh(version), 400);
      }
      button.addEventListener('click', () => {
        preview.hidden = !preview.hidden;
        button.setAttribute('aria-expanded', String(!preview.hidden));
        button.textContent = preview.hidden ? 'Preview email' : 'Hide preview';
        if (!preview.hidden) changed();
      });
      form.addEventListener('input', changed);
      form.addEventListener('change', changed);
      let recipientsKey;
      form.addEventListener('notificationrecipients', event => {
        const key = JSON.stringify(event.detail);
        if (key === recipientsKey) return;
        recipientsKey = key;
        const selected = recipient.value;
        recipient.replaceChildren(...event.detail.map(item => {
          const option = document.createElement('option');
          option.value = String(item.id); option.textContent = item.name;
          return option;
        }));
        if (event.detail.some(item => String(item.id) === selected)) recipient.value = selected;
        const count = event.detail.length;
        module.querySelector('[data-notification-recipient-count]').textContent = `${count} recipient${count === 1 ? '' : 's'}`;
        frame.dataset.updating = '';
        changed();
      });
      state();
      changed();
    });
  }
  window.StaffNotification = {mount};
  mount(document);
  new MutationObserver(() => mount(document)).observe(document.body, {childList:true, subtree:true});
})();
