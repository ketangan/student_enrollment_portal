(() => {
  document.querySelectorAll('[data-notification-settings]').forEach(form => {
    const controls = [...form.querySelectorAll('input[type=checkbox]')];
    const initial = controls.map(control => control.checked);
    const save = form.querySelector('button[type=submit]');
    const status = form.querySelector('[data-notification-status]');
    const update = () => {
      const dirty = controls.some((control, index) => control.checked !== initial[index]);
      save.disabled = !dirty;
      status.textContent = dirty ? 'Unsaved changes' : 'No unsaved changes';
    };
    form.addEventListener('change', update);
    window.addEventListener('pageshow', update);
    update();
  });
  document.querySelectorAll('[data-guide-upload]').forEach(form => {
    const file = form.querySelector('input[type=file]');
    const picker = form.querySelector('.communication-file-picker');
    const submit = form.querySelector('[data-guide-submit]');
    const selection = form.querySelector('[data-guide-selection]');
    form.classList.add('is-enhanced');
    picker.hidden = false;
    const update = () => {
      submit.hidden = !file.files.length;
      selection.textContent = file.files.length ? file.files[0].name : '';
    };
    file.addEventListener('change', update);
    update();
  });
})();
