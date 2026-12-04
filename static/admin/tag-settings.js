(() => {
  const root = document.querySelector('.tag-settings');
  if (!root) return;
  const searchForm = root.querySelector('.tag-settings-search');
  const search = searchForm.querySelector('input[type="search"]');
  const createForm = root.querySelector('.tag-settings-create');
  const createButton = createForm.querySelector('button');
  const name = createForm.querySelector('[name="name"]');
  const results = root.querySelector('#tag-settings-results');
  const error = root.querySelector('[data-tag-search-error]');
  const feedback = root.querySelector('[data-tag-management-feedback]');
  let timer, controller, revision = 0, saving = false;

  searchForm.querySelector('[data-tag-search-submit]').hidden = true;
  async function refresh() {
    clearTimeout(timer);
    controller?.abort();
    controller = new AbortController();
    const current = ++revision;
    const value = search.value;
    createButton.disabled = true;
    createForm.hidden = true;
    error.hidden = true;
    results.setAttribute('aria-busy', 'true');
    const url = new URL(searchForm.action);
    url.hash = '';
    url.search = new URLSearchParams({tab: 'general', tags_only: '1', tag_q: value});
    try {
      const response = await fetch(url, {headers: {Accept: 'application/json'}, signal: controller.signal});
      if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) throw new Error();
      const data = await response.json();
      if (current !== revision || value !== search.value) return null;
      results.innerHTML = data.html;
      name.value = value;
      createForm.hidden = !data.can_create;
      createButton.disabled = !data.can_create;
      return data;
    } catch (exception) {
      if (current === revision && exception.name !== 'AbortError') {
        error.textContent = 'Unable to search tags. Try again or reload the page.';
        error.hidden = false;
      }
      return null;
    } finally {
      if (current === revision) results.setAttribute('aria-busy', 'false');
    }
  }
  search.addEventListener('input', () => {
    if (feedback) feedback.hidden = true;
    revision++;
    controller?.abort();
    clearTimeout(timer);
    createButton.disabled = true;
    createForm.hidden = true;
    timer = setTimeout(refresh, 200);
  });
  search.addEventListener('keydown', event => {
    if (event.key === 'Enter' && event.isComposing) event.preventDefault();
  });
  searchForm.addEventListener('submit', async event => {
    event.preventDefault();
    const data = await refresh();
    // Like the student picker, Enter adds an unmatched name, not a partial search.
    if (data?.can_create && !data.has_matches && !saving) createForm.requestSubmit();
  });
  createForm.addEventListener('submit', event => {
    if (saving || createButton.disabled || name.value !== search.value) {
      event.preventDefault();
      return;
    }
    saving = true;
    createButton.disabled = true;
  });
})();
