/* Shared booking calendar. All business data and permitted links come from Django. */
(() => {
  "use strict";
  const root = document.getElementById("booking-calendar");
  if (!root) return;
  const config = JSON.parse(document.getElementById("calendar-config").textContent);
  const labels = {offerings: 'Workshops', session: 'Session', reservation: 'Reservation',
    lesson: 'Lesson', class: 'Class', program_session: 'Program session', ...(config.labels || {})};
  const params = new URLSearchParams(location.search);
  const focusedSession = params.get('focus');
  let focusedSessionShown = false;
  const error = document.getElementById("calendar-error");
  if (typeof EventCalendar === 'undefined') {
    error.hidden = false;
    error.querySelector('span').textContent = 'Could not display the calendar. Reload the page or use List.';
    return;
  }
  const count = document.getElementById("calendar-count");
  const sessionTooltip = document.getElementById('calendar-session-tooltip');
  let tooltipOwner;
  function hideSessionTooltip() {
    if (!sessionTooltip) return;
    sessionTooltip.hidden = true;
    tooltipOwner?.removeAttribute('aria-describedby'); tooltipOwner = undefined;
  }
  function showSessionTooltip(el, text) {
    if (!sessionTooltip) return;
    hideSessionTooltip(); tooltipOwner = el;
    sessionTooltip.textContent = text; sessionTooltip.hidden = false;
    el.setAttribute('aria-describedby', sessionTooltip.id);
    const bounds = el.getBoundingClientRect(), tip = sessionTooltip.getBoundingClientRect();
    sessionTooltip.style.setProperty('--tip-x', `${Math.max(8, Math.min(bounds.left, window.innerWidth - tip.width - 8))}px`);
    sessionTooltip.style.setProperty('--tip-y', `${Math.max(8, bounds.top >= tip.height + 8 ? bounds.top - tip.height : Math.min(bounds.bottom, window.innerHeight - tip.height - 8))}px`);
  }
  if (sessionTooltip) {
    sessionTooltip.addEventListener('mouseleave', hideSessionTooltip);
    document.addEventListener('keydown', event => {if (event.key === 'Escape') hideSessionTooltip();});
    window.addEventListener('scroll', event => {
      if (sessionTooltip.contains(event.target)) return;
      // Keyboard focus can scroll a session into view after its focus event.
      if (tooltipOwner && document.activeElement === tooltipOwner) {
        showSessionTooltip(tooltipOwner, sessionTooltip.textContent);
      } else hideSessionTooltip();
    }, true);
    window.addEventListener('resize', hideSessionTooltip);
  }
  const hideEmpty = document.getElementById("calendar-hide-empty");
  const highlightOpen = document.getElementById('calendar-highlight-open');
  highlightOpen?.addEventListener('change', () => {
    root.classList.toggle('highlight-open-spots', highlightOpen.checked);
  });
  const dialog = document.getElementById("calendar-detail");
  const detailBody = document.getElementById("calendar-detail-body");
  const detailBadges = document.getElementById("calendar-detail-badges");
  const printButton = document.getElementById("calendar-detail-print");
  const selected = new Set(config.offerings.map(item => item.id));
  const formats = new Set(params.has('formats') ? params.get('formats').split(',') : ['Lesson', 'Trial lesson', 'Class']);
  let program = params.get('program') || '';
  let range = ["day", "week", "month"].includes(params.get("range")) ? params.get("range") : "week";
  let presentation = config.listView && params.get('view') === 'list' ? 'list' : 'calendar';
  const requestedDate = params.get("date") || "";
  const parsedDate = /^\d{4}-\d{2}-\d{2}$/.test(requestedDate) ? new Date(`${requestedDate}T00:00:00Z`) : new Date(NaN);
  let anchorDate = Number.isFinite(parsedDate.getTime()) && parsedDate.toISOString().slice(0,10) === requestedDate
    && requestedDate >= "1900-01-01" && requestedDate <= "2200-12-31" ? requestedDate : config.today;
  let pendingNavigation = false;
  let requestNumber = 0, detailNumber = 0, controller;
  let initialEvents = config.events;
  let eventCache, pendingEvents;
  const cacheKey = () => JSON.stringify([config.location, [...selected].sort(), !!hideEmpty?.checked]);
  if (config.listView && initialEvents && config.initialWindow) {
    eventCache = {events: initialEvents, start: config.initialWindow[0], end: config.initialWindow[1],
      key: cacheKey(), loadedAt: Date.now()};
    initialEvents = undefined;
  }
  function invalidateEvents() {
    initialEvents = undefined; eventCache = undefined; pendingEvents = undefined;
    ++requestNumber;
    controller?.abort();
  }
  const wallTime = value => value.length === 10 ? value + 'T00:00:00' : value.slice(0, 19);
  const windowEvents = (events, start, end) => events.filter(event =>
    wallTime(event.start) < end + 'T00:00:00' && wallTime(event.end) > start + 'T00:00:00');
  const node = (tag, text, className) => {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    if (className) el.className = className;
    return el;
  };
  const agenda = document.getElementById('calendar-agenda');
  const agendaRows = document.getElementById('calendar-agenda-rows');
  let agendaEvents = [], agendaPage = Math.max(1, Number.parseInt(params.get('page'), 10) || 1), agendaIdentity;
  function renderAgenda(events) {
    if (!agendaRows) return;
    if (events) {
      const identity = JSON.stringify(events.map(event => event.id));
      if (agendaIdentity !== undefined && identity !== agendaIdentity) agendaPage = 1;
      agendaIdentity = identity; agendaEvents = events;
    }
    const pageSize = config.listPageSize || 50;
    const pages = Math.max(1, Math.ceil(agendaEvents.length / pageSize));
    agendaPage = Math.max(1, Math.min(agendaPage, pages));
    syncUrl();
    const rows = agendaEvents.slice((agendaPage - 1) * pageSize, agendaPage * pageSize);
    // HTML is rendered by the same autoescaped Django row template as the fallback list.
    agendaRows.innerHTML = rows.map(event => event.extendedProps.agendaHtml).join('');
    if (!rows.length) {
      const row = node('tr'), cell = node('td', 'No upcoming lessons or classes match this schedule.');
      cell.colSpan = 5; row.append(cell); agendaRows.replaceChildren(row);
    }
    agendaRows.querySelectorAll('a[href], button[data-session-editor-url]').forEach(link => {
      if (link.getAttribute('href')) link.href = detailLink(link.getAttribute('href'));
      const item = rows.find(event => String(event.id) === link.closest('tr')?.dataset.calendarEventId);
      if (item?.extendedProps.editorUrl) link.addEventListener('click', event => {
        event.preventDefault(); openDetail(item);
      });
    });
    document.getElementById('calendar-agenda-pages').hidden = pages === 1;
    document.getElementById('calendar-agenda-page-label').textContent = `Page ${agendaPage} of ${pages}`;
    document.querySelectorAll('[data-agenda-page]').forEach(link => {
      link.hidden = link.dataset.agendaPage === 'previous' ? agendaPage === 1 : agendaPage === pages;
      const target = new URL(location.href);
      target.searchParams.set('page', agendaPage + (link.dataset.agendaPage === 'previous' ? -1 : 1));
      link.href = target.pathname + target.search;
    });
  }
  document.querySelectorAll('[data-agenda-page]').forEach(link => link.addEventListener('click', event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button > 0) return;
    event.preventDefault(); agendaPage += link.dataset.agendaPage === 'previous' ? -1 : 1; renderAgenda();
    agenda.querySelector('[role="region"]').focus();
  }));
  const resourceDay = () => !config.location && config.resourceDay !== false;
  const viewName = () => range === "month" ? "dayGridMonth" : range === "week" ? "timeGridWeek" : resourceDay() ? "resourceTimelineDay" : "timeGridDay";
  const money = (amount, currency) => new Intl.NumberFormat(undefined, {style:"currency", currency}).format(amount / 100);
  function detailLink(path) {
    const current = new URL(location.href), url = new URL(path, location.origin);
    url.searchParams.set(config.returnParameter || "calendar", current.pathname + current.search);
    return url.pathname + url.search + url.hash;
  }
  function updateSummary(summary={unpaid:0,balance:0,empty:0}) {
    for (const [id, key] of [['calendar-unpaid', 'unpaid'], ['calendar-balances', 'balance'], ['calendar-empty', 'empty']]) {
      const element = document.getElementById(id);
      if (element) element.textContent = summary[key];
    }
  }
  function syncUrl() {
    const url = new URL(location.href);
    url.searchParams.set("range", range);
    url.searchParams.set("date", anchorDate);
    if (config.listView) url.searchParams.set('view', presentation);
    if (config.listView) {
      if (presentation === 'list' && agendaPage > 1) url.searchParams.set('page', agendaPage);
      else url.searchParams.delete('page');
    }
    history.replaceState(null, "", url);
    const form = document.getElementById(config.filterFormId || "dashboard-location-filter");
    if (form) for (const key of ["view", "range", "date"]) {
      let input = form.querySelector(`input[name="${key}"]`);
      if (!input) { input = node("input"); input.type = "hidden"; input.name = key; form.append(input); }
      input.value = key === "view" ? presentation : url.searchParams.get(key);
    }
    document.querySelectorAll('[data-calendar-list]').forEach(link => {
      const target = new URL(url); target.searchParams.set('view', 'list'); link.href = target.pathname + target.search;
    });
    if (config.listView) document.querySelectorAll('[data-calendar-view]').forEach(link => {
      const target = new URL(url); target.searchParams.set('view', link.dataset.calendarView);
      link.href = target.pathname + target.search;
      if (link.dataset.calendarView === presentation) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    });
  }
  function openDay(date) {range="day"; anchorDate=typeof date === "string" ? date.slice(0,10) : date.toISOString().slice(0,10); setRange();}
  function displayEvents(events) {
    if (config.compactCalendar) events = events.filter(event =>
      (!program || event.extendedProps.programId === program) &&
      (!['Lesson', 'Trial lesson', 'Class'].includes(event.extendedProps.kind) || formats.has(event.extendedProps.kind)));
    if (config.groupSimultaneous === false || config.location || range !== "week") return events;
    const groups = new Map();
    for (const event of events) {
      const key = `${event.start}/${event.end}`;
      if (!groups.has(key)) groups.set(key,[]);
      groups.get(key).push(event);
    }
    return [...groups.values()].flatMap(group => {
      if (group.length < 3) return group;
      const locations = [...new Set(group.map(event => event.extendedProps.location))];
      return [{...group[0],id:`group-${group[0].id}`,title:`${group.length} sessions`,
        extendedProps:{kind:"group",size:group.length,location:locations.length === 1 ? locations[0] : `${locations.length} locations`,published:true,
          bookings:group.reduce((sum,event)=>sum+(event.extendedProps.bookings || 0),0),
          seats:group.reduce((sum,event)=>sum+event.extendedProps.seats,0),
          capacity:group.reduce((sum,event)=>sum+event.extendedProps.capacity,0)}}];
    });
  }
  async function openDetail(event) {
    if (!event.extendedProps.editorUrl && ((range === "month" && presentation !== 'list') || event.extendedProps.kind === "group")) {openDay(event.start); return;}
    if (event.extendedProps.editorUrl) {
      window.BookingCalendarEditor.open({url:event.extendedProps.editorUrl, title:'Edit session', onSaved:savedInCalendar});
      return;
    }
    if (event.extendedProps.url && !event.extendedProps.detailUrl) {location.assign(detailLink(event.extendedProps.url)); return;}
    const current = ++detailNumber;
    printButton.disabled = true;
    document.getElementById('calendar-session-menu')?.replaceChildren();
    detailBadges.replaceChildren();
    document.getElementById("calendar-detail-title").textContent = event.title;
    detailBody.replaceChildren(node("p", `Loading ${labels.session.toLowerCase()}...`));
    if (!dialog.open) dialog.showModal();
    try {
      const response = await fetch(event.extendedProps.detailUrl, {headers:{Accept:"application/json"}});
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (current !== detailNumber || !dialog.open) return;
      document.getElementById("calendar-detail-title").textContent = data.title;
      detailBadges.replaceChildren(node("span",data.category,"calendar-detail-badge"));
      detailBadges.append(node("span",data.availability,"calendar-detail-badge"));
      function detailLine(iconName, text) {
        const line = node('p', undefined, 'calendar-detail-line'), icon = node('i');
        icon.setAttribute('data-lucide', iconName); icon.setAttribute('aria-hidden', 'true');
        line.append(icon, node('span', text)); return line;
      }
      detailBody.replaceChildren(detailLine('calendar', data.time), detailLine('map-pin', [data.location,data.room].filter(Boolean).join(" · ")));
      if (data.teacher) detailBody.append(detailLine('user', `Teacher: ${data.teacher}`));
      if (data.edit_url || data.booking_url || data.booking_unavailable) {
        const actions = node("div", undefined, "actions calendar-session-actions");
        if (data.booking_url || data.booking_unavailable) {
          const book = node('button', undefined, 'button primary calendar-primary-booking'); book.type = 'button';
          const plus = node('i'); plus.setAttribute('data-lucide', 'plus'); plus.setAttribute('aria-hidden', 'true');
          book.append(plus, node('span', 'Add booking'));
          book.disabled = !data.booking_url || data.summary.open <= 0;
          book.addEventListener('click', () => editInCalendar(data.booking_url, 'Add Reservation'));
          actions.append(book);
        }
        if (data.edit_url) {
          const edit = node("button", undefined, "button"); edit.type = "button";
          edit.setAttribute('aria-label', 'Edit session');
          const icon = node("i"); icon.setAttribute("data-lucide", "pencil"); icon.setAttribute("aria-hidden", "true");
          edit.append(icon, node("span", "Edit"));
          edit.addEventListener("click", () => editInCalendar(data.edit_url, "Edit session"));
          actions.append(edit);
        }
        detailBody.append(actions);
        if (data.cancel_session_url) {
          const cancel = node("button", undefined, "button"); cancel.type = "button";
          const cancelIcon = node("i"); cancelIcon.setAttribute("data-lucide", "trash-2"); cancelIcon.setAttribute("aria-hidden", "true");
          cancel.append(cancelIcon, node("span", "Cancel session"));
          cancel.addEventListener("click", () => editInCalendar(data.cancel_session_url, "Cancel session"));
          (document.getElementById('calendar-session-menu') || actions).append(cancel);
        }
      }
      const summary = data.summary;
      if (data.booking_unavailable) detailBody.append(node('p', data.booking_unavailable, 'muted'));
      if (summary.open <= 0 && data.booking_url) detailBody.append(node("p", "This session is full. No places are available.", "notice warning"));
      const metrics = node("div",undefined,"calendar-detail-metrics");
      function metric(label,value,caption) {
        const item=node("div",undefined,"calendar-detail-metric");
        item.append(node("span",label),node("strong",value),node("small",caption));metrics.append(item);return item;
      }
      const booked=metric("Seats",`${summary.booked} of ${summary.capacity}`,`${summary.open} seats open`);
      const progress=node("progress"); progress.max=Math.max(1,summary.capacity);progress.value=summary.booked;
      progress.setAttribute("aria-label","Booked seats");booked.append(progress);
      const showPayments = data.show_payments !== false;
      if (showPayments) {
        const payments = metric("Payments",summary.payments.length ? summary.payments.map(p=>money(p.received,p.order__currency)).join(" + ") : "—",
          summary.payments.length ? `of ${summary.payments.map(p=>money(p.expected,p.order__currency)).join(" + ")} expected` : "No payments");
        if (summary.needs_action) payments.append(node('small', `${summary.needs_action} require payment review`, 'calendar-payment-review'));
        if (summary.payment_amounts_unavailable) {
          payments.replaceChildren(node('span', 'Payments'), node('strong', 'Payment amounts unavailable'),
            node('small', 'Includes imported bookings; see each reservation for its source payment status.'));
        }
      }
      detailBody.append(metrics,node("h3",`${summary.reservation_count} reservation${summary.reservation_count === 1 ? "" : "s"}`));
      if (data.reservations.length) {
        const wrap = node("div", undefined, showPayments ? "calendar-roster" : "calendar-roster calendar-roster-scheduling"), table = node("table"), head = node("tr");
        for (const label of ["Customer", "Seats", ...(showPayments ? ["Payment"] : []), ""]) head.append(node("th", label));
        const thead = node("thead"), body = node("tbody"); thead.append(head); table.append(thead,body);
        for (const row of data.reservations) {
          const tr = node("tr");
          const customer=node("td"), identity=node("div",undefined,"calendar-customer");
          const initials = row.name.trim().split(/\s+/).slice(0,2).map(word => word[0]).join('').toUpperCase();
          const name = node('div'); name.append(node('strong',row.name),node('small',`${row.quantity} ${row.quantity === 1 ? "seat" : "seats"}`));
          identity.append(node("span", initials, "calendar-avatar"),name);customer.append(identity);tr.append(customer,node("td",`${row.quantity} ${row.quantity === 1 ? "seat" : "seats"}`));
          if (showPayments) {
            const due = Math.max(0,row.total-row.received);
            const payment=node("td"), status=node("span",due ? `${money(due,row.currency)} due` : row.payment_status,`calendar-payment-status ${row.payment_status === "Paid" ? "paid" : "pending"}`);
            payment.append(status); tr.append(payment);
          }
          const cell = node("td"), actions = node("div", undefined, "calendar-row-actions"), link = node("a", undefined, "button icon-button"); link.href = detailLink(row.url);link.setAttribute("aria-label",`View reservation for ${row.name}`); link.title = "View reservation";
          const viewIcon = node("i"); viewIcon.setAttribute("data-lucide", "eye"); viewIcon.setAttribute("aria-hidden", "true"); link.append(viewIcon); actions.append(link);
          cell.append(actions); tr.append(cell);
          if (row.edit_url || row.edit_unavailable) {
            const edit = node("button", undefined, "button icon-button"); edit.type = "button"; edit.title = "Edit booking";
            edit.setAttribute("aria-label", `Edit booking for ${row.name}`);
            const icon = node("i"); icon.setAttribute("data-lucide", "pencil"); icon.setAttribute("aria-hidden", "true");
            edit.append(icon);
            if (row.edit_url) {
              edit.addEventListener("click", () => editInCalendar(row.edit_url, "Edit booking"));
            } else {
              edit.disabled = true; edit.title = row.edit_unavailable;
              customer.append(node("small", row.edit_unavailable, "calendar-edit-unavailable"));
            }
            actions.append(edit);
          }
          if (row.cancel_url) {
            const cancel = node("button", undefined, "button icon-button"); cancel.type = "button";
            cancel.setAttribute("aria-label", `Cancel reservation for ${row.name}`); cancel.title = "Cancel reservation";
            const icon = node("i"); icon.setAttribute("data-lucide", "trash-2"); icon.setAttribute("aria-hidden", "true"); cancel.append(icon);
            cancel.addEventListener("click", () => editInCalendar(row.cancel_url, "Cancel reservation")); actions.append(cancel);
          }
          ["Customer", "Participants", ...(showPayments ? ["Payment"] : []), ""].forEach((label, index) => tr.children[index].setAttribute("data-label", label));
          body.append(tr);
        }
        wrap.append(table); detailBody.append(wrap);
      } else detailBody.append(node("p","No active reservations."));
      if ((data.booking_url || data.booking_unavailable) && summary.open > 0) {
        const book = node("button", `+ ${summary.open} ${summary.open === 1 ? 'seat' : 'seats'} open — add a booking`, "calendar-add-reservation");
        book.type = "button";
        book.disabled = !data.booking_url;
        book.addEventListener("click", () => editInCalendar(data.booking_url, "Add Reservation"));
        detailBody.append(book);
      }
      if (data.truncated) detailBody.append(node("p","Showing the first 500 reservations."));
      printButton.disabled = false;
      if (window.lucide) window.lucide.createIcons();
    } catch (_) {
      if (current === detailNumber && dialog.open) {
        const retry = node("button", "Retry"); retry.type="button"; retry.addEventListener("click", () => openDetail(event));
        detailBody.replaceChildren(node("p","Could not load this session. Please try again."),retry);
      }
    }
  }
  document.getElementById("calendar-detail-close")?.addEventListener("click", () => dialog.close());
  printButton?.addEventListener("click", () => {if (dialog.open && !printButton.disabled) window.print();});
  dialog?.addEventListener("close", () => {detailNumber++;});
  const touchLayout = window.matchMedia?.('(max-width: 767px), (pointer: coarse)');
  const compactSlots = () => config.compactSlots && !touchLayout?.matches;
  const slotHeight = () => compactSlots() ? (config.slotHeight || (config.compactDensity ? 22 : 24)) : Math.max(48, config.slotHeight || 0);
  let outsideDisplayHours = false;
  const calendarHeight = () => config.scrollOutsideHoursOnly && range !== 'month' && !outsideDisplayHours
    ? 'auto' : config.compactDensity ? '612px' : '680px';
  function updateDisplayHeight(events) {
    if (!config.scrollOutsideHoursOnly) return;
    const minutes = value => {const [h, m, s = 0] = value.split(':').map(Number); return h * 60 + m + s / 60;};
    const first = minutes(config.slotMinTime), last = minutes(config.slotMaxTime);
    // School feeds already carry location wall times, independent of the browser zone.
    outsideDisplayHours = events.some(event => {
      if (event.allDay || !event.start || !event.end) return false;
      const start = String(event.start), end = String(event.end);
      return start.slice(0, 10) !== end.slice(0, 10)
        || minutes(start.slice(11, 19)) < first || minutes(end.slice(11, 19)) > last;
    });
    queueMicrotask(() => {
      const height = calendarHeight();
      if (calendar.getOption('height') !== height) calendar.setOption('height', height);
    });
  }
  const compactEvent = event => compactSlots() && range !== 'month' && event.extendedProps.url
    && new Date(event.end) - new Date(event.start) <= 30 * 60 * 1000;
  const calendar = EventCalendar.create(root, {
    view:viewName(), date:anchorDate,
    firstDay:config.firstDay || 0,
    timeZone:"UTC", headerToolbar:false, height:calendarHeight(), allDaySlot:false, nowIndicator:false, dayMaxEvents:true, slotEventOverlap:false,
    editable:false, selectable:false, eventStartEditable:false, eventDurationEditable:false,
    scrollTime:"09:00:00", slotMinTime:config.slotMinTime || "09:00:00", slotMaxTime:config.slotMaxTime || "19:00:00", flexibleSlotTimeLimits:true,
    slotDuration:config.slotDuration || "01:00:00", snapDuration:"00:30:00", slotHeight:slotHeight(), slotLabelInterval:"01:00:00",
    slotWidth:Math.max(88,Math.floor((root.clientWidth-180)/10)), resources:config.resources,
    // Week days fill the width but never shrink below a readable column (calendar.css sets the
    // minimum per screen size). Below it the grid scrolls inside the calendar, where the time labels
    // and day headings stay pinned. A tablet in portrait still fits all seven days.
    views:{timeGridWeek:{columnWidth:"minmax(var(--calendar-day-min-width, 86px), 1fr)"}},
    datesSet(info) {
      if (pendingNavigation) {anchorDate=info.view.currentStart.toISOString().slice(0,10);pendingNavigation=false;}
      document.getElementById("calendar-range").textContent = info.view.title;
      queueMicrotask(syncUrl);
    },
    eventSources:[{events:(info, success) => {
      const deliver = events => {renderAgenda(events); updateDisplayHeight(events); success(events);};
      // Use only the callback contract: returning a promise also delivers its result.
      void (async () => {
        const current = ++requestNumber;
        error.hidden = true; count.textContent = "Loading..."; updateSummary({unpaid:"...",balance:"...",empty:"..."});
        const start = info.startStr.slice(0,10), end = info.endStr.slice(0,10), key = cacheKey();
        if (config.listView && eventCache?.key === key && Date.now() - eventCache.loadedAt < 30000
            && eventCache.start <= start && eventCache.end >= end) {
          if (pendingEvents) {controller?.abort(); pendingEvents = undefined;}
          const visible = displayEvents(windowEvents(eventCache.events, start, end));
          deliver(visible); count.textContent = `${visible.length} events`; return;
        }
        const cached = initialEvents;
        initialEvents = undefined;
        if (cached && config.initialWindow?.[0] <= start && config.initialWindow?.[1] >= end) {
          const visible = displayEvents(windowEvents(cached, start, end)); deliver(visible); count.textContent = `${visible.length} events`; return;
        }
        if (config.filterOfferings !== false && !selected.size) {deliver([]); updateSummary(); count.textContent=`No ${labels.offerings.toLowerCase()} selected`; return;}
        const url = new URL(config.eventsUrl, location.origin);
        url.searchParams.set("start",info.startStr.slice(0,10)); url.searchParams.set("end",info.endStr.slice(0,10));
        url.searchParams.set("location",config.location);
        url.searchParams.set("date",anchorDate); url.searchParams.set("range",range);
        if (selected.size !== config.offerings.length) for (const id of selected) url.searchParams.append("offering",id);
        if (hideEmpty?.checked) url.searchParams.set("hide_empty","1");
        try {
          const requestKey = JSON.stringify([key, start, end]);
          if (!config.listView || pendingEvents?.key !== requestKey) {
            controller?.abort(); controller = new AbortController();
            const promise = fetch(url,{signal:controller.signal,headers:{Accept:"application/json"}}).then(async response => {
              const data = await response.json();
              if (!response.ok) throw new Error(data.error || "Could not load the calendar.");
              return data;
            });
            pendingEvents = {key: requestKey, promise};
          }
          const data = await pendingEvents.promise;
          if (current !== requestNumber) return;
          pendingEvents = undefined;
          if (config.listView) eventCache = {events:data.events, start, end, key, loadedAt:Date.now()};
          const visible = displayEvents(data.events); deliver(visible); count.textContent = `${visible.length} events`;
          updateSummary(data.summary);
        } catch (failure) {
          if (current !== requestNumber || failure.name === "AbortError") return;
          pendingEvents = undefined;
          deliver([]); updateSummary({unpaid:"?",balance:"?",empty:"?"}); count.textContent=""; error.hidden=false;
          error.querySelector("span").textContent = failure.message === "Failed to fetch" ? "Could not load the calendar. Check your connection." : "Could not load the calendar. Please try again or select a shorter date range.";
        }
      })();
    }}],
    eventClassNames({event}) {
      const p=event.extendedProps;
      if (p.kind === 'selection') return ['calendar-pending-slot'];
      if (config.compactCalendar && p.url) return [
        /cancel/i.test([p.status, p.occupancyLabel].join(' ')) ? 'session-cancelled' : p.kind === 'Trial lesson' ? 'session-trial' : p.kind === 'Class' ? 'session-group' : 'session-private',
        ...(p.occupancyState ? ['occupancy-' + p.occupancyState, p.openSpots ? 'has-open-spots' : 'no-open-spots'] : [])];
      if (p.url) return [p.kind === 'Trial lesson' ? 'event-trial' : p.kind === 'Program session' ? 'event-camp' : p.kind === 'Class' ? 'event-party' : 'event-partial', ...(compactEvent(event) ? ['event-compact'] : [])];
      return [p.kind==="party" ? "event-party" : p.camp ? "event-camp" : p.seats===0 ? "event-empty" : p.seats>=p.capacity/2 ? "event-full" : "event-partial"];
    },
    eventContent({event,timeText}) {
      const p=event.extendedProps;
      if (p.kind === 'selection') return {domNodes:[node('strong',timeText)]};
      if (config.compactCalendar && p.url) {
        const format = p.kind === 'Trial lesson' ? 'Trial' : p.kind === 'Class' ? 'Group' : 'Private';
        if (p.occupancyState) {
          const head = node('div', undefined, 'session-card-heading');
          const iconName = format === 'Group' ? 'Users' : format === 'Trial' ? 'Sparkles' : 'User';
          const icon = window.lucide?.createElement ? window.lucide.createElement(window.lucide[iconName]) : node('i');
          icon.setAttribute('aria-hidden', 'true');
          const title = p.occupancyState === 'empty' && format !== 'Group'
            ? [format, p.program, 'slot'].filter(Boolean).join(' ') : p.person || event.title;
          head.append(icon, node('strong', title, 'calendar-event-title'));
          head.append(node('span', p.occupancyLabel, 'session-occupancy-badge'));
          if (range === 'month') return {domNodes:[head]};
          const detail = node('span', [timeText, p.program, p.teacher, p.room, p.status === 'Draft' ? 'Draft' : ''].filter(Boolean).join(' · '), 'calendar-event-meta');
          const short = !touchLayout?.matches && event.start && event.end && event.end - event.start < 45 * 60000;
          const nodes = short ? [head] : [head, detail];
          if (format === 'Group' && p.occupancyState === 'partial') {
            const progress = node('span', undefined, 'session-capacity-track');
            progress.setAttribute('aria-hidden', 'true');
            const fill = node('span'); fill.style.setProperty('--fill', `${p.occupancyPercent}%`);
            progress.append(fill); nodes.push(progress);
          }
          return {domNodes:nodes};
        }
        if (range === 'month' || compactEvent(event)) return {domNodes:[node('strong', [timeText, p.person || event.title].filter(Boolean).join(' · '), 'calendar-event-title')]};
        const head = node('div', undefined, 'session-event-heading');
        head.append(node('strong', timeText), node('span', [p.program, format].filter(Boolean).join(' · ')));
        return {domNodes:[head, node('strong', p.person || event.title, 'calendar-event-title'),
          node('span', [p.teacher, p.room, p.occupancy, p.status === 'Draft' ? 'Draft' : '', /cancel/i.test(p.status || '') ? p.status : ''].filter(Boolean).join(' · '), 'calendar-event-meta')]};
      }
      if (p.url) {
        const kind = {Lesson: labels.lesson, 'Trial lesson': labels.trial || 'Trial lesson', Class: labels.class, 'Program session': labels.program_session}[p.kind] || p.kind;
        return {domNodes: [node('strong', (p.kind === 'Trial lesson' ? kind + ' · ' : '') + (compactEvent(event) && p.occupancy ? p.occupancy + ' · ' : '') + (p.person || event.title), 'calendar-event-title'),
          node('span', [timeText, p.teacher || kind, p.occupancy, p.status === 'Draft' ? 'Draft' : ''].filter(Boolean).join(' · '), 'calendar-event-meta')]};
      }
      const bookings = `${p.bookings || 0} booking${p.bookings === 1 ? "" : "s"}`;
      if (range === "week") {
        const size=p.kind === "group" ? p.size : 1;
        return {domNodes:[
          node("strong",`${bookings} · ${p.kind === "group" ? `${size} sessions` : event.title}`,"calendar-event-title"),
          node("span",p.location,"calendar-event-location"),
          node("span",timeText,"calendar-event-meta"),
          node("span",`${p.seats}/${p.capacity} participants${p.published ? "" : " · Draft"}`,"calendar-event-meta")
        ]};
      }
      const title=node("strong",`${bookings} · ${config.location || range === "day" ? event.title : p.location}`,"calendar-event-title");
      const detail=node("span",`${timeText} · ${p.seats}/${p.capacity} participants${p.published ? "" : " · Draft"}`,"calendar-event-meta");
      return {domNodes:[title,detail]};
    },
    eventClick:({event}) => {hideSessionTooltip(); if (event.extendedProps.kind !== 'selection') return openDetail(event);},
    eventDidMount({el,event}) {
      if (event.extendedProps.kind === 'selection') return;
      const p = event.extendedProps;
      el.tabIndex=0; el.setAttribute("role", p.url && !p.detailUrl && !p.editorUrl ? "link" : "button");
      if (String(event.id) === focusedSession) {
        el.classList.add('calendar-session-highlight');
        if (!focusedSessionShown) {
          focusedSessionShown = true;
          requestAnimationFrame(() => {el.scrollIntoView({block:'center', inline:'nearest'}); el.focus({preventScroll:true});});
        }
      }
      el.setAttribute("aria-label", p.url ? [p.kind === 'Trial lesson' ? labels.trial || 'Trial lesson' : '', event.title, p.person, p.teacher, p.status, p.location, p.zone].filter(Boolean).join(', ') : `${event.title}, ${p.location}, ${p.seats} of ${p.capacity} participants, ${p.bookings || 0} booking${p.bookings === 1 ? "" : "s"}`);
      if (config.compactCalendar && p.url) el.setAttribute('aria-label', [event.title, p.kind, p.person, p.teacher, p.room, p.occupancy, event.start, event.end, p.status, p.zone].filter(Boolean).join(', '));
      if (config.compactCalendar && p.occupancyState) {
        const description = [event.title, p.kind, p.person, p.teacher, p.room,
          `${p.occupied} of ${p.capacity} places occupied`, p.occupancyLabel, event.start, event.end, p.status, p.zone].filter(Boolean).join(', ');
        el.setAttribute('aria-label', description);
        if (p.sessionTooltip && sessionTooltip) {
          el.addEventListener('mouseenter', () => showSessionTooltip(el, p.sessionTooltip));
          el.addEventListener('focus', () => showSessionTooltip(el, p.sessionTooltip));
          el.addEventListener('mouseleave', event => {if (!sessionTooltip.contains(event.relatedTarget)) hideSessionTooltip();});
          el.addEventListener('blur', hideSessionTooltip);
        }
      }
      el.addEventListener("keydown",e=>{if(e.key==="Enter" || e.key===" "){e.preventDefault();hideSessionTooltip();openDetail(event);}});
    },
    eventWillUnmount({el}) {if (tooltipOwner === el) hideSessionTooltip();},
    dateClick(info) {
      if (range === "month" || info.allDay || config.slotCreation === false || !document.getElementById("calendar-add-session")) {
        openDay(info.dateStr || info.date);
        return;
      }
      // dateStr is the venue wall clock; converting date to UTC would shift it.
      const start = info.dateStr?.slice(0,16);
      if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(start || "")) return;
      if (config.compactCalendar && config.timezone) {
        const parts = Object.fromEntries(new Intl.DateTimeFormat('en-CA', {timeZone:config.timezone, year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(new Date()).map(part=>[part.type,part.value]));
        if (start <= `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`) return;
      }
      showNewChoices(start, String(info.resource?.id || config.location || ""), info.jsEvent);
    },
    dayCellContent({date}) {
      if (range !== "month") return;
      const button=node("button",String(date.getUTCDate()),"calendar-day-heading");button.type="button";
      button.setAttribute("aria-label",`Open day ${date.toISOString().slice(0,10)}`);
      button.addEventListener("click",event=>{event.stopPropagation();openDay(date);});return {domNodes:[button]};
    },
    dayHeaderFormat(date) {
      if (range === "month") return new Intl.DateTimeFormat(undefined,{weekday:"short",timeZone:"UTC"}).format(date);
      if (config.compactCalendar) {
        const today = date.toISOString().slice(0,10) === config.today;
        const heading = node('div', undefined, 'session-day-heading' + (today ? ' is-today' : ''));
        heading.append(node('strong', new Intl.DateTimeFormat(undefined,{weekday:'short',timeZone:'UTC'}).format(date) + (today ? ' · Today' : '')),
          node('span', new Intl.DateTimeFormat(undefined,{month:'short',day:'numeric',timeZone:'UTC'}).format(date)));
        return {domNodes:[heading]};
      }
      const label = new Intl.DateTimeFormat(undefined,{weekday:"short",day:"numeric",timeZone:"UTC"}).format(date);
      const button=node("button",label,"calendar-day-heading"); button.type="button";
      button.setAttribute("aria-label",`Open day ${date.toISOString().slice(0,10)}`);
      button.addEventListener("click",()=>openDay(date));return {domNodes:[button]};
    },
    resourceLabelContent({resource}) {
      const item=config.resources.find(item=>item.id===resource.id);
      const button=node("button",resource.title,"calendar-location-heading");button.type="button";
      button.addEventListener("click",()=>{
        const url=new URL(location.href);url.searchParams.set("location",resource.id);url.searchParams.set("view","calendar");location.assign(url);
      });
      const zone=node("small",item ? item.zone.replaceAll("_"," ") : "");
      return {domNodes:[button,zone]};
    },
  });
  // EventCalendar marks its grid as a table, but events sit in their own layer rather than in
  // the cells, and its toolbar is empty here: the table roles only give assistive technology
  // empty cells around invalid children. Events are labelled buttons inside the labelled
  // "Calendar grid" region, so the grid itself is presentational. Re-applied on each render.
  const gridRoles = '.ec[role="table"], .ec [role="rowgroup"], .ec [role="row"], .ec [role="columnheader"], '
    + '.ec [role="rowheader"], .ec [role="cell"], .ec-toolbar:not([role])';
  const gridPositions = ['aria-colindex', 'aria-rowindex', 'aria-colspan', 'aria-rowspan'];
  const flattenGrid = () => {
    root.querySelectorAll(gridRoles).forEach(el => el.setAttribute('role', 'presentation'));
    root.querySelectorAll(gridPositions.map(name => `.ec [${name}]`).join(', '))
      .forEach(el => gridPositions.forEach(name => el.removeAttribute(name)));
  };
  new MutationObserver(flattenGrid).observe(root, {childList:true, subtree:true, attributes:true,
    attributeFilter:['role', ...gridPositions]});
  flattenGrid();
  function savedInCalendar(result) {
    if (dialog.open) dialog.close();
    if (result?.session_created && hideEmpty) hideEmpty.checked = false;
    invalidateEvents(); calendar.refetchEvents();
    count.textContent = "Saved. Updating calendar...";
    const notice = document.getElementById("calendar-save-status");
    notice.hidden = false;
    notice.replaceChildren(node("span", result?.message || "Saved."));
    if (result?.review_url) {
      const review = node("a", "Review party request"); review.href = detailLink(result.review_url); notice.append(review);
    }
  }
  if (config.compactCalendar) {
    const programControl = document.getElementById('calendar-program');
    const filterForm = document.getElementById(config.filterFormId);
    const saveFilters = () => {
      const url = new URL(location.href);
      url.searchParams.set('program', program);
      url.searchParams.set('formats', [...formats].join(','));
      history.replaceState(null, '', url);
      if (filterForm) for (const [key, value] of [['program', program], ['formats', [...formats].join(',')]]) {
        let input = filterForm.querySelector(`input[name="${key}"]`);
        if (!input) {input=node('input'); input.type='hidden'; input.name=key; filterForm.append(input);}
        input.value=value;
      }
      syncUrl();
    };
    if (programControl) {
      programControl.value = program;
      programControl.addEventListener('change', () => {program=programControl.value; saveFilters(); calendar.refetchEvents();});
    }
    document.querySelectorAll('[data-session-format]').forEach(button => {
      button.setAttribute('aria-pressed', String(formats.has(button.dataset.sessionFormat)));
      button.addEventListener('click', () => {
        const value=button.dataset.sessionFormat;
        if (formats.has(value)) formats.delete(value); else formats.add(value);
        button.setAttribute('aria-pressed', String(formats.has(value))); saveFilters(); calendar.refetchEvents();
      });
    });
    filterForm?.addEventListener('change', () => {saveFilters(); filterForm.requestSubmit();});
    saveFilters();
  }
  function editInCalendar(url, title) {
    if (dialog.open) dialog.close();
    window.BookingCalendarEditor.open({url, title, onSaved: savedInCalendar});
  }
  document.querySelectorAll('[data-calendar-popup]').forEach(link => link.addEventListener('click', event => {
    event.preventDefault();
    document.getElementById('calendar-new-menu')?.hidePopover();
    const destination = new URL(link.href, location.origin);
    if (config.compactCalendar && selectedStart) destination.searchParams.set('start', selectedStart);
    editInCalendar(config.compactCalendar ? destination.pathname + destination.search : link.href, link.textContent.trim());
  }));
  const addSession = document.getElementById("calendar-add-session");
  let selectedStart, selectedLocation;
  const newMenu = document.getElementById("calendar-new-menu");
  function setCreationOptions(fromSlot) {
    document.querySelectorAll('[data-calendar-new]').forEach(button => {
      button.hidden = fromSlot && button.dataset.calendarNew === 'reservation';
    });
  }
  function clearSelection() {calendar.removeEventById('calendar-pending-slot');}
  function placeMenu(x, y) {
    newMenu.style.setProperty('--menu-x', `${Math.max(12, Math.min(x, window.innerWidth - 352))}px`);
    newMenu.style.setProperty('--menu-y', `${Math.max(12, Math.min(y, window.innerHeight - 320))}px`);
  }
  function showNewChoices(start, locationId, event) {
    setCreationOptions(true);
    selectedStart = start;
    selectedLocation = locationId;
    clearSelection();
    const end = new Date(`${start}:00Z`); end.setUTCHours(end.getUTCHours() + 1);
    const timeHeading = document.getElementById('calendar-new-time');
    if (timeHeading) {
      timeHeading.hidden = false;
      timeHeading.textContent = new Intl.DateTimeFormat(undefined, {weekday:'long', month:'short', day:'numeric', hour:'numeric', minute:'2-digit', timeZone:'UTC'}).format(new Date(`${start}:00Z`));
    }
    calendar.addEvent({id:'calendar-pending-slot', start, end:end.toISOString().slice(0,19), resourceIds:locationId ? [locationId] : [], title:'Selected time', extendedProps:{kind:'selection'}});
    placeMenu(event?.clientX || 24, event?.clientY || 100);
    // dateClick runs during pointerup. Open after its click/light-dismiss cycle.
    setTimeout(() => {if (selectedStart === start) newMenu.showPopover();}, 0);
  }
  addSession?.addEventListener("click", () => {
    setCreationOptions(false);
    clearSelection(); selectedStart = undefined; selectedLocation = config.location;
    const timeHeading = document.getElementById('calendar-new-time');
    if (timeHeading) timeHeading.hidden = true;
    const rect = addSession.getBoundingClientRect(); placeMenu(rect.right - 340, rect.bottom + 8);
  });
  newMenu?.addEventListener('toggle', event => {if (event.newState === 'closed') clearSelection();});
  function addInCalendar(initialStart, locationId = config.location, kind = "reservation") {
    const choices = config.offerings.filter(item => item.createUrl && selected.has(item.id) && (!locationId || item.locationId === locationId))
        .map(item => ({...item, createUrl: kind === "session" ? item.sessionUrl : item.createUrl}));
    window.BookingCalendarEditor.open({title: kind === "session" ? "New session" : "Add Reservation", choices,
      initialStart, onSaved: savedInCalendar});
  }
  document.querySelectorAll('[data-calendar-new]').forEach(button => button.addEventListener('click', () => {
    if (button.hidden) return;
    newMenu.hidePopover();
    addInCalendar(selectedStart, selectedLocation, button.dataset.calendarNew);
  }));
  // The bundled calendar exposes overflow content, but no more-link click hook.
  // Capture its native trigger before the library opens the month popover.
  function openOverflow(event) {
    if (presentation === 'list') return;
    if (event.type === "keydown" && event.key !== "Enter" && event.key !== " ") return;
    const target=range === "month" ? event.target : event.target.closest('.ec-day-foot a[role="button"]');
    const date=target?.closest('.ec-day')?.querySelector('time[datetime]')?.getAttribute('datetime');
    if (!date) return;
    event.preventDefault();event.stopPropagation();openDay(date);
  }
  root.addEventListener("click",openOverflow,true);
  root.addEventListener("keydown",openOverflow,true);
  function setRange() {
    root.dataset.range=range;
    root.dataset.presentation=presentation;
    if (agenda) {
      agenda.hidden = presentation !== 'list';
      root.parentElement.hidden = presentation === 'list';
    }
    calendar.setOption("view",viewName());
    calendar.setOption("date",anchorDate);
    calendar.setOption("height",range === "day" && resourceDay() ? "480px" : calendarHeight());
    calendar.refetchEvents();
    document.querySelectorAll("[data-calendar-range]").forEach(button=>button.setAttribute("aria-pressed",String(button.dataset.calendarRange===range)));
    syncUrl();
  }
  if (config.listView) document.querySelectorAll('[data-calendar-view]').forEach(link => link.addEventListener('click', event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button > 0) return;
    event.preventDefault(); presentation = link.dataset.calendarView; setRange();
  }));
  document.querySelectorAll("[data-calendar-range]").forEach(button=>button.addEventListener("click",()=>{range=button.dataset.calendarRange;setRange();}));
  document.querySelectorAll("[data-calendar-action]").forEach(button=>button.addEventListener("click",()=>{
    const action=button.dataset.calendarAction;
    if(action==="today") {anchorDate=config.today;calendar.setOption("date",anchorDate);syncUrl();}
    else {pendingNavigation=true;calendar[action]();}
  }));
  for (const item of config.offerings) {
    const label=node("label",undefined,"calendar-check"), input=node("input"); input.type="checkbox"; input.checked=true; input.value=item.id;
    input.addEventListener("change",()=>{if(input.checked)selected.add(item.id);else selected.delete(item.id);calendar.refetchEvents();});
    label.append(input,node("span",item.title));document.getElementById("calendar-offerings").append(label);
  }
  document.querySelectorAll("[data-calendar-filter]").forEach(button=>button.addEventListener("click",()=>{
    selected.clear(); const all=button.dataset.calendarFilter==="all";
    document.querySelectorAll("#calendar-offerings input").forEach(input=>{input.checked=all;if(all)selected.add(input.value);});calendar.refetchEvents();
  }));
  hideEmpty?.addEventListener("change",()=>calendar.refetchEvents());
  document.getElementById("calendar-retry").addEventListener("click",()=>{invalidateEvents();calendar.refetchEvents();});
  if (config.compactSlots) touchLayout?.addEventListener('change', () => {
    calendar.setOption('slotHeight', slotHeight());
    calendar.refetchEvents();
  });
  setRange();
})();
