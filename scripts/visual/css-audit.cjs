// Read-only CSS audit for fixture captures (PONTORA_CSS_AUDIT=1); see docs/design-system.md.

// Which of the given selectors match something on the page now. State pseudo-classes and
// pseudo-elements are stripped first, so a :hover or ::after rule counts when its element
// exists. A selector the browser cannot parse is reported as unknown, never as unused.
function cssCoverage(selectors) {
  const strip = (selector) =>
    selector
      .replace(/::?(before|after|placeholder|marker|selection|backdrop|file-selector-button|-webkit-[a-z-]+|-moz-[a-z-]+)\b/g, "")
      .replace(/:(hover|focus-visible|focus-within|focus|active|visited|checked|disabled|enabled|invalid|valid|target|placeholder-shown|user-invalid|open)\b/g, "")
      .replace(/:(not|has|is|where)\(\s*\)/g, "") // :not(:focus) and :has(:checked) emptied above
      .trim();
  const matched = [];
  const unknown = [];
  for (const selector of selectors) {
    try {
      if (document.querySelector(strip(selector) || "*")) matched.push(selector);
    } catch (error) {
      unknown.push(selector);
    }
  }
  return { matched, unknown };
}

// One hash of every element's computed style (with ::before/::after), in document order, so
// two captures of unchanged CSS compare equal element by element.
function styleSnapshot() {
  const hash = (text) => {
    let x = 2166136261;
    for (let i = 0; i < text.length; i++) {
      x ^= text.charCodeAt(i);
      x = Math.imul(x, 16777619);
    }
    return (x >>> 0).toString(36);
  };
  const path = (el) => {
    const parts = [];
    for (let e = el; e && e.nodeType === 1 && parts.length < 4; e = e.parentElement)
      parts.unshift(e.tagName.toLowerCase() + (e.classList.length ? "." + [...e.classList].slice(0, 2).join(".") : ""));
    return parts.join(">");
  };
  const props = [...getComputedStyle(document.body)].filter((name) => !name.startsWith("--")).sort();
  const pseudo = ["content", "display", "width", "height", "background-color", "color", "border-color"];
  return [...document.querySelectorAll("body *")].map((el) => {
    const style = getComputedStyle(el);
    const before = getComputedStyle(el, "::before");
    const after = getComputedStyle(el, "::after");
    const value =
      props.map((name) => style.getPropertyValue(name)).join("|") +
      "#" + pseudo.map((name) => before.getPropertyValue(name) + after.getPropertyValue(name)).join("|");
    return [path(el), hash(value)];
  });
}
