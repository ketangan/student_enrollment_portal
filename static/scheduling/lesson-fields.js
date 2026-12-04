(() => {
  function mount(root) {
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
      placeholder.textContent = !service.value ? 'Choose a lesson type first' :
        matches.length ? 'Choose a teacher' : 'No teachers offer this lesson type';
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
