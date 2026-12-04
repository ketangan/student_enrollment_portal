document.querySelectorAll('.student-tags__picker').forEach(picker => {
  const form = picker.querySelector('form');
  const search = form.querySelector('input[type="search"]');
  const options = [...form.querySelectorAll('.student-tags__option:not(.student-tags__candidate)')];
  const toggle = picker.querySelector('.student-tags__toggle');
  const candidate = form.querySelector('.student-tags__candidate');
  const candidateName = candidate?.querySelector('.student-tags__candidate-name');
  const candidateCheck = candidate?.querySelector('input');
  const name = form.querySelector('[name="new_name"]');
  const error = form.querySelector('[role="alert"]');

  search.addEventListener('input', () => {
    const value = search.value.trim().replace(/\s+/g, ' ');
    const term = value.toLowerCase();
    options.forEach(option => { option.hidden = !option.textContent.trim().toLowerCase().includes(term); });
    if (!candidate) return;
    const exact = options.find(option => option.textContent.trim().toLowerCase() === term);
    candidate.hidden = !term || Boolean(exact);
    candidateName.textContent = value;
    candidateCheck.checked = !candidate.hidden && !options.some(option => !option.hidden);
  });
  function setOpen(open) {
    form.hidden = !open;
    toggle.setAttribute('aria-expanded', String(open));
    if (open) search.focus();
    else {
      form.reset();
      search.value = '';
      search.dispatchEvent(new Event('input'));
      error.hidden = true;
    }
  }
  toggle?.addEventListener('click', () => setOpen(form.hidden));
  picker.addEventListener('keydown', event => {
    if (event.key === 'Enter' && event.isComposing) event.preventDefault();
    if (event.key === 'Escape' && toggle) {
      setOpen(false);
      toggle.focus();
    }
  });
  document.addEventListener('click', event => {
    if (toggle && !form.hidden && !picker.contains(event.target)) setOpen(false);
  });
  form.addEventListener('submit', async event => {
    if (form.method.toLowerCase() === 'get') return;
    event.preventDefault();
    const submit = form.querySelector('button[type="submit"]');
    if (submit.disabled) return;
    if (candidate) name.value = !candidate.hidden && candidateCheck.checked ? candidateName.textContent : '';
    submit.disabled = true;
    error.hidden = true;
    try {
      const response = await fetch(form.action, {
        method: 'POST', body: new FormData(form), headers: {Accept: 'application/json'},
      });
      if (!response.headers.get('content-type')?.includes('application/json')) {
        throw new Error('Unable to save tags. Reload and try again.');
      }
      const result = await response.json();
      if (!response.ok || !result.saved) throw new Error(result.error || 'Unable to save tags. Reload and try again.');
      window.location.reload();
    } catch (exception) {
      error.textContent = exception.message || 'Unable to save tags. Please try again.';
      error.hidden = false;
      submit.disabled = false;
    }
  });
});
