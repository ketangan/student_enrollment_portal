(() => {
  "use strict";
  function mount(root) {
    const notice = root.querySelector('[data-booking-notification]');
    if (notice && !notice.dataset.mounted) {
      notice.dataset.mounted = '1';
      const form = notice.closest('form');
      const original = JSON.parse(form.querySelector('#booking-change-fields').textContent);
      const rows = notice.querySelector('[data-booking-change-rows]');
      const toggle = notice.querySelector('[name=notify_customer]');
      const display = (control, value) => control.tagName === 'SELECT'
        ? [...control.options].find(option => option.value === value)?.textContent || value
        : value || 'None';
      const updateNotice = () => {
        rows.replaceChildren();
        for (const field of original) {
          const control = form.elements.namedItem(field.name);
          if (!control || control.value === field.value || field.name === 'price_adjustment' && Number(control.value) === Number(field.value)) continue;
          const row = document.createElement('p');
          const old = document.createElement('del'); old.textContent = display(control, field.value);
          const next = document.createElement('strong'); next.textContent = display(control, control.value);
          row.append(`${field.label}: `, old, ' → ', next); rows.append(row);
        }
        notice.hidden = !rows.children.length;
        notice.querySelector('[data-booking-changes]').hidden = !rows.children.length;
        const note = notice.querySelector('[data-customer-note]');
        const notify = Boolean(toggle && toggle.checked);
        if (note && !notice.querySelector('[data-staff-notification]')) note.hidden = !notify;
        const save = form.querySelector('[data-reservation-save]');
        // A reviewed price change still needs confirmation, regardless of email choice.
        if (save && save.dataset.reservationSave !== 'confirm') {
          save.textContent = !notice.hidden && notify ? 'Save and notify' : 'Save';
        }
      };
      form.addEventListener('input', updateNotice);
      form.addEventListener('change', updateNotice);
      updateNotice();
    }
    const removals = root.querySelector('[data-original-count]');
    const quantity = root.querySelector('[name="quantity"]');
    if (!removals || !quantity) return;
    const choices = [...removals.querySelectorAll('input[type="checkbox"]')];
    const update = () => {
      const count = Math.max(0, Number(removals.dataset.originalCount) - Number(quantity.value));
      removals.hidden = !count;
      removals.querySelector('[data-removal-count]').textContent = `Select ${count} participant${count === 1 ? '' : 's'} to remove.`;
      for (const choice of choices) {
        choice.disabled = !count;
        if (!count) choice.checked = false;
      }
    };
    quantity.addEventListener('input', update);
    update();
  }
  window.BookingEditFields = {mount};
  mount(document);
})();
