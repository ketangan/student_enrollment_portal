// Show/hide disclosure: <button data-pt-toggle="target-id" aria-expanded="false" aria-controls="target-id">
// sets data-open on the target (CSS shows it) and keeps aria-expanded in step. Add data-pt-dismiss to the
// target for popovers (account menu, phone navigation): Escape or a click elsewhere closes them and
// Escape returns focus to the button. Never hover-only.
(function () {
  function triggerFor(target) {
    return document.querySelector('[data-pt-toggle="' + target.id + '"]');
  }

  function setOpen(target, open) {
    var trigger = triggerFor(target);
    if (open) target.setAttribute('data-open', ''); else target.removeAttribute('data-open');
    if (trigger) trigger.setAttribute('aria-expanded', open ? 'true' : 'false');
  }

  function closeDismissible(except) {
    document.querySelectorAll('[data-pt-dismiss][data-open]').forEach(function (target) {
      if (target !== except) setOpen(target, false);
    });
  }

  document.addEventListener('click', function (event) {
    var trigger = event.target.closest('[data-pt-toggle]');
    if (trigger) {
      var target = document.getElementById(trigger.getAttribute('data-pt-toggle'));
      if (!target) return;
      closeDismissible(target);
      setOpen(target, !target.hasAttribute('data-open'));
      return;
    }
    document.querySelectorAll('[data-pt-dismiss][data-open]').forEach(function (target) {
      if (!target.contains(event.target)) setOpen(target, false);
    });
  });

  document.addEventListener('keydown', function (event) {
    if (event.key !== 'Escape') return;
    document.querySelectorAll('[data-pt-dismiss][data-open]').forEach(function (target) {
      var trigger = triggerFor(target);
      setOpen(target, false);
      if (trigger && target.contains(document.activeElement)) trigger.focus();
    });
  });
}());
