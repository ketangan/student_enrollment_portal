// Tabs: <div class="pt-tabs" role="tablist"> holding <button class="pt-tab" role="tab" aria-controls="panel-id"
// aria-selected="true|false">; each panel (role="tabpanel") is shown or hidden with `hidden`. The server renders
// the selected tab, so the page works without this script. A click selects a tab; ArrowLeft/ArrowRight, Home and
// End move to and select another (only the selected tab is in the Tab order).
(function () {
  function tabsOf(tab) {
    return Array.prototype.slice.call(tab.closest('[role="tablist"]').querySelectorAll('[role="tab"][aria-controls]'));
  }
  function select(tab, focus) {
    tabsOf(tab).forEach(function (other) {
      var on = other === tab;
      other.setAttribute('aria-selected', on ? 'true' : 'false');
      other.tabIndex = on ? 0 : -1;
      var panel = document.getElementById(other.getAttribute('aria-controls'));
      if (panel) panel.hidden = !on;
    });
    if (focus) tab.focus();
  }
  document.addEventListener('click', function (event) {
    var tab = event.target.closest('[role="tab"][aria-controls]');
    if (tab && tab.closest('[role="tablist"]')) select(tab);
  });
  document.addEventListener('keydown', function (event) {
    var tab = event.target.closest && event.target.closest('[role="tab"][aria-controls]');
    if (!tab || !tab.closest('[role="tablist"]')) return;
    var tabs = tabsOf(tab), i = tabs.indexOf(tab);
    var next = {ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: tabs.length - 1}[event.key];
    if (next === undefined) return;
    event.preventDefault();
    select(tabs[(next + tabs.length) % tabs.length], true);
  });
})();
