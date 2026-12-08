// Opens and closes <dialog class="pt-dialog"> elements rendered by {% pt_dialog %}.
// Native showModal() provides the backdrop, Escape, focus containment and focus return.
document.addEventListener('click', function (event) {
  var opener = event.target.closest('[data-pt-dialog-open]');
  if (opener) {
    var dialog = document.getElementById(opener.getAttribute('data-pt-dialog-open'));
    if (dialog && !dialog.open) dialog.showModal();
    return;
  }
  var closer = event.target.closest('[data-pt-dialog-close]');
  var owner = closer && closer.closest('dialog');
  if (owner) owner.close();
});
