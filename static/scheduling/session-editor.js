/* Shared Trial/Private modal; availability remains authoritative on the server. */
(() => {
  'use strict';
  function mount(root, url) {
    const form = root.querySelector('[data-lesson-session-editor]');
    if (!form || form.dataset.mounted || form.dataset.readOnly === 'true') return;
    form.dataset.mounted = 'true';
    const field = name => form.elements.namedItem(name);
    const find = selector => form.querySelector(selector);
    const search = find('#session-student-query');
    const results = find('[data-student-results]');
    const show = find('[data-show-students]');
    const directory = show.hasAttribute('data-student-directory');
    const more = find('[data-more-students]');
    const cancelChange = find('[data-cancel-student-change]');
    const isGroup = form.dataset.format === 'group';
    let roster = isGroup ? JSON.parse(find('#group-roster-data').textContent) : [];
    let studentRequest = 0, resourceRequest = 0, nextPage = null, searchTimer, resourceTimer;
    async function request(mode, extras = {}) {
      const target = new URL(url, window.location.origin);
      for (const [key, value] of new FormData(form)) {
        if (!['csrfmiddlewaretoken', 'revision'].includes(key)) target.searchParams.append(key, value);
      }
      target.searchParams.set('mode', mode);
      for (const [key, value] of Object.entries(extras)) target.searchParams.set(key, value);
      const response = await fetch(target, {credentials:'same-origin'});
      if (!response.ok || response.redirected) throw new Error('Unavailable');
      return response.json();
    }
    const limitsNode = find('#session-date-limits');
    if (limitsNode) {
      let limits = JSON.parse(limitsNode.textContent), validationRequest = 0;
      const touched = new Set();
      const feedback = [...form.querySelectorAll('[data-field-error]')];
      const controls = name => [...form.querySelectorAll(`[name="${name}"]`)];
      function renderError(box, messages) {
        const name = box.dataset.fieldError;
        box.hidden = !messages.length;
        box.querySelector('[data-error-message]').textContent = messages.map(item => item.message).join(' ');
        for (const input of controls(name)) {
          input.setAttribute('aria-invalid', String(messages.length > 0));
          const ids = new Set((input.getAttribute('aria-describedby') || '').split(' ').filter(Boolean));
          ids.add(box.id); input.setAttribute('aria-describedby', [...ids].join(' '));
        }
        const today = box.querySelector('.session-use-today');
        if (today) today.hidden = !messages.some(item => item.code === 'past_date');
      }
      function updateLimits() {
        if (!limits.today) return;
        field('first_date').min = limits.today; field('first_date').max = limits.latest;
        field('last_date').min = field('first_date').value > limits.today ? field('first_date').value : limits.today;
        field('last_date').max = limits.latest;
      }
      async function validate() {
        const sequence = ++validationRequest;
        try {
          const data = await request('validate');
          if (sequence !== validationRequest || !form.isConnected) return;
          limits = data.date_limits; updateLimits();
          for (const box of feedback) {
            const name = box.dataset.fieldError;
            const populated = controls(name).some(input => input.value && input.type !== 'hidden' &&
              (!['radio','checkbox'].includes(input.type) || input.checked));
            if (touched.has(name) || populated || !box.hidden) renderError(box, data.errors[name] || []);
          }
          const general = find('.session-form-error');
          if (general) {general.textContent = (data.errors.__all__ || []).map(item => item.message).join(' '); general.hidden = !general.textContent;}
        } catch (_) {
          // Keep entered values; Save still performs authoritative validation.
        }
      }
      for (const box of feedback) {
        if (!box.hidden) {
          touched.add(box.dataset.fieldError);
          renderError(box, [{message:box.querySelector('[data-error-message]').textContent,
            code:box.dataset.fieldError === 'first_date' && field('first_date').value < limits.today ? 'past_date' : ''}]);
        }
        box.querySelector('.session-use-today')?.addEventListener('click', () => {
          field('first_date').value = limits.today; touched.add('first_date');
          field('first_date').dispatchEvent(new Event('change', {bubbles:true}));
          field('first_date').focus();
        });
      }
      form.addEventListener('focusout', event => {
        if (!event.target.name || event.target.type === 'hidden') return;
        touched.add(event.target.name); validate();
      });
      form.addEventListener('change', () => {updateLimits(); validate();});
      form.addEventListener('input', () => {validationRequest++;});
      updateLimits();
    }
    function choose(student) {
      if (isGroup) {
        const key = student.enrollment ? `e:${student.enrollment}` : `s:${student.id}`;
        if (roster.some(row => row.key === key) || roster.reduce((n, row) => n + row.quantity, 0) >= Number(field('capacity').value)) return;
        roster.push({key, name:student.name, email:student.email, quantity:1, protected:false});
        if (directory) {
          clearTimeout(searchTimer);
          search.value = '';
          results.hidden = more.hidden = true;
          show.setAttribute('aria-expanded', 'false');
          search.focus();
        }
        renderRoster(); students(1, !directory); resources(); return;
      }
      field('student').value = student.id;
      field('enrollment').value = student.enrollment || '';
      find('[data-student-name]').textContent = student.name;
      find('[data-student-email]').textContent = student.email;
      find('[data-selected-student]').hidden = false;
      find('[data-student-search]').hidden = true;
      cancelChange.hidden = true;
      resources();
    }
    async function students(page = 1, open = true) {
      const current = ++studentRequest;
      try {
        const data = await request('students', {q:search.value, page});
        if (current !== studentRequest || !form.isConnected) return;
        const program = form.querySelector('[name=service]:checked')?.closest('label')?.textContent.trim() || '';
        if (!search.value) {
          const label = directory ? 'students' : `${program.toLowerCase()} students`;
          show.textContent = `Show ${label}${isGroup ? ' not in this class' : ''} (${data.count})`;
        }
        if (page === 1) results.replaceChildren();
        for (const student of data.students) {
          const button = document.createElement('button'), name = document.createElement('strong'), email = document.createElement('span');
          button.type = 'button'; name.textContent = student.name; email.textContent = student.email;
          if (isGroup) button.disabled = roster.reduce((n, row) => n + row.quantity, 0) >= Number(field('capacity').value);
          button.append(name, email); button.addEventListener('click', () => choose(student)); results.append(button);
        }
        if (!data.students.length && page === 1) results.textContent = directory ? 'No students found.' : 'No enrolled students found.';
        nextPage = data.next_page; more.hidden = !nextPage || !open; results.hidden = !open;
        show.setAttribute('aria-expanded', String(open));
      } catch (_) {
        if (current !== studentRequest) return;
        if (open) {results.hidden = false; results.textContent = 'Student search is unavailable. Try again.';}
      }
    }
    function renderRoster() {
      if (!isGroup) return;
      const list = find('[data-group-roster]'); list.replaceChildren();
      const count = roster.reduce((n, row) => n + row.quantity, 0), max = Number(field('capacity').value) || 0;
      find('[data-group-count]').textContent = `${count} of ${max} · ${Math.max(0, max-count)} spots left`;
      const progress = find('[data-group-capacity]'); progress.max = Math.max(1, max); progress.value = count;
      for (const row of roster) {
        const line = document.createElement('div'), details = document.createElement('div'), name = document.createElement('strong'), email = document.createElement('span');
        line.className = 'session-roster-row'; name.textContent = row.name; email.textContent = row.email;
        details.append(name, email); line.append(details);
        if (row.protected) {const note = document.createElement('a'); note.className = 'session-muted'; note.textContent = `View booking · ${row.quantity} place${row.quantity === 1 ? '' : 's'}`; note.href = row.booking_url; line.append(note);}
        else {const remove = document.createElement('button'); remove.type = 'button'; remove.textContent = 'Remove'; remove.setAttribute('aria-label', `Remove ${row.name}`);
          remove.addEventListener('click', () => {roster = roster.filter(item => item.key !== row.key); renderRoster(); students(1, false); resources();}); line.append(remove);}
        list.append(line);
      }
      if (!roster.length) list.textContent = 'No students assigned.';
      field('roster').value = JSON.stringify(roster.map(row => row.key));
    }
    function replaceOptions(name, options) {
      const select = field(name), value = select.value;
      select.replaceChildren(new Option(name === 'teacher' ? (form.dataset.teacherPlaceholder || 'Choose a teacher...') : 'Choose a room...', ''));
      for (const item of options) {
        const suffix = item.available === false ? ` - ${item.reason || 'Unavailable'}` : item.available === true ? ' - free' : '';
        const option = new Option(item.name + suffix, item.id);
        // Keep an existing selection submit-able so the server reports its conflict,
        // not a misleading required-field error. Other unavailable choices stay disabled.
        option.disabled = item.available === false && String(item.id) !== value;
        option.selected = String(item.id) === value;
        select.add(option);
      }
      select.value = value;
    }
    async function resources() {
      const current = ++resourceRequest;
      const status = find('[data-resource-status]');
      status.textContent = 'Checking availability...';
      try {
        const data = await request('options');
        if (current !== resourceRequest || !form.isConnected) return;
        replaceOptions('teacher', data.teachers); replaceOptions('room', data.rooms);
        const dates = find('[data-preview-dates]'); dates.replaceChildren();
        for (const date of data.dates) {const row = document.createElement('li'); row.textContent = new Intl.DateTimeFormat(undefined, {weekday:'short', month:'short', day:'numeric', year:'numeric'}).format(new Date(`${date}T12:00:00`)); dates.append(row);}
        find('[data-session-count]').textContent = data.dates.length ? `${data.dates.length} sessions` : 'Choose the schedule to preview dates';
        const count = data.dates.length;
        find('[data-save-session]').textContent = form.dataset.editing === 'true' ? 'Save changes' : count > 1 ? `Create ${count} sessions` : 'Create session';
        const teacher = data.teachers.find(item => String(item.id) === field('teacher').value);
        const room = data.rooms.find(item => String(item.id) === field('room').value);
        status.textContent = teacher?.available === false ? teacher.reason : room?.available === false ? room.reason : teacher?.available === true && (!field('room').value || room?.available === true) ? 'Available for the selected schedule.' : '';
      } catch (_) {if (current === resourceRequest) status.textContent = 'Availability could not be checked. Save will recheck every session.';}
    }
    function refresh() {
      const recurring = field('repeats').value !== 'once';
      form.querySelectorAll('[data-repeat-only]').forEach(node => {node.hidden = !recurring;});
      const [hours, minutes] = field('start_time').value.split(':').map(Number);
      const duration = Number(field('duration_minutes').value);
      const finish = find('[data-finish-time]');
      if (Number.isFinite(hours) && Number.isFinite(minutes) && duration > 0) {
        const date = new Date(2000, 0, 1, hours, minutes + duration);
        finish.textContent = `Finishes at ${new Intl.DateTimeFormat(undefined, {hour:'numeric', minute:'2-digit'}).format(date)}`;
      } else finish.textContent = '';
      clearTimeout(resourceTimer); resourceTimer = setTimeout(resources, 180);
    }
    form.addEventListener('change', event => {
      if (event.target.name === 'service') {
        if (isGroup) {
          if (!directory) roster = roster.filter(row => row.protected);
          renderRoster(); search.value = ''; students(1, false);
        }
        else {
        field('student').value = ''; field('enrollment').value = ''; search.value = '';
        cancelChange.hidden = true;
        find('[data-selected-student]').hidden = true; find('[data-student-search]').hidden = false;
        students(1, false);
        }
      }
      if (event.target.name === 'first_date' && !form.querySelector('[name=weekdays]:checked') && event.target.value) {
        const day = new Date(`${event.target.value}T12:00:00`).getDay();
        const weekday = form.querySelector(`[name=weekdays][value="${(day + 6) % 7}"]`);
        if (weekday) weekday.checked = true;
      }
      refresh();
      if (isGroup && event.target.name === 'capacity') {renderRoster(); students(1, false);}
    });
    form.addEventListener('input', event => {
      if (['start_time', 'duration_minutes', 'capacity'].includes(event.target.name)) {renderRoster(); refresh();}
    });
    show.addEventListener('click', () => {if (!results.hidden) {results.hidden = true; more.hidden = true; show.setAttribute('aria-expanded', 'false');} else students();});
    more.addEventListener('click', () => {if (nextPage) students(nextPage);});
    search.addEventListener('input', () => {clearTimeout(searchTimer); searchTimer = setTimeout(() => students(), 200);});
    find('[data-change-student]')?.addEventListener('click', () => {
      find('[data-selected-student]').hidden = true;
      find('[data-student-search]').hidden = false; cancelChange.hidden = false;
      search.value = ''; search.focus(); students();
    });
    cancelChange?.addEventListener('click', () => {
      studentRequest++; clearTimeout(searchTimer);
      find('[data-selected-student]').hidden = false;
      find('[data-student-search]').hidden = true;
      cancelChange.hidden = true;
      find('[data-change-student]').focus();
    });
    renderRoster(); students(1, false); refresh();
  }
  window.LessonSessionEditor = {mount};
})();
