// Keep the submitter enabled until its name and value have been serialized.
document.addEventListener("submit", event => {
  const form = event.target;
  if (!form.matches("form[method=post]") || !form.closest("[data-pt-submit-once]") || event.defaultPrevented) return;
  if (form.hasAttribute("aria-busy")) {
    event.preventDefault();
    return;
  }
  form.setAttribute("aria-busy", "true");
  form.addEventListener("formdata", () => {
    // form.elements includes submit buttons in a separate confirmation dialog.
    Array.from(form.elements).filter(el => el.matches("button:enabled")).forEach(button => {
      button.dataset.locked = "true";
      button.disabled = true;
    });
  }, {once: true});
});
window.addEventListener("pageshow", () => {
  document.querySelectorAll("form[aria-busy]").forEach(form => {
    if (form.closest("[data-pt-submit-once]")) form.removeAttribute("aria-busy");
  });
  document.querySelectorAll("button[data-locked]").forEach(button => {
    button.disabled = false;
    delete button.dataset.locked;
  });
});
