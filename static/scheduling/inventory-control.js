(() => {
  const form = document.getElementById('stock-control-form');
  if (!form) return;
  const dialog = form.closest('dialog');
  const counts = form.querySelector('[name="counts_confirmed"]');
  const submit = dialog.querySelector('[type="submit"]');
  if (counts) {
    const update = () => { submit.disabled = !counts.checked; };
    counts.addEventListener('change', update);
    update();
  }
  if (form.hasAttribute('data-stock-control-errors')) dialog.showModal();
})();
