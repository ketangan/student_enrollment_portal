// Mirror the entered amount; server validation remains authoritative.
(function () {
  const amount = document.querySelector('#refund-request [name="amount"]');
  const button = document.querySelector('button[form="refund-request"]');
  if (!amount || !button) return;
  function update() {
    button.textContent = amount.validity.valid && amount.value
      ? 'Refund $' + amount.valueAsNumber.toFixed(2) : 'Confirm refund';
  }
  amount.addEventListener('input', update);
  update();
})();
