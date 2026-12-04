/* Shared booking calendar. All business data and permitted links come from Django. */
(() => {
  "use strict";
  const root = document.getElementById("booking-calendar");
  if (!root) return;
  const config = JSON.parse(document.getElementById("calendar-config").textContent);
  const labels = {offerings: 'Workshops', session: 'Session', reservation: 'Reservation',
    lesson: 'Lesson', class: 'Class', program_session: 'Program session', ...(config.labels || {})};
  const params = new URLSearchParams(location.search);
  const error = document.getElementById("calendar-error");
  if (typeof EventCalendar === 'undefined') {
    error.hidden = false;
    error.querySelector('span').textContent = 'Could not display the calendar. Reload the page or use List.';
    return;
  }
  const count = document.getElementById("calendar-count");
  const hideEmpty = document.getElementById("calendar-hide-empty");
  const dialog = document.getElementById("calendar-detail");
  const detailBody = document.getElementById("calendar-detail-body");
  const detailBadges = document.getElementById("calendar-detail-badges");
  const printButton = document.getElementById("calendar-detail-print");
  const selected = new Set(config.offerings.map(item => item.id));
  let range = ["day", "week", "month"].includes(params.get("range")) ? params.get("range") : "week";
  const requestedDate = params.get("date") || "";
  const parsedDate = /^\d{4}-\d{2}-\d{2}$/.test(requestedDate) ? new Date(`${requestedDate}T00:00:00Z`) : new Date(NaN);
  let anchorDate = Number.isFinite(parsedDate.getTime()) && parsedDate.toISOString().slice(0,10) === requestedDate
    && requestedDate >= "1900-01-01" && requestedDate <= "2200-12-31" ? requestedDate : config.today;
  let pendingNavigation = false;
  let requestNumber = 0, detailNumber = 0, controller;
  let initialEvents = config.events;
  const node = (tag, text, className) => {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    if (className) el.className = className;
    return el;
  };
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
    history.replaceState(null, "", url);
    const form = document.getElementById(config.filterFormId || "dashboard-location-filter");
    if (form) for (const key of ["view", "range", "date"]) {
      let input = form.querySelector(`input[name="${key}"]`);
      if (!input) { input = node("input"); input.type = "hidden"; input.name = key; form.append(input); }
      input.value = key === "view" ? "calendar" : url.searchParams.get(key);
    }
    document.querySelectorAll('[data-calendar-list]').forEach(link => {
      const target = new URL(url); target.searchParams.set('view', 'list'); link.href = target.pathname + target.search;
    });
  }
  function openDay(date) {range="day"; anchorDate=typeof date === "string" ? date.slice(0,10) : date.toISOString().slice(0,10); setRange();}
  function displayEvents(events) {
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
    if (range === "month" || event.extendedProps.kind === "group") {openDay(event.start); return;}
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
  const compactEvent = event => compactSlots() && range !== 'month' && event.extendedProps.url
    && new Date(event.end) - new Date(event.start) <= 30 * 60 * 1000;
  const calendar = EventCalendar.create(root, {
    view:viewName(), date:anchorDate,
    firstDay:config.firstDay || 0,
    timeZone:"UTC", headerToolbar:false, height:"680px", allDaySlot:false, nowIndicator:false, dayMaxEvents:true, slotEventOverlap:false,
    editable:false, selectable:false, eventStartEditable:false, eventDurationEditable:false,
    scrollTime:"09:00:00", slotMinTime:config.slotMinTime || "09:00:00", slotMaxTime:"19:00:00", flexibleSlotTimeLimits:true,
    slotDuration:config.slotDuration || "01:00:00", snapDuration:"00:30:00", slotHeight:compactSlots() ? 24 : 48, slotLabelInterval:"01:00:00",
    slotWidth:Math.max(88,Math.floor((root.clientWidth-180)/10)), resources:config.resources,
    datesSet(info) {
      if (pendingNavigation) {anchorDate=info.view.currentStart.toISOString().slice(0,10);pendingNavigation=false;}
      document.getElementById("calendar-range").textContent = info.view.title;
      queueMicrotask(syncUrl);
    },
    eventSources:[{events:(info, success) => {
      // Use only the callback contract: returning a promise also delivers its result.
      void (async () => {
        const current = ++requestNumber;
        if (controller) controller.abort(); controller = new AbortController();
        error.hidden = true; count.textContent = "Loading..."; updateSummary({unpaid:"...",balance:"...",empty:"..."});
        const cached = initialEvents;
        initialEvents = undefined;
        if (cached && config.initialWindow?.[0] === info.startStr.slice(0,10) && config.initialWindow?.[1] === info.endStr.slice(0,10)) {
          success(displayEvents(cached)); count.textContent = `${cached.length} events`; return;
        }
        if (config.filterOfferings !== false && !selected.size) {success([]); updateSummary(); count.textContent=`No ${labels.offerings.toLowerCase()} selected`; return;}
        const url = new URL(config.eventsUrl, location.origin);
        url.searchParams.set("start",info.startStr.slice(0,10)); url.searchParams.set("end",info.endStr.slice(0,10));
        url.searchParams.set("location",config.location);
        url.searchParams.set("date",anchorDate); url.searchParams.set("range",range);
        if (selected.size !== config.offerings.length) for (const id of selected) url.searchParams.append("offering",id);
        if (hideEmpty?.checked) url.searchParams.set("hide_empty","1");
        try {
          const response = await fetch(url,{signal:controller.signal,headers:{Accept:"application/json"}});
          const data = await response.json();
          if (!response.ok) throw new Error(data.error || "Could not load the calendar.");
          if (current !== requestNumber) return;
          success(displayEvents(data.events)); count.textContent = `${data.events.length} events`;
          updateSummary(data.summary);
        } catch (failure) {
          if (current !== requestNumber || failure.name === "AbortError") return;
          success([]); updateSummary({unpaid:"?",balance:"?",empty:"?"}); count.textContent=""; error.hidden=false;
          error.querySelector("span").textContent = failure.message === "Failed to fetch" ? "Could not load the calendar. Check your connection." : "Could not load the calendar. Please try again or select a shorter date range.";
        }
      })();
    }}],
    eventClassNames({event}) {
      const p=event.extendedProps;
      if (p.kind === 'selection') return ['calendar-pending-slot'];
      if (p.url) return [p.kind === 'Trial lesson' ? 'event-trial' : p.kind === 'Program session' ? 'event-camp' : p.kind === 'Class' ? 'event-party' : 'event-partial', ...(compactEvent(event) ? ['event-compact'] : [])];
      return [p.kind==="party" ? "event-party" : p.camp ? "event-camp" : p.seats===0 ? "event-empty" : p.seats>=p.capacity/2 ? "event-full" : "event-partial"];
    },
    eventContent({event,timeText}) {
      const p=event.extendedProps;
      if (p.kind === 'selection') return {domNodes:[node('strong',timeText)]};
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
    eventClick:({event}) => {if (event.extendedProps.kind !== 'selection') return openDetail(event);},
    eventDidMount({el,event}) {
      if (event.extendedProps.kind === 'selection') return;
      const p = event.extendedProps;
      el.tabIndex=0; el.setAttribute("role", p.url && !p.detailUrl ? "link" : "button");
      el.setAttribute("aria-label", p.url ? [p.kind === 'Trial lesson' ? labels.trial || 'Trial lesson' : '', event.title, p.person, p.teacher, p.status, p.location, p.zone].filter(Boolean).join(', ') : `${event.title}, ${p.location}, ${p.seats} of ${p.capacity} participants, ${p.bookings || 0} booking${p.bookings === 1 ? "" : "s"}`);
      el.addEventListener("keydown",e=>{if(e.key==="Enter" || e.key===" "){e.preventDefault();openDetail(event);}});
    },
    dateClick(info) {
      if (range === "month" || info.allDay || config.slotCreation === false || !document.getElementById("calendar-add-session")) {
        openDay(info.dateStr || info.date);
        return;
      }
      // dateStr is the venue wall clock; converting date to UTC would shift it.
      const start = info.dateStr?.slice(0,16);
      if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(start || "")) return;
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
  function savedInCalendar(result) {
    if (dialog.open) dialog.close();
    if (result?.session_created && hideEmpty) hideEmpty.checked = false;
    calendar.refetchEvents();
    count.textContent = "Saved. Updating calendar...";
    const notice = document.getElementById("calendar-save-status");
    notice.hidden = false;
    notice.replaceChildren(node("span", result?.message || "Saved."));
    if (result?.review_url) {
      const review = node("a", "Review party request"); review.href = detailLink(result.review_url); notice.append(review);
    }
  }
  function editInCalendar(url, title) {
    if (dialog.open) dialog.close();
    window.BookingCalendarEditor.open({url, title, onSaved: savedInCalendar});
  }
  document.querySelectorAll('[data-calendar-popup]').forEach(link => link.addEventListener('click', event => {
    event.preventDefault();
    document.getElementById('calendar-new-menu')?.hidePopover();
    editInCalendar(link.href, link.textContent.trim());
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
    newMenu.style.left = `${Math.max(12, Math.min(x, window.innerWidth - 352))}px`;
    newMenu.style.top = `${Math.max(12, Math.min(y, window.innerHeight - 320))}px`;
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
    calendar.setOption("view",viewName());
    calendar.setOption("date",anchorDate);
    calendar.setOption("height",range === "day" && resourceDay() ? "480px" : "680px");
    calendar.refetchEvents();
    document.querySelectorAll("[data-calendar-range]").forEach(button=>button.setAttribute("aria-pressed",String(button.dataset.calendarRange===range)));
    syncUrl();
  }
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
  document.getElementById("calendar-retry").addEventListener("click",()=>calendar.refetchEvents());
  if (config.compactSlots) touchLayout?.addEventListener('change', () => {
    calendar.setOption('slotHeight', compactSlots() ? 24 : 48);
    calendar.refetchEvents();
  });
  setRange();
})();
