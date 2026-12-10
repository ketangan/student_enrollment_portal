// School admin settings (templates/school_admin/settings.html): section switching, selecting copy fields,
// confirmations, inactive programs and the form content override badges.
(() => {
  // Sections switch in place; the server renders the requested one, and the URL keeps ?tab= in step.
  const nav = document.getElementById('settings-tab-nav');
  if (nav) {
    const buttons = [...nav.querySelectorAll('button[data-tab]')];
    const panels = [...document.querySelectorAll('.settings-panel[data-tab]')];
    const activate = name => {
      buttons.forEach(button => {
        if (button.dataset.tab === name) button.setAttribute('aria-current', 'page');
        else button.removeAttribute('aria-current');
      });
      panels.forEach(panel => { panel.hidden = panel.dataset.tab !== name; });
      const url = new URL(window.location.href);
      url.searchParams.set('tab', name);
      window.history.replaceState(null, '', url);
    };
    buttons.forEach(button => button.addEventListener('click', () => activate(button.dataset.tab)));
  }

  // Clicking a read-only link or snippet selects it for manual copying (Copy buttons: pontora/copy.js).
  document.addEventListener('click', event => {
    const source = event.target.closest('[data-copy-source]');
    if (source) source.select();
  });

  // Destructive buttons ask first (also covers buttons outside their form via form=).
  document.addEventListener('click', event => {
    const button = event.target.closest('button[data-confirm]');
    if (button && !window.confirm(button.dataset.confirm)) event.preventDefault();
  });

  const inactiveToggle = document.getElementById('show-inactive-toggle');
  inactiveToggle?.addEventListener('change', () => {
    document.querySelectorAll('tr[data-inactive]').forEach(row => { row.hidden = !inactiveToggle.checked; });
  });

  // Form content: badge shows Unsaved / Modified / Using default; Reset restores the default.
  document.querySelectorAll('[data-slot-key]').forEach(field => {
    const key = field.dataset.slotKey;
    const badge = document.getElementById('badge_' + key);
    const reset = document.getElementById('reset_' + key);
    const fallback = (field.dataset.default || '').trim();
    const saved = (field.dataset.serverValue || '').trim();
    const refresh = () => {
      const current = field.value.trim();
      const isDefault = current === '' || current === fallback;
      field.classList.toggle('slot-field--modified', !isDefault);
      if (badge) {
        const state = current !== saved ? ['Unsaved', 'pt-badge pt-badge--warning']
          : !isDefault ? ['Modified', 'pt-badge pt-badge--info'] : ['Using default', 'pt-badge'];
        badge.textContent = state[0];
        badge.className = state[1];
      }
      if (reset) reset.hidden = isDefault;
    };
    field.addEventListener('input', refresh);
    reset?.addEventListener('click', () => {
      field.value = fallback;
      refresh();
      field.focus();
    });
  });
})();
