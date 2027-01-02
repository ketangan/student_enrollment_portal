(() => {
  "use strict";
  const link = window.location.hash.slice(1);
  window.history.replaceState(null, "", window.location.pathname);
  const form = document.querySelector("form");
  form.elements.link.value = link;
  form.submit();
})();
