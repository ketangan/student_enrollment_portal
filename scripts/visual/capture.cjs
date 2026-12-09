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

// Legacy CSS leaking into Pontora shell components (AppHeader, notices, alerts, CustomerHeader,
// footer). Each shell root is cloned into a blank same-origin frame that loads only the Pontora
// stylesheets and the page's brand variables; any computed style that differs from the page's is
// a rule from elsewhere reaching the component. Read-only: the frame is removed afterwards.
const SHELL_ROOTS = ".pt-skip-link,.pt-appbar,.pt-notices,.pt-alert,.pt-brandbar,.pt-footer";
const SHELL_PROPS = [
  "color", "background-color", "font-family", "font-size", "font-weight", "font-style",
  "line-height", "letter-spacing", "text-transform", "text-decoration-line", "text-align",
  "padding-top", "padding-right", "padding-bottom", "padding-left",
  "margin-top", "margin-right", "margin-bottom", "margin-left",
  "border-top-width", "border-top-style", "border-top-color", "border-right-width",
  "border-bottom-width", "border-bottom-color", "border-left-width", "border-top-left-radius",
  "box-shadow", "min-height", "box-sizing", "display", "opacity", "white-space", "list-style-type",
];
async function shellStyleLeaks(limit = 200) {
  const roots = [...document.querySelectorAll(SHELL_ROOTS)].filter(
    (el) => !el.parentElement.closest(SHELL_ROOTS),
  );
  if (!roots.length) return [];
  const frame = document.createElement("iframe");
  frame.setAttribute("aria-hidden", "true");
  frame.style.cssText = `position:fixed;left:-20000px;top:0;border:0;width:${innerWidth}px;height:${innerHeight}px`;
  document.body.appendChild(frame);
  try {
    const doc = frame.contentDocument;
    doc.open();
    doc.write("<!doctype html><html><head></head><body></body></html>"); // standards mode, as the page
    doc.close();
    const loads = [...document.querySelectorAll('link[rel="stylesheet"]')]
      .filter((link) => /\/static\/pontora\//.test(link.href))
      .map((link) => new Promise((resolve) => {
        const copy = doc.createElement("link");
        copy.rel = "stylesheet";
        copy.href = link.href;
        copy.onload = copy.onerror = resolve;
        doc.head.appendChild(copy);
      }));
    await Promise.all(loads);
    // The design system's own <style> elements (brand values, logo backdrop) carry data-pontora;
    // copied through CSSOM because CSP may forbid inline styles.
    const brand = [...document.querySelectorAll("style[data-pontora]")]
      .map((style) => style.textContent).join("\n");
    const sheet = new frame.contentWindow.CSSStyleSheet();
    sheet.replaceSync("body{margin:0}" + brand);
    doc.adoptedStyleSheets = [sheet];
    const pairs = roots.map((root) => {
      const clone = doc.importNode(root, true);
      doc.body.appendChild(clone);
      return [root, clone];
    });
    await doc.fonts.ready;
    const label = (el) => el.tagName.toLowerCase() + [...el.classList].map((c) => "." + c).join("");
    const leaks = [];
    for (const [root, clone] of pairs) {
      const page = [root, ...root.querySelectorAll("*")];
      const clean = [clone, ...clone.querySelectorAll("*")];
      page.forEach((el, index) => {
        if (el.matches('input[type="hidden"]')) return; // never rendered
        // The pointer rests on the control a capture just clicked; the clean copy is not hovered.
        if (el.closest("a:hover, button:hover")) return;
        const a = getComputedStyle(el);
        const b = frame.contentWindow.getComputedStyle(clean[index]);
        const props = el instanceof SVGElement || el.tagName === "IMG"
          ? [...SHELL_PROPS, "width", "height"] : SHELL_PROPS;
        for (const prop of props) {
          const before = b.getPropertyValue(prop);
          const after = a.getPropertyValue(prop);
          // min-height auto and 0 are the same size; which one a box reports depends on its parent.
          const same = before === after || (prop === "min-height" && [before, after].every((v) => v === "auto" || v === "0px"));
          if (!same && leaks.length < limit)
            leaks.push({ root: label(root), element: label(el), prop, expected: before, actual: after });
        }
      });
    }
    return leaks;
  } finally {
    frame.remove();
  }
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
if (typeof module !== "undefined") module.exports = { inspectDOM, compareControls, shellStyleLeaks };
