(() => {
  const frames = Array.from(document.querySelectorAll('[data-demo-frame]'));
  function contentHeight(frame) {
    try {
      return frame.contentDocument?.body?.getBoundingClientRect().height;
    } catch (_) {
      return null;
    }
  }
  frames.forEach((frame) => {
    let observer;
    frame.addEventListener('load', () => {
      observer?.disconnect();
      const height = contentHeight(frame);
      if (!height) return;
      const resize = () => {
        const height = contentHeight(frame);
        if (height > 0) frame.style.height = `${Math.ceil(height)}px`;
      };
      resize();
      if (window.ResizeObserver) {
        observer = new ResizeObserver(resize);
        observer.observe(frame.contentDocument.body);
      }
    });
  });
  window.addEventListener('message', (event) => {
    const frame = frames.find((item) => item.contentWindow === event.source);
    if (!frame || !frame.getAttribute('src')) return;
    if (event.origin !== new URL(frame.src, window.location.href).origin) return;
    const {type, height} = event.data || {};
    if (type !== 'iframeResize' || !Number.isFinite(height) || height <= 0 || height > 30000) return;
    frame.style.height = `${Math.ceil(contentHeight(frame) || height)}px`;
  });
  const dialog = document.getElementById('registration-dialog');
  const open = document.getElementById('open-registration');
  if (dialog && open) {
    open.addEventListener('click', () => {
      const frame = dialog.querySelector('[data-demo-frame]');
      if (!frame.getAttribute('src')) frame.src = frame.dataset.src;
      dialog.showModal();
    });
  }
})();
