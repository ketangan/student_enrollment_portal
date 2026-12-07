(() => {
  function mount(root) {
  root.querySelectorAll('[data-program-room]').forEach(room => {
    if (room.dataset.roomFieldsMounted) return;
    const service = room.form.elements[room.dataset.roomService];
    if (!service) return;
    room.dataset.roomFieldsMounted = 'true';
    const location = room.form.elements.location;
    const capacity = room.form.elements.capacity;
    const options = [...room.options].filter(option => option.value);
    function updateRooms() {
      const selected = room.value;
      const program = service.selectedOptions[0]?.dataset.program || '';
      const matches = options.filter(option => {
        const programs = option.dataset.programs || '';
        return (!programs || programs.split(' ').includes(program)) &&
          (!location?.value || option.dataset.location === location.value) &&
          (!capacity?.value || Number(capacity.value) <= Number(option.dataset.capacity));
      });
      const placeholder = document.createElement('option');
      placeholder.value = '';
      placeholder.textContent = 'No room selected';
      room.replaceChildren(placeholder, ...matches);
      room.value = matches.some(option => option.value === selected) ? selected : '';
    }
    [service, location, capacity].filter(Boolean).forEach(field => field.addEventListener('change', updateRooms));
    updateRooms();
  });
  root.querySelectorAll('[data-service-teacher]').forEach(teacher => {
    if (teacher.dataset.lessonFieldsMounted) return;
    const service = teacher.form.querySelector('[data-lesson-service]');
    if (!service) return;
    teacher.dataset.lessonFieldsMounted = 'true';
    const options = [...teacher.options].filter(option => option.value);
    function update() {
      const selected = teacher.value;
      const matches = service.value ? options.filter(option =>
        (option.dataset.services || '').split(' ').includes(service.value)) : [];
      const placeholder = document.createElement('option');
      placeholder.value = '';
      const label = service.dataset?.choiceLabel || 'lesson type';
      placeholder.textContent = !service.value ? `Choose a ${label} first` :
        matches.length ? `Choose ${teacher.dataset.staffSingular || 'a teacher'}` : `No ${teacher.dataset.staffPlural || 'teachers'} offer this ${label}`;
      teacher.replaceChildren(placeholder, ...matches);
      teacher.value = matches.some(option => option.value === selected) ? selected : '';
      teacher.disabled = !matches.length;
    }
    service.addEventListener('change', update);
    update();
  });
  }
  window.LessonFields = {mount};
  mount(document);
})();
