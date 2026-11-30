document.querySelectorAll('[data-email-delivery]').forEach(form => {
  const custom = form.querySelector('[data-custom-delivery]');
  const defaultInfo = form.querySelector('[data-default-delivery]');
  const status = form.querySelector('[data-delivery-status]');
  form.querySelectorAll('[name="delivery_mode"]').forEach(radio => radio.addEventListener('change', () => {
    const isCustom = radio.value === 'custom';
    custom.hidden = !isCustom;
    defaultInfo.hidden = isCustom;
    status.textContent = '';
  }));
  form.querySelector('[data-test-delivery]')?.addEventListener('click', async event => {
    const button = event.currentTarget;
    button.disabled = true;
    status.textContent = 'Testing connection...';
    try {
      const data = new FormData(form);
      data.set('action', 'test_delivery');
      const response = await fetch(form.dataset.testUrl, {method:'POST', body:data, credentials:'same-origin'});
      const result = await response.json();
      status.textContent = result.message || 'Connection could not be verified.';
    } catch (_) { status.textContent = 'Connection could not be verified. Check delivery settings.'; }
    finally { button.disabled = false; }
  });
});
