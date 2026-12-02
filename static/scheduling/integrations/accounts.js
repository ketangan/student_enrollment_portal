/* Panels only control presentation; account writes retain their server forms. */
document.querySelectorAll('[data-square-toggle]').forEach((button) => {
  const panel = document.getElementById(button.getAttribute('aria-controls'));
  function setOpen(open) {
    panel.hidden = !open;
    button.setAttribute('aria-expanded', String(open));
    if (button.hasAttribute('data-square-label')) button.textContent = open ? 'Close' : 'Manage';
    if (open) panel.querySelector('input:not([type="hidden"])').focus();
    else button.focus();
  }
  button.addEventListener('click', () => setOpen(panel.hidden));
  panel.querySelectorAll('[data-square-close]').forEach((close) => {
    close.addEventListener('click', () => setOpen(false));
  });
});
