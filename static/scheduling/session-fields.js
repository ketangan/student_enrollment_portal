(() => {
  "use strict";
  function mount(root) {
    root.querySelectorAll('[data-weekday-times]').forEach(area => {
      if (area.dataset.timesMounted) return;
      area.dataset.timesMounted = 'true';
      const form = area.closest('form');
      const setup = area.closest('[data-workshop-schedule]');
      const prefix = setup ? 'schedule-' : '';
      const field = name => form.querySelector(`[name="${prefix}${name}"]`);
      const mode = field('mode');
      const start = field('starts_at') || field('start_time');
      const repeatDate = field('repeat_date');
      const sharedTime = field('shared_start_time');
      const scope = () => form.querySelector('[name="scope"]:checked')?.value;
      const days = [...form.querySelectorAll(`[name="${prefix}weekdays"]`)];
      const dateList = form.querySelector('[data-recurrence-dates]');
      function update() {
        const repeat = mode ? mode.value === 'repeat' : scope() === 'following';
        area.hidden = !repeat;
        if (sharedTime) {
          sharedTime.required = repeat;
          if (!sharedTime.value && start?.value.includes('T')) sharedTime.value = start.value.split('T')[1].slice(0, 5);
        }
        if (start) {
          start.closest('.form-field').hidden = repeat;
          start.required = !repeat && (!mode || mode.value === 'once');
          if (repeatDate && !repeatDate.value && start.value) repeatDate.value = start.value.slice(0, 10);
        }
        if (repeatDate) {
          repeatDate.closest('.form-field').hidden = !repeat;
          repeatDate.required = repeat;
        }
        for (const row of area.querySelectorAll('[data-time-day]')) {
          const input = row.querySelector('input');
          const selected = !days.length || days.some(day => day.checked && day.value === row.dataset.timeDay);
          row.hidden = !repeat || !selected;
          input.disabled = row.hidden;
          input.required = !row.hidden;
          if (!input.value && start?.value) input.value = start.value.includes('T') ? start.value.split('T')[1].slice(0, 5) : start.value;
        }
        const unit = form.querySelector('[data-repeat-unit]');
        if (unit) unit.textContent = Number(field('interval')?.value) === 1 ? 'week' : 'weeks';
        if (!dateList) return;
        dateList.hidden = !repeat;
        const from = repeatDate?.value, through = field('last_date')?.value;
        const interval = Number(field('interval')?.value);
        const dates = [];
        if (from && through && interval >= 1 && interval <= 26) {
          const first = new Date(`${from}T00:00:00Z`), end = new Date(`${through}T00:00:00Z`);
          const anchor = new Date(first); anchor.setUTCDate(anchor.getUTCDate() - (anchor.getUTCDay()+6)%7);
          // Date-only preview; the server validates local times, DST and conflicts.
          for (let date = new Date(first), n = 0; date <= end && n <= 180; n++, date.setUTCDate(date.getUTCDate()+1)) {
            const day = (date.getUTCDay()+6)%7;
            if (Math.floor((date-anchor)/604800000)%interval || !days.some(item=>item.checked && Number(item.value)===day)) continue;
            dates.push(`${date.toLocaleDateString(undefined,{timeZone:'UTC',weekday:'short',month:'short',day:'numeric'})} · ${(sharedTime || field(`weekday_time_${day}`)).value}`);
          }
        }
        dateList.querySelector('[data-recurrence-count]').textContent = `${dates.length} sessions`;
        const list = dateList.querySelector('ul'); list.replaceChildren();
        for (const text of dates) {const li = document.createElement('li'); li.textContent = text; list.append(li);}
        const submit = form.querySelector('button[type="submit"]');
        if (submit) submit.textContent = repeat ? `Create ${dates.length} sessions` : 'Create session';
      }
      form.addEventListener('input', update); form.addEventListener('change', update); update();
    });
    root.querySelectorAll('[data-new-session], [data-session-preflight], [data-reservation-fields]').forEach(form => {
      if (form.dataset.sessionFieldsMounted) return;
      form.dataset.sessionFieldsMounted = "true";
      const seats = form.querySelector('input[name="capacity"], input[name="quantity"]');
      if (seats && (form.hasAttribute('data-recurring-editor') || !form.hasAttribute('data-session-preflight') && !form.hasAttribute('data-new-session'))) {
        const controls = document.createElement('div'); controls.className = 'booking-seat-stepper';
        const minus = document.createElement('button'), plus = document.createElement('button');
        minus.type = plus.type = 'button'; minus.textContent = '\u2212'; plus.textContent = '+';
        minus.setAttribute('aria-label', 'Decrease seats'); plus.setAttribute('aria-label', 'Increase seats');
        seats.before(controls); controls.append(minus, seats, plus);
        const update = () => {
          minus.disabled = seats.disabled || Number(seats.value) <= Number(seats.min || 1);
          plus.disabled = seats.disabled || Boolean(seats.max && Number(seats.value) >= Number(seats.max));
        };
        for (const [button, direction] of [[minus, -1], [plus, 1]]) button.addEventListener('click', () => {
          update();
          if (button.disabled) return;
          if (!seats.value) seats.value = seats.min || '1';
          else if (direction < 0) seats.stepDown(); else seats.stepUp();
          seats.dispatchEvent(new Event('input', {bubbles:true})); update();
        });
        form.addEventListener('input', update); form.addEventListener('change', update); form.addEventListener('seatlimit', update); update();
      }
      const mode = form.querySelector('[name="mode"]');
      if (mode) {
        const update = () => {
          for (const name of ["interval", "last_date"]) {
            const field = form.querySelector(`[name="${name}"]`);
            field.closest('.form-field').hidden = mode.value !== "repeat";
            field.required = mode.value === "repeat";
          }
          const days = form.querySelector('.session-weekdays');
          if (days) days.closest('.form-field').hidden = mode.value !== "repeat";
        };
        mode.addEventListener('change', update); update();
      }
      const notify = form.querySelector('[data-notify-customers]');
      if (notify) notify.addEventListener('change', () => {
        const field = form.querySelector('[name="notify_customers"]');
        field.value = notify.checked ? "1" : "0";
        field.dispatchEvent(new Event('input', {bubbles:true}));
      });
    });
  }
  window.SessionFields = {mount};
  mount(document);
})();
