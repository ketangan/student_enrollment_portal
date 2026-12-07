const test = require("node:test");
const assert = require("node:assert/strict");
const { compareControls } = require("../../scripts/visual/capture.cjs");
const { classify } = require("../../scripts/visual/report.cjs");
const { permitted } = require("../../scripts/visual_compare.cjs");
const control = (name = "Search", width = 80) => ({
  tag: "button",
  name,
  style: { size: "13px" },
  box: { x: 0, y: 0, width, height: 40 },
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
