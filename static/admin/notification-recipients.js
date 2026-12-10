// Notification recipients (templates/shared/email_recipients.html): checks comma-separated
// addresses on submit, then re-checks a flagged field as it is edited. Not on blur: the error line
// would push Save down under the pointer and swallow the click. The server validates again.
(() => {
  const form = document.getElementById('notif-form');
  if (!form) return;
  const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
  const fields = ['notif-to', 'notif-cc', 'notif-bcc', 'notif-leads-to']
    .map(id => [document.getElementById(id), document.getElementById(id + '-error')])
    .filter(([input, error]) => input && error);

  const show = (input, error, message) => {
    error.textContent = message;
    error.hidden = !message;
    if (message) input.setAttribute('aria-invalid', 'true');
    else input.removeAttribute('aria-invalid');
    return !message;
  };
  const check = (input, error) => {
    const bad = input.value.split(',').map(part => part.trim()).filter(Boolean)
      .filter(address => !EMAIL.test(address));
    return show(input, error, bad.length ? 'Invalid: ' + bad.join(', ') : '');
  };

  fields.forEach(([input, error]) => input.addEventListener('input', () => {
    if (input.hasAttribute('aria-invalid')) check(input, error);
  }));
  form.addEventListener('submit', event => {
    let valid = fields.map(([input, error]) => check(input, error)).every(Boolean);
    const [to, cc, bcc] = ['notif-to', 'notif-cc', 'notif-bcc'].map(id => document.getElementById(id));
    const toError = document.getElementById('notif-to-error');
    if (to && cc && bcc && toError && !to.value.trim() && (cc.value.trim() || bcc.value.trim())) {
      valid = show(to, toError, "'To' is required when CC or BCC is set.");
    }
    if (!valid) {
      event.preventDefault();
      form.querySelector('[aria-invalid="true"]')?.focus();
    }
  });
})();
