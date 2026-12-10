/* Calendar dialogs render the same protected forms used by the list workspace. */
(() => {
  "use strict";
  const dialog = document.getElementById("calendar-editor");
  if (!dialog) return;
  const content = document.getElementById("calendar-editor-body");
  const status = document.getElementById("calendar-editor-status");
  const closeButton = document.getElementById("calendar-editor-close");
  let busy = false, uncertain = false, sequence = 0, saved, activeChoices = [], selectedTime;
  const disabledBefore = new WeakMap();
  // A form's sticky save bar covers the bottom of the dialog. calendar.css reserves --save-bar-space as
  // scroll padding, so the browser scrolls keyboard focus clear of the bar (WCAG 2.4.11). It is measured,
  // because the bar differs between forms and wraps onto two rows on phones.
  const saveBarSpace = new ResizeObserver(([entry]) => {
    dialog.style.setProperty("--save-bar-space", `${Math.ceil(entry.target.getBoundingClientRect().height) + 12}px`);
  });
  function reserveSaveBar(fragment) {
    saveBarSpace.disconnect();
    dialog.style.setProperty("--save-bar-space", "auto");
    const bar = [...fragment.querySelectorAll(".session-editor-footer, .actions")]
      .filter(element => getComputedStyle(element).position === "sticky").pop();
    if (bar) saveBarSpace.observe(bar);
  }
  function close() {if (!busy) dialog.close();}
  closeButton.addEventListener("click", close);
  dialog.addEventListener("cancel", event => {if (busy) event.preventDefault();});
  dialog.addEventListener("close", () => {sequence++;});
  function controls() {
    closeButton.disabled = busy;
    content.querySelectorAll("button").forEach(button => {
      if (busy || uncertain) {
        if (!disabledBefore.has(button)) disabledBefore.set(button, Boolean(button.disabled));
        button.disabled = true;
      } else if (disabledBefore.has(button)) {
        button.disabled = disabledBefore.get(button); disabledBefore.delete(button);
      }
    });
    dialog.setAttribute("aria-busy", String(busy));
  }
  async function load(url, body, initialStart) {
    const current = ++sequence;
    busy = true;
    status.textContent = body ? "Saving..." : "Loading...";
    controls();
    try {
      const response = await fetch(url, {method: body ? "POST" : "GET", body, credentials: "same-origin",
        headers: {"X-Calendar-Editor": "1"}});
      if (current !== sequence || !dialog.open) return;
      if (response.redirected || response.status === 401 || response.status === 403) {
        uncertain = Boolean(body);
        status.textContent = "Your login or form permissions have changed. Reload the page and sign in again before saving.";
        return;
      }
      if (response.headers.get("Content-Type")?.includes("application/json")) {
        const result = await response.json();
        if (response.ok && result.saved === true) {
          busy = false;
          controls();
          dialog.close();
          saved(result);
          return;
        }
        if (response.status === 400 && result.error) {
          status.textContent = result.error;
          return;
        }
        throw new Error("Unconfirmed response");
      }
      const doc = new DOMParser().parseFromString(await response.text(), "text/html");
      const fragment = doc.querySelector("[data-calendar-editor]");
      if (!fragment || response.redirected || (!response.ok && response.status !== 400)) throw new Error("Unavailable editor");
      content.replaceChildren(fragment);
      reserveSaveBar(fragment);
      const workshop = fragment.querySelector('#session-workshop');
      if (workshop && activeChoices.length) {
        workshop.disabled = false;
        workshop.replaceChildren();
        for (const item of activeChoices) {
          const option = document.createElement('option'); option.value = item.createUrl; option.textContent = item.title;
          option.selected = url.split('?')[0] === item.createUrl.split('?')[0]; workshop.append(option);
        }
        workshop.addEventListener('change', () => loadChoice(workshop.value));
      }
      // Keep one accessible title in the dialog, rather than duplicate page headings.
      const heading = fragment.querySelector("h2");
      if (heading) {document.getElementById("calendar-editor-title").textContent = heading.textContent; heading.remove();}
      window.BookingEditFields?.mount(fragment);
      window.SessionFields?.mount(fragment);
      window.LessonFields?.mount(fragment);
      window.LessonSessionEditor?.mount(fragment, url);
      const sessionForm = fragment.querySelector('[data-session-preflight], [data-new-session]');
      if (sessionForm) window.BookingDatePicker?.mount(sessionForm);
      window.ReservationFields?.mount(fragment, url);
      window.PontoraPartyForm?.mount();
      const sessionField = fragment.querySelector('[data-calendar-session-url]');
      if (sessionField) {
        const select = sessionField.querySelector('select');
        select.addEventListener('change', () => {
          if (select.value && !busy) load(`${sessionField.dataset.calendarSessionUrl}?session=${encodeURIComponent(select.value)}`);
        });
      }
      fragment.querySelectorAll("[data-calendar-load]").forEach(link => link.addEventListener("click", event => {
        event.preventDefault(); if (!busy) load(link.href);
      }));
      if (initialStart) {
        const start = fragment.querySelector('[name="starts_at"]');
        if (start && !start.value) start.value = initialStart;
      }
      for (const form of fragment.querySelectorAll("form")) {
        const action = form.getAttribute("action") || url;
        form.action = action;
        window.SessionPreflight?.mount(form, action);
        form.addEventListener("submit", event => {
          event.preventDefault();
          if (form.dataset.readOnly === 'true') return;
          if (busy || uncertain || form.dataset.preflightBlocked === "true" || form.dataset.reservationBlocked === "true") return;
          const data = new FormData(form);
          if (event.submitter?.name) data.append(event.submitter.name, event.submitter.value);
          load(action, data);
        });
        form.querySelectorAll(".actions a").forEach(link => {
          if (link.getAttribute("data-calendar-load") === null) link.addEventListener("click", event => {event.preventDefault(); close();});
        });
        form.querySelectorAll("[data-calendar-close]").forEach(button => button.addEventListener("click", close));
      }
      status.textContent = fragment.querySelector("[data-session-review]") ? ""
        : fragment.querySelector("[data-booking-review]") ? "Review the revised price before confirming."
        : response.ok ? "" : "Please correct the highlighted fields.";
      const focus = fragment.querySelector(".errorlist") || (sessionForm || fragment.querySelector('[data-read-only="true"]') ? document.getElementById("calendar-editor-close") : fragment.querySelector("input:not([type=hidden]), select, textarea"));
      if (focus) {focus.tabIndex = focus.tabIndex < 0 ? -1 : focus.tabIndex; focus.focus({preventScroll:true});}
      dialog.scrollTop = 0;
      if (window.lucide) window.lucide.createIcons();
    } catch (_) {
      if (current !== sequence || !dialog.open) return;
      uncertain = Boolean(body);
      status.textContent = body ? "Could not confirm the save. Refresh the calendar before trying again."
        : "Could not open this form. Close it and try again.";
    } finally {
      if (current === sequence) {
        busy = false; controls();
        if (content.querySelector('[data-read-only="true"]')) closeButton.focus({preventScroll:true});
      }
    }
  }
  function loadChoice(url) {
    const target = url + (selectedTime ? `${url.includes('?') ? '&' : '?'}starts_at=${encodeURIComponent(selectedTime)}` : '');
    load(target, undefined, selectedTime);
  }
  window.BookingCalendarEditor = {
    open({url, title, choices, initialStart, onSaved}) {
      if (busy) return;
      saved = onSaved;
      activeChoices = choices || []; selectedTime = initialStart;
      uncertain = false;
      content.replaceChildren();
      controls();
      status.textContent = "";
      document.getElementById("calendar-editor-title").textContent = title;
      dialog.showModal();
      if (url) {load(url); return;}
      if (['New session', 'Add Reservation'].includes(title) && choices.length) {loadChoice(choices[0].createUrl); return;}
      if (choices.length === 1) {loadChoice(choices[0].createUrl); return;}
      if (initialStart) {
        const time = document.createElement("p"); time.className = "calendar-editor-time";
        time.textContent = new Intl.DateTimeFormat(undefined, {dateStyle:"medium", timeStyle:"short", timeZone:"UTC"})
          .format(new Date(`${initialStart}:00Z`));
        content.append(time);
      }
      const label = document.createElement("label"), select = document.createElement("select");
      label.className = "calendar-workshop-field";
      label.textContent = "Workshop";
      select.setAttribute("aria-label", "Workshop");
      const placeholder = document.createElement("option");
      placeholder.textContent = "Choose a workshop"; placeholder.value = "";
      select.append(placeholder);
      for (const item of choices) {
        const option = document.createElement("option");
        option.textContent = item.title; option.value = item.createUrl; select.append(option);
      }
      select.addEventListener("change", () => {
        if (select.value) {
          loadChoice(select.value);
        }
      });
      label.append(select); content.append(label); select.focus();
      if (!choices.length) status.textContent = "No workshops are available at this location.";
    }
  };
  // Non-calendar callers use the same dialog; calendar owns its own refresh callback.
  document.addEventListener('click', event => {
    const button = event.target.closest('button[data-session-editor-url]');
    if (!button || button.closest('#calendar-agenda')) return;
    window.BookingCalendarEditor.open({url: button.dataset.sessionEditorUrl,
      title: 'Session details', onSaved: () => location.reload()});
  });
})();
