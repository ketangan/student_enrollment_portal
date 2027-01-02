// Opens and closes <dialog class="pt-dialog"> elements rendered by {% pt_dialog %}.
// Native showModal() provides the backdrop, Escape, focus containment and focus return.
// data-pt-dialog-validate="form-id" on the opener checks that form first, so a confirmation
// never hides the browser's message about an empty required field behind the modal.
if (document.currentScript?.dataset.ptDialogReopen) {
  document.getElementById(document.currentScript.dataset.ptDialogReopen)?.showModal();
}
document.addEventListener('click', function (event) {
  var opener = event.target.closest('[data-pt-dialog-open]');
  if (opener) {
    var form = document.getElementById(opener.getAttribute('data-pt-dialog-validate') || '');
    if (form && !form.reportValidity()) return;
    var dialog = document.getElementById(opener.getAttribute('data-pt-dialog-open'));
    if (dialog && !dialog.open) dialog.showModal();
    return;
  }
  var closer = event.target.closest('[data-pt-dialog-close]');
  var owner = closer && closer.closest('dialog');
  if (owner) owner.close();
});
