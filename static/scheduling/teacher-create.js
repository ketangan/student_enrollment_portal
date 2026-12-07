(() => {
  const form = document.querySelector('[data-teacher-create]');
  if (!form) return;
  const rows = [...form.querySelectorAll('[data-weekday]')];
  const copy = form.querySelector('[data-copy-monday]');
  const minTime = 480, maxTime = 1320;
  const minutes = value => value ? Number(value.slice(0, 2)) * 60 + Number(value.slice(3, 5)) : null;
  const clock = value => `${String(Math.floor(value / 60)).padStart(2, '0')}:${String(value % 60).padStart(2, '0')}`;
  const label = value => {
    const hour = Math.floor(value / 60), minute = value % 60;
    return `${hour % 12 || 12}${minute ? ':' + String(minute).padStart(2, '0') : ''} ${hour < 12 ? 'am' : 'pm'}`;
  };
  const controls = rows.map(row => ({
    row, day: row.querySelector('[name=weekdays]'),
    times: [...row.querySelectorAll('[data-exact-time]')],
    handles: [...row.querySelectorAll('[data-time-handle]')],
    range: row.querySelector('.teacher-range'),
    button: row.querySelector('[data-time-label]'),
    editor: row.querySelector('.teacher-exact-times'),
  }));
  function update(c) {
    const enabled = c.day.checked;
    const values = c.times.map(input => minutes(input.value));
    c.row.classList.toggle('is-off', !enabled);
    [...c.times, ...c.handles, c.button].forEach(input => { input.disabled = !enabled; });
    // Rendering the slider never rounds the actual form values.
    const start = values[0] ?? 540, end = values[1] ?? 1020;
    c.handles[0].value = Math.max(minTime, Math.min(maxTime - 1, start, end - 1));
    c.handles[1].value = Math.min(maxTime, Math.max(minTime + 1, end, start + 1));
    c.handles.forEach((handle, index) => handle.setAttribute('aria-valuetext',
      values[index] === null ? 'Not set' : label(values[index])));
    c.range.style.setProperty('--start', `${(Number(c.handles[0].value) - minTime) / (maxTime - minTime) * 100}%`);
    c.range.style.setProperty('--end', `${(Number(c.handles[1].value) - minTime) / (maxTime - minTime) * 100}%`);
    const startLabel = (start < 720) === (end < 720) ? label(start).replace(/ (am|pm)$/, '') : label(start);
    c.button.textContent = !enabled ? 'Off' : values.includes(null) ? 'Set hours' : `${startLabel}\u2013${label(end)}`;
    if (!enabled) c.editor.hidden = true;
    c.button.setAttribute('aria-expanded', String(!c.editor.hidden));
  }
  function refresh() {
    controls.forEach(update);
    copy.disabled = !controls[0].day.checked || controls[0].times.some(input => !input.value) ||
      minutes(controls[0].times[0].value) >= minutes(controls[0].times[1].value);
  }
  controls.forEach(c => {
    c.range.hidden = c.button.hidden = false;
    c.editor.hidden = !c.editor.querySelector('.errorlist');
    c.button.addEventListener('click', () => {
      c.editor.hidden = !c.editor.hidden;
      c.button.setAttribute('aria-expanded', String(!c.editor.hidden));
      if (!c.editor.hidden) c.times[0].focus();
    });
    c.times.forEach(input => input.addEventListener('input', refresh));
    c.handles.forEach((handle, index) => {
      function move(value) {
        const other = minutes(c.times[1 - index].value) ?? Number(c.handles[1 - index].value);
        const bounded = Math.max(minTime, Math.min(maxTime, index === 0 ? Math.min(value, other - 1) : Math.max(value, other + 1)));
        // Off-scale exact hours remain authoritative; a slider must not cross them.
        if (index === 0 ? bounded >= other : bounded <= other) return;
        if (!c.times[1 - index].value) c.times[1 - index].value = clock(other);
        c.times[index].value = clock(bounded);
        refresh();
      }
      handle.addEventListener('input', () => move(Math.round(Number(handle.value) / 30) * 30));
      handle.addEventListener('keydown', event => {
        const delta = {ArrowLeft: -30, ArrowDown: -30, ArrowRight: 30, ArrowUp: 30, PageDown: -120, PageUp: 120}[event.key];
        if (delta !== undefined || event.key === 'Home' || event.key === 'End') {
          event.preventDefault();
          move(event.key === 'Home' ? minTime : event.key === 'End' ? maxTime : Number(handle.value) + delta);
        }
      });
    });
  });
  form.addEventListener('change', refresh);
  copy.addEventListener('click', () => {
    controls.slice(1, 5).forEach(c => {
      c.day.checked = true;
      c.times.forEach((input, index) => { input.value = controls[0].times[index].value; });
    });
    refresh();
  });
  let submitting = false;
  form.addEventListener('submit', event => {
    if (submitting) { event.preventDefault(); return; }
    submitting = true;
    form.querySelector('[type=submit]').disabled = true;
  });
  window.addEventListener('pageshow', () => {
    submitting = false;
    form.querySelector('[type=submit]').disabled = false;
  });
  form.classList.add('has-time-sliders');
  refresh();
})();
