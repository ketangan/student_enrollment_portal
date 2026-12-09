// Copy button: <button data-pt-copy="source-id"><span data-pt-copy-label aria-live="polite">Copy</span></button>
// copies the source's value (input, textarea) or its text, then shows "Copied" (or "Copy failed" when the
// browser refuses clipboard access) for 1.5 seconds before restoring the original label.
document.addEventListener('click', function (event) {
  var button = event.target.closest('[data-pt-copy]');
  if (!button || !navigator.clipboard) return;
  var source = document.getElementById(button.getAttribute('data-pt-copy'));
  if (!source) return;
  var text = 'value' in source ? source.value : source.innerText;
  var label = button.querySelector('[data-pt-copy-label]') || button;
  function show(message) {
    var original = label.getAttribute('data-original') || label.textContent;
    label.setAttribute('data-original', original);
    label.textContent = message;
    window.setTimeout(function () { label.textContent = original; }, 1500);
  }
  navigator.clipboard.writeText(text).then(function () { show('Copied'); }, function () { show('Copy failed'); });
});
