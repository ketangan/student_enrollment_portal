// Display only. The server resolves the selected references again at save.
(function () {
  const form = document.getElementById('agreement');
  function update() {
    for (const section of form.querySelectorAll('[data-new]')) {
      const key = section.dataset.new;
      const select = form.elements.namedItem(key);
      section.hidden = select.value !== 'new';
      const fields = Array.from(section.querySelectorAll('input'));
      for (const field of fields) {
        field.disabled = section.hidden;
        field.required = !section.hidden;
      }
      const label = section.hidden ? select.value && select.selectedOptions[0].textContent
        : fields.map(field => field.value.trim()).filter(Boolean).join(', ');
      form.querySelector('[data-review="' + key + '"]').textContent = label || 'Not set';
    }
    const price = form.elements.amount;
    form.querySelector('[data-review="amount"]').textContent = price.validity.valid && price.value
      ? '$' + price.valueAsNumber.toFixed(2) : 'Not set';
  }
  form.addEventListener('input', update);
  form.addEventListener('change', update);
  window.addEventListener('pageshow', update);
  update();
})();
