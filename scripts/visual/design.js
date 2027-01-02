// Evaluated on rendered, synthetic Playwright fixtures. Never record customer text.
({required, payments}) => {
  const touch = matchMedia("(pointer: coarse)").matches;
  const issues = new Set();
  const counts = {};
  const visible = el => el.checkVisibility({ visibilityProperty: true, opacityProperty: true })
    && el.getClientRects().length && !el.closest('[hidden], .pt-sr-only');
  const elements = selector => Array.from(document.querySelectorAll(selector)).filter(visible);
  const probe = document.createElement("span");
  document.body.append(probe);
  function color(token) {
    probe.style.color = 'var(--pt-' + token + ')';
    return getComputedStyle(probe).color;
  }
  const ink = color("ink"), muted = color("ink-muted"), secondary = color("ink-secondary");
  const disabled = color("ink-disabled"), onHand = color("accent-hover"), reserved = color("warning");
  probe.remove();

  function check(name, selector, expected) {
    const nodes = elements(selector);
    counts[name] = nodes.length;
    for (const el of nodes) {
      const css = getComputedStyle(el);
      const rules = typeof expected === 'function' ? expected(el) : expected;
      for (const [property, want] of Object.entries(rules)) {
        if (css[property] !== want)
          issues.add(name + ': ' + property + ' ' + css[property] + ' (expected ' + want + ')');
      }
    }
  }
  const type = (size, weight, color) => ({
    fontSize: size + 'px', fontWeight: String(weight), ...(color && {color}),
  });
  check('label', '.pt-label', type(13, 600, ink));
  check('field', '.pt-input:not([type=hidden]), .pt-select', el => {
    // The header switcher stays compact. Dense records controls expand on touch.
    const switcher = el.matches('.pt-appbar__end .pt-select');
    const compact = !touch && (switcher || el.matches('.records-status, .records-bulk-bar :is(.pt-select,.pt-input)'));
    return {fontSize: switcher || compact ? '13px' : touch ? '16px' : '14px',
      minHeight: compact ? '36px' : '44px', color: el.matches(':disabled') ? disabled : ink};
  });
  check('button', '.pt-btn', el => {
    const small = el.classList.contains('pt-btn--sm');
    const compact = el.closest('.schedule-compact :is(.booking-page-heading,.calendar-toolbar,.calendar-segment)')
      && matchMedia('(min-width: 801px) and (pointer: fine)').matches;
    const toolbar = el.matches('.calendar-toolbar button');
    return {...type(compact ? 12 : small ? 13 : 14, 600),
      minHeight: compact ? '40px' : small && !touch && !toolbar ? '36px' : '44px',
      alignItems: 'center', justifyContent: 'center'};
  });
  check('actions', '.pt-btn-group', {alignItems: 'center', columnGap: '12px'});
  check('card', '.pt-card:not(.pt-auth__card)', el => ({
    // A printable document uses paper margins, not the spacing of a form card.
    padding: el.matches('.booking-document') ? (matchMedia('(max-width: 600px)').matches ? '24px 18px' : '48px')
      : el.matches('.pt-card--flush') ? '0px' : el.matches('.records-search') ? '16px' : '20px',
  }));
  check('card heading', '.pt-card__header :is(h2,h3), .pt-card > :is(h2,h3):first-child', el =>
    el.matches('.pt-overline') ? {...type(11, 600, muted), textTransform: 'uppercase'} : type(15, 600));
  check('section heading', '.booking-admin .pt-title-3', el => type(15, el.matches('a.pt-link') ? 500 : 600));
  check('card body', '.pt-card__body', {padding: '20px'});
  check('detail label', '.pt-dl dt', type(13, 400, muted));
  check('detail value', '.pt-dl dd', el => type(el.matches('.pt-mono') ? 13 : 14, 400));
  check('summary', '.pt-summary--full dl > div:not(.pt-summary__total) > :is(dt,dd)', type(14, 400));
  check('total', '.pt-summary__total > :is(dt,dd)', type(16, 700));
  check('table heading', '.pt-table thead th', el => {
    // The select-all box provides its own 44px target (school_admin/records.css).
    const checkbox = el.matches('.records-list .records-select:has(.pt-check--box input[type=checkbox])');
    return {...type(11, 600, muted), textTransform: 'uppercase',
      paddingTop: checkbox ? '0px' : '14px', paddingBottom: checkbox ? '0px' : '10px'};
  });
  check('sort link', '.pt-table thead .reservation-sort-link', {color: muted});
  check('table', '.pt-table', {fontSize: '14px'});
  check('table cell', '.pt-table tbody td', el => ({
    color: el.matches('.inventory-table td.stock-on-hand') ? onHand
      : el.matches('.inventory-table td.stock-reserved') ? reserved : secondary,
    fontSize: el.matches('.pt-mono, .records-list td') ||
      (el.closest('.pt-table--flush') && matchMedia('(max-width: 560px)').matches) ? '13px' : '14px',
  }));
  check('dialog', '.pt-dialog', {borderRadius: '12px'});
  check('dialog body', '.pt-dialog__body', {padding: '20px'});
  check('dialog footer', '.pt-dialog__footer', {padding: '16px 20px', columnGap: '12px'});
  check('dialog heading', '.pt-dialog__header :is(h1,h2,h3)', type(18, 600));

  // Compare only siblings sharing a row; wrapping the group itself is valid.
  const toolbars = '.pt-btn-group, .pt-dialog__footer, .pt-card__footer, .pt-filters, .pt-search, .records-search, .records-actions';
  for (const group of elements(toolbars)) {
    const controls = Array.from(group.querySelectorAll(
      ':scope > :is(.pt-btn,.pt-icon-btn), :scope > :is(form,.student-tags__picker) > .pt-btn,' +
      ':scope > .pt-field > :is(.pt-input,.pt-select)'))
      .filter(visible).map(el => el.getBoundingClientRect());
    for (const [i, box] of controls.entries()) {
      for (const other of controls.slice(i+1)) {
        if (box.top < other.bottom && box.bottom > other.top &&
            (Math.abs(box.top-other.top) > 1 || Math.abs(box.bottom-other.bottom) > 1))
          issues.add('actions: misaligned controls in ' + group.classList[0]);
      }
    }
  }
  // Provider setup and terminals need their own safety notices. Check even closed
  // dialogs in Payments, without returning form data or matching fixture domains.
  if (payments) {
    const root = (document.querySelector('.settings-panel[data-tab="billing"]') || document.body).cloneNode(true);
    root.querySelectorAll('script, style, template, svg').forEach(el => el.remove());
    const copy = [document.title];
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) copy.push(walker.currentNode.nodeValue);
    for (const el of root.querySelectorAll('[aria-label], [placeholder], [title], input[type=submit]'))
      copy.push(el.ariaLabel, el.title, el.placeholder, el.type === 'submit' && el.value);
    const words = copy.join(' ').replace(/\b[\w.-]+\.test\b/gi, '');
    if (/\b(test(?:ing)?|sandbox|simulat\w*)\b/i.test(words))
      issues.add('copy: test-only wording');
  }
  for (const role of required) {
    if (!counts[role]) issues.add('missing component: ' + role);
  }
  return {counts, issues: [...issues]};
}
