/* Both template editing and reservation composition use the same editor. */
(() => {
  const form = document.querySelector('[data-email-form]');
  if (!form) return;
  const deleteOpen = form.querySelector('[data-template-delete-open]');
  if (deleteOpen) {
    const confirmation = form.querySelector('[data-template-delete-confirm]');
    const footer = form.querySelector('[data-template-footer]');
    const keep = form.querySelector('[data-template-delete-keep]');
    const toggle = open => {
      confirmation.hidden = !open;
      footer.hidden = open;
      confirmation.querySelector('input').disabled = !open;
      (open ? keep : deleteOpen).focus({preventScroll:true});
    };
    deleteOpen.addEventListener('click', () => toggle(true));
    keep.addEventListener('click', () => toggle(false));
  }
  const wrapper = form.querySelector('[data-email-editor]');
  const textarea = wrapper.querySelector('textarea');
  const editor = wrapper.querySelector('[contenteditable]');
  const toolbar = wrapper.querySelector('[role="toolbar"]');
  // The initial value and template options are sanitized on the server.
  editor.innerHTML = textarea.value;
  editor.hidden = toolbar.hidden = false;
  textarea.hidden = true;
  textarea.required = false;
  editor.setAttribute('aria-required', 'true');
  wrapper.querySelector('label').htmlFor = 'email-rich-message';
  editor.id = 'email-rich-message';
  const subject = form.querySelector('[name="subject"]');
  const selector = form.querySelector('[name="template"]');
  let dirty = Boolean(subject.value || textarea.value);
  let selectedTemplate = selector?.value || '';
  let savedRange = null;
  const sync = () => { textarea.value = editor.innerHTML; };
  editor.addEventListener('input', () => { dirty = true; sync(); });
  subject.addEventListener('input', () => { dirty = true; });
  document.addEventListener('selectionchange', () => {
    const selection = window.getSelection();
    if (selection.rangeCount && editor.contains(selection.anchorNode) && editor.contains(selection.focusNode)) {
      savedRange = selection.getRangeAt(0).cloneRange();
    }
  });
  const restoreSelection = () => {
    editor.focus();
    if (savedRange && editor.contains(savedRange.commonAncestorContainer)) {
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(savedRange);
    }
  };
  const insertText = text => {
    restoreSelection();
    document.execCommand('insertText', false, text);
    dirty = true;
    sync();
  };
  // Paste and drag/drop never introduce executable or tracking markup.
  editor.addEventListener('paste', event => {
    event.preventDefault();
    insertText(event.clipboardData.getData('text/plain'));
  });
  editor.addEventListener('drop', event => { event.preventDefault(); });
  toolbar.addEventListener('click', event => {
    const button = event.target.closest('[data-command]');
    if (!button) return;
    restoreSelection();
    let value = null;
    if (button.dataset.command === 'createLink') {
      value = window.prompt('Link URL (https:// or mailto:)');
      if (!value) return;
      if (!/^(https?:\/\/|mailto:)/i.test(value.trim())) {
        window.alert('Enter an https://, http:// or mailto: link.');
        return;
      }
    }
    document.execCommand(button.dataset.command, false, value);
    dirty = true;
    sync();
  });
  window.EmailTemplateTokens.attach({editor, subject, buttons: form.querySelectorAll('[data-token]'),
    inputs: Array.from(form.querySelectorAll('[name="heading"]')),
    changed: () => { dirty = true; sync(); }});
  form.querySelectorAll('.email-insert-fields').forEach(menu => {
    menu.addEventListener('click', event => {
      if (event.target.closest('[data-token]')) menu.open = false;
    });
    menu.addEventListener('keydown', event => {
      if (event.key === 'Escape') { menu.open = false; menu.querySelector('summary').focus(); }
    });
  });
  const read = id => JSON.parse(document.getElementById(id)?.textContent || '{}');
  const options = read('email-options');
  const updateLink = value => {
    const token = form.querySelector('[name="link_token"]');
    if (!token) return;
    token.value = value?.link_token || '';
    const note = form.querySelector('[data-email-link-note]');
    note.hidden = !value?.link_hint;
    form.querySelector('[data-email-link-hint]').textContent = value?.link_hint || '';
  };
  updateLink(options[selector?.value || '']);
  const apply = value => {
    if (!value || (dirty && !window.confirm('Replace the current subject and message?'))) return false;
    subject.value = value.subject;
    editor.innerHTML = value.body;
    savedRange = null;
    dirty = false;
    sync();
    updateLink(value);
    return true;
  };
  selector?.addEventListener('change', () => {
    if (apply(options[selector.value])) selectedTemplate = selector.value;
    else selector.value = selectedTemplate;
  });
  form.addEventListener('submit', async event => {
    if (event.submitter?.value === 'delete') return;
    sync();
    if (!editor.textContent.trim() || textarea.value.length > 20000) {
      event.preventDefault();
      window.alert('Enter a message under 20,000 characters.');
      editor.focus();
      return;
    }
    if (event.submitter?.value === 'send_test') {
      event.preventDefault();
      const button = event.submitter;
      const status = form.querySelector('[data-test-email-status]');
      const data = new FormData(form);
      data.set('action', 'send_test');
      button.disabled = true;
      status.textContent = 'Sending test email...';
      try {
        const response = await fetch(form.getAttribute('action') || location.href, {
          method: 'POST', body: data, credentials: 'same-origin'
        });
        const result = await response.json();
        const labels = {test_recipient:'Email address', name:'Name', subject:'Subject', body:'Message'};
        status.textContent = result.message || result.error || Object.entries(result.errors || {}).map(
          ([field, errors]) => `${labels[field] || field}: ${errors.join(' ')}`).join(' ') || 'Could not confirm delivery.';
      } catch (_) {
        status.textContent = 'Delivery could not be confirmed. Check your inbox before retrying.';
      } finally {
        button.disabled = false;
      }
    }
  });
})();
