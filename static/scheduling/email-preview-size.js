/* Measure a resource-free copy; the displayed email keeps its opaque sandbox. */
(() => {
  'use strict';
  const tags = new Set(['BODY', 'P', 'BR', 'DIV', 'B', 'STRONG', 'I', 'EM', 'U', 'UL', 'OL', 'LI',
    'A', 'H1', 'H2', 'TABLE', 'TBODY', 'TR', 'TD']);
  const properties = new Set(['margin', 'padding', 'font-family', 'font-size', 'font-weight',
    'line-height', 'color', 'background', 'width', 'max-width', 'border', 'border-top',
    'border-bottom', 'border-radius', 'border-collapse', 'vertical-align', 'overflow-wrap',
    'text-decoration', 'display']);

  function copy(node) {
    if (node.nodeType === 3) return document.createTextNode(node.textContent);
    if (!tags.has(node.tagName)) return document.createTextNode('');
    const clone = document.createElement(node.tagName === 'BODY' ? 'div' : node.tagName.toLowerCase());
    for (const property of properties) {
      const value = node.style.getPropertyValue(property);
      if (value && !/url|expression|var\(|@|\\/i.test(value)) clone.style.setProperty(property, value);
    }
    for (const child of node.childNodes) clone.append(copy(child));
    return clone;
  }

  function fit(root = document) {
    root.querySelectorAll('[data-preview-fit]').forEach(frame => {
      const width = frame.clientWidth;
      if (!width || !frame.getClientRects().length) return;
      const host = document.createElement('div');
      host.setAttribute('aria-hidden', 'true');
      host.inert = true;
      host.style.cssText = `all:initial;position:fixed;visibility:hidden;pointer-events:none;left:0;top:0;width:${width}px;`;
      const shadow = host.attachShadow({mode:'closed'});
      const body = copy(new DOMParser().parseFromString(frame.srcdoc, 'text/html').body);
      // Match a document's root formatting context, including paragraph margins.
      const container = document.createElement('div');
      container.style.cssText = 'display:flow-root;font-family:serif;font-size:16px;line-height:normal;color:black;';
      container.append(body);
      shadow.append(container);
      document.body.append(host);
      try {
        frame.style.height = `${Math.ceil(container.getBoundingClientRect().height) + 2}px`;
      } finally {
        host.remove();
      }
    });
  }
  window.PontoraEmailPreviewSize = {fit};
  let pending = false;
  window.addEventListener('resize', () => {
    if (pending) return;
    pending = true;
    requestAnimationFrame(() => {pending = false; fit();});
  });
  fit();
})();
