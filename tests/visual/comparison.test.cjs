const test = require("node:test");
const assert = require("node:assert/strict");
const { compareControls } = require("../../scripts/visual/capture.cjs");
const {
  classify,
  screensFor,
  viewportsFor,
  quality,
  totals,
} = require("../../scripts/visual/report.cjs");
const { permitted, checkLabel } = require("../../scripts/visual_compare.cjs");
const inventory = require("./inventory.json");
test("rendered design failures cannot pass as unchanged or as a clean baseline", () => {
  const bad = {health: "captured", design: {issues: ["label: fontSize 10px"]}};
  assert.equal(classify({}, bad, null, [], {}, {candidate: null}).status, "failed");
  assert.equal(classify({}, bad, bad, [], {}).status, "failed");
  assert.match(quality(bad), /label: fontSize 10px/);
  assert.equal(classify({fixture: "shell"}, bad, {health: "captured"}, [], {}).status, "pending");
});

test("design reference screens and their required components cannot disappear silently", () => {
  const gates = inventory.screens.filter(s => s.designGate);
  for (const id of ["ops-submissions", "adm-submissions", "adm-settings-team-add",
      "sch-schedule", "sch-instructors", "bk-calendar", "bk-studio-prep",
      "sch-schedule-session-editor", "sch-instructor-edit", "bk-reservation-record-payment", "bk-money-cash",
      "adm-dashboard", "adm-submission-detail", "adm-settings-email",
      "payments-request", "payments-recurring-active", "payments-monthly-review", "payments-settings",
      "payments-booking", "bk-reservations"]) {
    const screen = gates.find(s => s.id === id);
    assert.ok(screen?.designGate.length, id);
    const devices = ["payments-", "bk-"].some(prefix => id.startsWith(prefix))
      ? Object.keys(inventory.viewports) : ["desktop", "phone"];
    for (const device of devices)
      assert.ok(viewportsFor(screen, inventory).includes(device), id);
  }
  for (const id of ["payments-recurring-active", "payments-settings"])
    for (const part of ["card heading", "detail label", "detail value"])
      assert.ok(gates.find(s => s.id === id).designGate.includes(part), id);
  for (const screen of gates)
    assert.ok(["admin","ops","bookings","school","shell"].includes(screen.fixture), screen.id);
});
const control = (name = "Search", width = 80) => ({
  tag: "button",
  name,
  style: { size: "13px" },
  box: { x: 0, y: 0, width, height: 40 },
});

test("bookings validation captures only clear names on location and room editors", () => {
  const editors = new Set();
  for (const screen of inventory.screens) {
    for (const action of screen.actions || []) {
      if (!("clearRequired" in action)) continue;
      assert.equal(screen.fixture, "bookings");
      assert.equal(screen.signedIn, "bookings_owner");
      assert.deepEqual(screen.actions, [{ clearRequired: 'input[name="name"]' }]);
      const match = screen.path.match(/^\/bookings\/\{bookings\}\/locations\/\?(new_location|edit_location|new_room|edit_room)=(1|\{room\}|\{location\})$/);
      assert.ok(match, screen.id);
      editors.add(match[1]);
    }
  }
  assert.deepEqual([...editors].sort(), ["edit_location", "edit_room", "new_location", "new_room"]);
});
const capture = (controls = [control()]) => ({
  controls,
  health: "captured",
  role: "operator",
  environment: "demo",
  structure: { rows: 2 },
});

test("record-only content does not change application control inventory", () => {
  assert.deepEqual(
    compareControls(
      { ...capture(), record: "Alice" },
      { ...capture(), record: "Bob" },
    ),
    [],
  );
});
test("renamed and missing controls are reported", () => {
  assert.equal(
    compareControls(capture(), capture([control("Find")])).length,
    2,
  );
  assert.equal(compareControls(capture(), capture([]))[0].kind, "removed");
});
test("layout and restyling are reported", () => {
  assert.equal(
    compareControls(capture(), capture([control("Search", 120)]))[0].kind,
    "layout",
  );
  const b = capture();
  b.controls[0].style.size = "18px";
  assert.equal(compareControls(capture(), b)[0].kind, "restyled");
});
test("failed, missing and different data states never pass", () => {
  assert.equal(
    classify({}, undefined, { health: "failed" }, [], {}).status,
    "failed",
  );
  assert.equal(classify({}, undefined, capture(), [], {}).status, "pending");
  assert.equal(
    classify(
      { dataDependent: true },
      capture(),
      { ...capture(), structure: { rows: 4 } },
      [],
      {},
    ).status,
    "non-comparable",
  );
});
test("production scheduling is not treated as an equivalent screen", () => {
  assert.equal(
    classify(
      { requiresScheduling: true },
      { ...capture(), environment: "production" },
      capture(),
      [],
      {},
    ).status,
    "non-comparable",
  );
});
test("capture guard rejects business writes and dangerous GET routes", () => {
  assert.equal(
    permitted(
      "https://demo.mypontora.com/ops/",
      "GET",
      "https://demo.mypontora.com",
    ),
    true,
  );
  for (const method of ["POST", "PATCH", "DELETE"])
    assert.equal(
      permitted(
        "https://demo.mypontora.com/ops/",
        method,
        "https://demo.mypontora.com",
      ),
      false,
    );
  assert.equal(
    permitted(
      "https://demo.mypontora.com/logout/",
      "GET",
      "https://demo.mypontora.com",
    ),
    false,
  );
  assert.equal(
    permitted(
      "https://app.mypontora.com/ops/",
      "GET",
      "https://demo.mypontora.com",
    ),
    false,
  );
});

test("fixture and live runs never mix screens", () => {
  const live = screensFor(inventory, { reference: "demo", candidate: "local" });
  const ops = screensFor(inventory, { fixture: "ops", candidate: null });
  assert.ok(live.length && ops.length);
  assert.ok(live.every((s) => !s.fixture));
  assert.ok(ops.every((s) => s.fixture === "ops"));
  assert.deepEqual(
    screensFor(inventory, { fixture: "ops", partial: ["ops-users"] }).map((s) => s.id),
    ["ops-users"],
  );
});
test("screens choose their viewports; tablets only where established", () => {
  assert.deepEqual(viewportsFor({}, inventory), ["desktop", "phone"]);
  assert.equal(viewportsFor({ plushie: true }, inventory).length, 4);
  assert.deepEqual(viewportsFor({ viewports: ["phone"] }, inventory), ["phone"]);
});
test("a single fixture capture is a baseline, never a match", () => {
  const baseline = { fixture: "ops", reference: "before", candidate: null };
  assert.equal(classify({}, capture(), undefined, [], {}, baseline).status, "baseline");
  assert.equal(classify({}, undefined, undefined, [], {}, baseline).status, "pending");
  assert.equal(
    classify({}, { ...capture(), health: "inaccessible" }, undefined, [], {}, baseline).status,
    "non-comparable",
  );
  assert.equal(
    classify({}, { ...capture(), health: "failed" }, undefined, [], {}, baseline).status,
    "failed",
  );
});
test("accessibility and tap-target evidence is summarised per capture and run", () => {
  const evidence = {
    ...capture(),
    environment: "before",
    accessibility: [{ id: "color-contrast", impact: "serious", help: "Contrast", nodes: 3, targets: ["h1"] }],
    smallTargets: [
      { tag: "a", name: "Edit", box: { width: 30, height: 20 }, inline: false },
      { tag: "a", name: "docs", box: { width: 30, height: 16 }, inline: true },
    ],
  };
  const html = quality(evidence);
  assert.match(html, /3 serious across 1 rules/);
  assert.match(html, /1 controls, 1 links in text/);
  assert.match(html, /Horizontal overflow: none/);
  assert.match(quality({ ...evidence, overflow: true, documentWidth: 625 }), /page is 625px wide/);
  assert.equal(quality(capture()), "");
  assert.match(quality({ accessibility: [], smallTargets: [] }), /no WCAG 2.2 AA violations/);
  const summary = totals([{ reference: evidence, candidate: { ...evidence, environment: "after", accessibility: [] } }]);
  assert.match(summary, /<strong>3<\/strong> before/);
  assert.match(summary, /<strong>0<\/strong> after/);
  assert.match(summary, /horizontal overflow: <span><strong>0<\/strong> before/);
  assert.equal(totals([{ reference: capture() }]), "");
});
test("run labels are safe folder and file names", () => {
  assert.equal(checkLabel("before"), "before");
  for (const bad of ["Before", "../x", "a b", "", "x".repeat(30)])
    assert.throws(() => checkLabel(bad));
});
test("every Ops fixture screen is complete and cannot sign out or post elsewhere", () => {
  const placeholders = new Set(["customer", "demo", "pending_trial", "user", "incident"]);
  const ops = inventory.screens.filter((s) => s.fixture === "ops");
  assert.equal(new Set(inventory.screens.map((s) => s.id)).size, inventory.screens.length);
  for (const screen of ops) {
    assert.match(screen.path, /^\/ops\//, screen.id);
    for (const [, name] of screen.path.matchAll(/\{(\w+)\}/g))
      assert.ok(placeholders.has(name), `${screen.id}: unknown placeholder ${name}`);
    for (const viewport of viewportsFor(screen, inventory))
      assert.ok(inventory.viewports[viewport], `${screen.id}: ${viewport}`);
    for (const action of screen.actions || []) {
      const [kind, selector] = Object.entries(action)[0];
      assert.ok(["click", "submitInvalid"].includes(kind), screen.id);
      assert.doesNotMatch(selector, /logout|sign out|delete|remove/i, screen.id);
    }
    for (const state of screen.fixtureState || [])
      assert.ok(
        ["mock-source-error", "click-log-error", "baselines-empty"].includes(state),
        screen.id,
      );
  }
});
test("every shell fixture screen names seeded data and cannot sign out or post elsewhere", () => {
  // Kept in step with tests/visual/shell_fixture.py seed().
  const placeholders = new Set(["enroll", "trial", "overdue", "school", "bookings", "uid", "token"]);
  const billingRefs = new Set([
    "offered", "monthly_token",
    "school", "bookings", "unpaid_bill", "paid_bill", "draft", "active_agreement", "failed_agreement",
    "stopping", "ending", "reversed_agreement", "review_agreement", "monthly_bill", "flagged_bill", "refunding_bill",
    "waiting_token", "review_token", "declined_token", "received_token", "partial_token", "returned_token", "pending_token",
  ]);
  const people = new Set([
    "superuser", "owner", "viewer", "trial_owner", "overdue_owner", "school_owner", "teacher", "bookings_owner",
  ]);
  // Tablets only where a tablet workflow is established: bookings and the school schedule.
  const tablets = new Set(["shell-school-schedule", "shell-bookings-workspace", "shell-experience-start"]);
  const shell = inventory.screens.filter((s) => s.fixture === "shell");
  assert.ok(shell.length);
  for (const screen of shell) {
    const billing = screen.id.startsWith("payments-");
    if (billing) {
      const pages = Object.entries(screen.designPages || {});
      assert.notEqual(pages.length > 0, Boolean(screen.designGap?.trim()), screen.id);
      for (const [device, page] of pages) {
        assert.ok(screen.viewports.includes(device), screen.id);
        assert.ok(Number.isInteger(page) && page > 0 && page <= 41, screen.id);
      }
    }
    if (billing && screen.id.startsWith("payments-settings")) {
      assert.equal(screen.path, "/schools/{school}/admin/settings/?tab=billing");
      assert.equal(screen.signedIn, "school_owner");
    } else if (billing && screen.id === "payments-monthly-missing-session") {
      assert.equal(screen.path, "/pay/{school}/billing/{active_agreement}/received/?returned=1");
      assert.equal(screen.role, "public");
      assert.equal(screen.signedIn, undefined);
    } else if (billing && screen.role === "public" && screen.id.startsWith("payments-monthly-")) {
      assert.match(screen.path, /^\/pay\/\{school\}\/(monthly\/\{monthly_token\}\/(\?checkout=1)?|billing\/\{(active_agreement|failed_agreement|ending|reversed_agreement)\}\/(received\/)?)$/, screen.id);
      assert.equal(screen.signedIn, undefined);
    } else if (billing && screen.role === "public") {
      assert.match(screen.path, /^\/pay\/\{school\}\/\{\w+_token\}\/(\?resume=fixture)?$/, screen.id);
      assert.equal(screen.signedIn, undefined);
    } else if (billing) {
      assert.match(screen.path, /^\/schools\/\{(school|bookings)\}\/admin\/payments\/(?:recurring\/)?(?:new\/|\{\w+\}\/(?:bills\/\{\w+\}\/)?|)$/, screen.id);
      assert.equal(screen.signedIn, screen.path.includes("{school}") ? "school_owner" : "bookings_owner");
    } else {
      assert.match(screen.path, /^\/(schools|bookings|login|password-reset)\b/, screen.id);
    }
    for (const [, name] of screen.path.matchAll(/\{(\w+)\}/g))
      assert.ok((billing ? billingRefs : placeholders).has(name), `${screen.id}: unknown placeholder ${name}`);
    if (screen.signedIn) assert.ok(people.has(screen.signedIn), `${screen.id}: unknown person`);
    if (screen.signInPage) assert.equal(screen.signedIn, undefined, screen.id);
    const viewports = viewportsFor(screen, inventory);
    for (const viewport of viewports) assert.ok(inventory.viewports[viewport], `${screen.id}: ${viewport}`);
    if (viewports.some((v) => v.startsWith("tablet"))) assert.ok(billing || tablets.has(screen.id), screen.id);
    for (const action of screen.actions || []) {
      const [kind, selector] = Object.entries(action)[0];
      assert.ok(["click", "submitInvalid"].includes(kind), screen.id);
      assert.doesNotMatch(selector, /logout|sign out|delete|remove/i, screen.id);
    }
    for (const state of screen.fixtureState || []) {
      assert.ok(["messages", "demo-session"].includes(state), screen.id);
      if (state === "demo-session") assert.ok(screen.signedIn, `${screen.id}: demo sessions are signed in`);
    }
  }
});
test("every admin fixture screen names seeded data and cannot sign out or post elsewhere", () => {
  // Kept in step with tests/visual/admin_fixture.py seed() and capture_admin.py session_state().
  const placeholders = new Set(["enroll", "trial", "overdue", "submission", "lead", "program", "session",
    "template", "broadcast"]);
  const people = new Set(["owner", "editor", "viewer", "trial_owner", "overdue_owner"]);
  const admin = inventory.screens.filter((s) => s.fixture === "admin");
  const receipts = new Map([["enrollment-received", []], ["enrollment-waitlist", ["waitlisted"]]]);
  assert.ok(admin.length);
  for (const screen of admin) {
    if (receipts.has(screen.id)) {
      assert.equal(screen.path, "/schools/{enroll}/apply/success/", screen.id);
      assert.equal(screen.role, "public", screen.id);
      assert.equal(screen.signedIn, undefined, screen.id);
      assert.deepEqual(screen.actions ?? [], [], screen.id);
      assert.deepEqual(screen.fixtureState ?? [], receipts.get(screen.id), screen.id);
      assert.deepEqual(viewportsFor(screen, inventory), ["desktop", "phone"], screen.id);
      receipts.delete(screen.id);
      continue;
    }
    if (screen.id.startsWith("admin-intake-")) {
      assert.ok(["/admin/core/lead/", "/admin/core/lead/{lead}/change/",
        "/admin/core/submission/", "/admin/core/submission/{submission}/change/"].includes(screen.path), screen.id);
      assert.ok(["viewer", "editor"].includes(screen.signedIn), screen.id);
      assert.deepEqual(screen.actions ?? [], [], screen.id);
      assert.deepEqual(viewportsFor(screen, inventory), ["desktop", "phone"], screen.id);
    } else {
      assert.match(screen.path, /^\/schools\/\{\w+\}\/admin\//, screen.id);
    }
    for (const [, name] of screen.path.matchAll(/\{(\w+)\}/g))
      assert.ok(placeholders.has(name), `${screen.id}: unknown placeholder ${name}`);
    assert.ok(people.has(screen.signedIn), `${screen.id}: unknown person`);
    assert.ok(viewportsFor(screen, inventory).every((v) => !v.startsWith("tablet")), screen.id);
    for (const action of screen.actions || []) {
      const [kind, selector] = Object.entries(action)[0];
      assert.ok(["click", "submitInvalid"].includes(kind), screen.id);
      assert.doesNotMatch(selector, /logout|sign out|delete|remove/i, screen.id);
    }
    for (const state of screen.fixtureState || []) assert.ok(["broadcast-draft"].includes(state), screen.id);
  }
  assert.equal(receipts.size, 0, "both public receipt screens must be covered");
});
test("every school fixture screen names seeded data and only opens UI, never navigates or posts", () => {
  // Kept in step with tests/visual/school_fixture.py seed() (which extends the shell seed).
  const placeholders = new Set(["enroll", "trial", "overdue", "school", "bookings", "uid", "token",
    "lesson_series", "occurrence", "trial_booking", "group_session", "instructor", "room", "harbor_submission",
    "harbor_lead", "language", "language_instructor", "maple"]);
  const people = new Set(["superuser", "owner", "viewer", "trial_owner", "overdue_owner", "school_owner", "teacher",
    "bookings_owner", "school_viewer", "language_owner", "language_teacher", "maple_owner"]);
  const school = inventory.screens.filter((s) => s.fixture === "school");
  assert.ok(school.length);
  for (const screen of school) {
    assert.match(screen.path, /^\/(schools|bookings)\//, screen.id);
    for (const [, name] of screen.path.matchAll(/\{(\w+)\}/g))
      assert.ok(placeholders.has(name), `${screen.id}: unknown placeholder ${name}`);
    if (screen.signedIn) assert.ok(people.has(screen.signedIn), `${screen.id}: unknown person`);
    for (const viewport of viewportsFor(screen, inventory)) assert.ok(inventory.viewports[viewport], `${screen.id}: ${viewport}`);
    for (const action of screen.actions || []) {
      const [kind, selector] = Object.entries(action)[0];
      assert.ok(["click", "submitInvalid", "openInline"].includes(kind), screen.id);
      // openInline follows only script-intercepted editor links; the runner also refuses navigation.
      if (kind === "openInline") assert.match(selector, /\[data-inline-edit\]/, screen.id);
      assert.doesNotMatch(selector, /logout|sign out|delete|remove/i, screen.id);
      // A click may name what to wait for (a fetched dialog body); nothing else rides along.
      assert.deepEqual(Object.keys(action).filter((key) => key !== kind), action.waitFor ? ["waitFor"] : [], screen.id);
      if (action.waitFor) assert.equal(kind, "click", screen.id);
    }
  }
});
