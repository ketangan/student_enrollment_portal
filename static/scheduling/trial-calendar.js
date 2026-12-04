(() => {
  const root = document.querySelector('.trial-scheduler');
  if (!root || !window.flatpickr) return;
  const form = root.querySelector('.trial-date-form');
  const input = form.querySelector('input[name="date"]');
  const dates = JSON.parse(document.getElementById('trial-calendar-dates').textContent);
  window.flatpickr(input, {
    inline: true,
    appendTo: document.getElementById('trial-calendar'),
    dateFormat: 'Y-m-d',
    defaultDate: dates.includes(input.value) ? input.value : undefined,
    minDate: input.min,
    maxDate: input.max,
    enable: dates,
    disableMobile: true,
    monthSelectorType: 'static',
    onDayCreate: (_, __, picker, day) => {
      const enabled = !day.classList.contains('flatpickr-disabled');
      day.setAttribute('role', 'button');
      day.setAttribute('aria-disabled', String(!enabled));
      day.setAttribute('aria-pressed', String(day.classList.contains('selected')));
      if (enabled) day.tabIndex = 0;
    },
    onReady: (_, __, picker) => {
      picker.calendarContainer.classList.add('booking-calendar', 'trial-month');
      if (!picker.selectedDates.length && dates.length) picker.jumpToDate(dates[0]);
      for (const direction of ['prev', 'next']) {
        const nav = picker.calendarContainer.querySelector(`.flatpickr-${direction}-month`);
        nav.setAttribute('role', 'button');
        nav.setAttribute('aria-label', direction === 'prev' ? 'Previous month' : 'Next month');
        nav.tabIndex = 0;
        nav.addEventListener('keydown', event => {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            nav.click();
          }
        });
      }
      form.classList.add('trial-date-enhanced');
    },
    onChange: () => form.requestSubmit(),
  });
})();
