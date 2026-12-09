// Shared read-only DOM extraction for Playwright and interactive baseline captures.
function inspectDOM() {
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    return (
      r.width > 0 &&
      r.height > 0 &&
      getComputedStyle(el).visibility !== "hidden"
    );
  };
  const box = (el) => {
    const r = el.getBoundingClientRect();
    return {
      x: Math.round(r.x),
      y: Math.round(r.y),
      width: Math.round(r.width),
      height: Math.round(r.height),
    };
  };
  const clean = (value) =>
    String(value || "")
      .replace(/\s+/g, " ")
      .trim();
  const controls = [
    ...document.querySelectorAll(
      'header a,nav a,nav button,h1,h2,h3,button,label,thead th,[role="tab"],.settings-tab-nav a',
    ),
  ]
    .filter(visible)
    .filter((el) => !el.closest("tbody,.fc-event,.fc-list-event"))
    .map((el) => {
      const s = getComputedStyle(el);
      return {
        tag: el.tagName.toLowerCase(),
        name: clean(el.getAttribute("aria-label") || el.textContent).replace(
          /\b\d+\b/g,
          "#",
        ),
        box: box(el),
        style: {
          font: s.fontFamily,
          size: s.fontSize,
          weight: s.fontWeight,
          padding: s.padding,
          border: s.borderRadius,
          background: s.backgroundColor,
          color: s.color,
          minHeight: s.minHeight,
        },
      };
    })
    .filter((x) => x.name && x.name.length < 180);
  // Redact values only, retaining table cells, borders, headers and row actions.
  const masks = [...document.querySelectorAll("tbody td")].flatMap((td) => {
    const leaves = [...td.querySelectorAll("a,span,time")].filter(
      (el) => !el.children.length,
    );
    return (leaves.length ? leaves : [td])
      .filter(
        (el) =>
          visible(el) &&
          clean(el.textContent) &&
          !el.querySelector("button,input,select") &&
          !/^(Edit|Review|Open|Details|View|Remove|Resend)$/i.test(
            clean(el.textContent),
          ),
      )
      .map((el) => {
        const r = el.getBoundingClientRect(),
          s = getComputedStyle(el),
          px = el === td ? parseFloat(s.paddingLeft) || 0 : 0,
          py = el === td ? parseFloat(s.paddingTop) || 0 : 0;
        return {
          x: r.x + px,
          y: r.y + py,
          width: Math.max(0, r.width - 2 * px),
          height: Math.max(0, r.height - 2 * py),
        };
      });
  });
  const regions = [
    ...document.querySelectorAll("header,nav,#settings-tab-nav,thead"),
  ]
    .filter(visible)
    .map((el, i) => ({
      name: el.id || `${el.tagName.toLowerCase()}-${i}`,
      box: box(el),
    }));
  // Touch targets under 44 CSS pixels. Links inside running text are reported
  // separately: WCAG 2.5.8 exempts them, but they still matter on phones.
  const targets = [
    ...document.querySelectorAll(
      'a[href],button,input:not([type="hidden"]),select,textarea,summary,[role="button"],[role="switch"],[role="tab"]',
    ),
  ]
    .filter(visible)
    .map((el) => {
      const r = box(el);
      const label = el.labels && el.labels[0] ? el.labels[0].getBoundingClientRect() : null;
      return {
        tag: el.tagName.toLowerCase(),
        name: clean(
          el.getAttribute("aria-label") ||
            el.textContent ||
            el.getAttribute("name") ||
            el.getAttribute("type"),
        ).slice(0, 80),
        box: r,
        inline:
          getComputedStyle(el).display === "inline" &&
          !!el.parentElement &&
          clean(el.parentElement.textContent).length > clean(el.textContent).length,
        // A small checkbox or radio wrapped in a large label is still easy to tap.
        labelled: !!label && label.width >= 44 && label.height >= 44,
      };
    })
    .filter((t) => (t.box.width < 44 || t.box.height < 44) && !t.labelled);
  return {
    title: document.title,
    controls,
    smallTargets: targets,
    masks,
    regions,
    structure: {
      tables: document.querySelectorAll("table").length,
      rows: document.querySelectorAll("tbody tr").length,
      events: document.querySelectorAll(".fc-event").length,
    },
    viewport: { width: innerWidth, height: innerHeight },
    overflow: document.documentElement.scrollWidth > innerWidth,
    errorPage:
      /^(Server Error|Internal Server Error|Not Found|Page not found)/i.test(
        document.title,
      ) || /Server Error \(500\)/.test(document.body.innerText),
    // A sign-in form asks for the current password beside a visible username.
    // Copy and field types are not evidence: create-user, SMTP and set-password
    // forms also hold passwords, and confirm dialogs mention signing in.
    login: [
      ...document.querySelectorAll('input[autocomplete="current-password"]'),
    ].some(
      (input) =>
        input.form &&
        input.form.querySelector(
          'input[name="username"]:not([type="hidden"]), input[autocomplete="username"]:not([type="hidden"])',
        ),
    ),
  };
}

function compareControls(a, b) {
  const key = (c) => `${c.tag}:${c.name}`;
  const index = (items) => {
    const m = new Map();
    for (const c of items) {
      const k = key(c);
      if (!m.has(k)) m.set(k, []);
      m.get(k).push(c);
    }
    return m;
  };
  const left = index(a.controls || []),
    right = index(b.controls || []),
    changes = [];
  for (const k of new Set([...left.keys(), ...right.keys()])) {
    const l = left.get(k) || [],
      r = right.get(k) || [];
    if (l.length !== r.length)
      changes.push({
        control: k,
        kind: l.length > r.length ? "removed" : "added",
        before: l.length,
        after: r.length,
      });
    for (let i = 0; i < Math.min(l.length, r.length); i++) {
      if (JSON.stringify(l[i].style) !== JSON.stringify(r[i].style))
        changes.push({
          control: k,
          kind: "restyled",
          before: l[i].style,
          after: r[i].style,
        });
      if (
        ["x", "y", "width", "height"].some(
          (p) => Math.abs(l[i].box[p] - r[i].box[p]) > 2,
        )
      )
        changes.push({
          control: k,
          kind: "layout",
          before: l[i].box,
          after: r[i].box,
        });
    }
  }
  return changes;
}
// Also injected into pages as a classic script, where `module` does not exist.
if (typeof module !== "undefined") module.exports = { inspectDOM, compareControls };
