(() => {
  const field = document.getElementById('bc-contact-search');
  if (!field) return;
  const initial = JSON.parse(document.getElementById('bc-recipient-edits').textContent) || {};
  const extra = new Set(initial.extra_emails || []);
  const excluded = new Set(initial.excluded_emails || []);
  const options = document.getElementById('bc-contact-options');
  const status = document.getElementById('bc-contact-status');
  let timer, version = 0, controller;
  function feedback(message) { status.textContent = message; status.hidden = !message; }
  function changed() {
    if (window.fetchAudience) window.fetchAudience();
  }
  function add(email) {
    extra.add(email.trim().toLowerCase()); excluded.delete(email.trim().toLowerCase());
    version++; controller?.abort(); clearTimeout(timer);
    field.value = ''; options.replaceChildren(); feedback(''); changed(); field.focus();
  }
  function validEmail(value) {
    const input = document.createElement('input');
    input.type = 'email'; input.required = true; input.value = value;
    return input.checkValidity() && value.includes('.') && !value.includes(',');
  }
  function option(email, label, detail) {
    const button = document.createElement('button');
    button.type = 'button'; button.textContent = label;
    if (detail) { const small = document.createElement('small'); small.textContent = detail; button.append(small); }
    button.addEventListener('click', () => add(email)); options.append(button);
  }
  field.addEventListener('input', () => {
    const current = ++version, query = field.value.trim();
    controller?.abort(); clearTimeout(timer); options.replaceChildren(); feedback('');
    if (query.length < 2) return;
    timer = setTimeout(async () => {
      controller = new AbortController();
      try {
        const url = new URL(field.parentElement.dataset.contactsUrl, location.href);
        url.searchParams.set('q', query);
        const response = await fetch(url, {signal:controller.signal, headers:{Accept:'application/json'}});
        if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) throw new Error();
        const data = await response.json();
        if (current !== version) return;
        data.contacts.forEach(r => option(r.email, r.student_names || r.name || r.email, [r.name, r.email].filter(Boolean).join(' · ')));
        if (validEmail(query) && !data.contacts.some(r => r.email.toLowerCase() === query.toLowerCase())) option(query, 'Add ' + query);
        else if (!data.contacts.length) feedback('No matching contacts. Enter a full email address to add someone else.');
      } catch (error) {
        if (current === version && error.name !== 'AbortError') feedback('Unable to search contacts. Try again.');
      }
    }, 200);
  });
  field.addEventListener('keydown', event => {
    if (event.key === 'Escape') { version++; options.replaceChildren(); feedback(''); }
    if (event.key === 'ArrowDown') { event.preventDefault(); options.querySelector('button')?.focus(); }
    if (event.key === 'Enter') {
      event.preventDefault();
      if (!event.isComposing && validEmail(field.value.trim())) add(field.value);
    }
  });
  document.addEventListener('click', event => {
    if (!field.parentElement.contains(event.target)) { version++; options.replaceChildren(); }
  });
  window.broadcastRecipients = {
    hasAudience: () => extra.size > 0 || !!initial.resend_id,
    append(data) {
      extra.forEach(email => data.append('extra_emails', email));
      excluded.forEach(email => data.append('excluded_emails', email));
      if (initial.resend_id) data.append('resend_id', initial.resend_id);
    },
    addRemove(pill, recipient) {
      const button = document.createElement('button');
      button.type = 'button'; button.className = 'rp-remove';
      button.setAttribute('aria-label', 'Exclude ' + recipient.email); button.title = 'Exclude this email address';
      const icon = document.createElement('i'); icon.dataset.lucide = 'x'; icon.setAttribute('aria-hidden', 'true'); button.append(icon);
      button.addEventListener('click', () => { excluded.add(recipient.email.trim().toLowerCase()); changed(); });
      pill.append(button);
    },
  };
  document.getElementById('bc-form').addEventListener('submit', event => {
    if (field.value.trim()) {
      if (!validEmail(field.value.trim())) {
        event.preventDefault();
        feedback('Choose a matching contact or enter a full email address.');
        field.focus();
        return;
      }
      add(field.value);
    }
    const container = document.getElementById('bc-recipient-inputs'); container.replaceChildren();
    const data = new URLSearchParams(); window.broadcastRecipients.append(data);
    data.forEach((value, name) => {
      const input = document.createElement('input'); input.type = 'hidden'; input.name = name; input.value = value; container.append(input);
    });
  });
  changed();
})();
