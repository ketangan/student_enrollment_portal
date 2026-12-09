#!/usr/bin/env node
// Separate from the seeded E2E harness: existing servers only, no business writes.
const fs = require("node:fs"),
  path = require("node:path"),
  crypto = require("node:crypto");
const { execFileSync, spawnSync } = require("node:child_process");
const { inspectDOM } = require("./visual/capture.cjs");
const { buildReport } = require("./visual/report.cjs");
const inventory = require("../tests/visual/inventory.json");
function args(argv) {
  const a = {};
  for (let i = 0; i < argv.length; i++) {
    if (!argv[i].startsWith("--")) throw Error("Use named options");
    const k = argv[i].slice(2);
    a[k] = argv[i + 1] && !argv[i + 1].startsWith("--") ? argv[++i] : true;
  }
  return a;
}
function permitted(url, method, origin) {
  const u = new URL(url);
  return (
    ["GET", "HEAD"].includes(method) &&
    u.origin === origin &&
    !/\/(logout|delete|remove|bypass|confirm)\/?$/.test(u.pathname)
  );
}
function revision() {
  return execFileSync("git", ["rev-parse", "HEAD"], { encoding: "utf8" }).trim();
}
// Revision plus working-tree fingerprint: a capture is tied to the exact code.
function fingerprint() {
  const hash = crypto
    .createHash("sha256")
    .update(execFileSync("git", ["diff", "HEAD", "--", ".", "!test-results"]));
  for (const file of execFileSync(
    "git",
    ["ls-files", "--others", "--exclude-standard", "-z"],
    { encoding: "utf8" },
  )
    .split("\0")
    .filter(Boolean)
    .sort())
    hash.update(file).update(fs.readFileSync(file));
  return hash.digest("hex");
}
const runId = (...parts) =>
  [...parts, new Date().toISOString().replace(/[:.]/g, "-")].join("-");
function checkLabel(label) {
  if (!/^[a-z][a-z0-9-]{0,23}$/.test(String(label)))
    throw Error("Labels are lowercase letters, digits and hyphens, e.g. before");
  return String(label);
}
// "Desktop 1280px, phone 390px and tablet 768x1024": the viewports the screens use.
function viewportSummary(screens) {
  const names = [...new Set(screens.flatMap((s) => s.viewports || ["desktop", "phone"]))];
  const sizes = names.map((n) => {
    const v = inventory.viewports[n];
    return n.startsWith("tablet") ? `${n.replace("-", " ")} ${v.width}x${v.height}` : `${n} ${v.width}px`;
  });
  const text = sizes.length > 1 ? `${sizes.slice(0, -1).join(", ")} and ${sizes.at(-1)}` : sizes[0];
  return text[0].toUpperCase() + text.slice(1) + ".";
}
// Fixed-data captures run in the disposable test database through pytest.
function captureFixture(options) {
  const fixture = String(options.fixture);
  const screens = inventory.screens.filter((s) => s.fixture === fixture);
  if (!screens.length) throw Error(`No screens use fixture ${fixture}`);
  const selected = options.screens ? String(options.screens).split(",") : [];
  if (selected.some((id) => !screens.some((s) => s.id === id)))
    throw Error("Unknown scenario for this fixture");
  const label = checkLabel(options.label || "before");
  const root = path.resolve("local-artifacts/ui-baselines", runId(fixture, label));
  fs.mkdirSync(root, { recursive: true });
  const meta = {
    title: `${fixture[0].toUpperCase()}${fixture.slice(1)} fixture capture: ${label}`,
    fixture,
    reference: label,
    candidate: null,
    revisions: { [label]: revision() },
    fingerprints: { [label]: fingerprint() },
    scope: `Fixed fictional data (tests/visual/${fixture}_fixture.py), frozen server and browser clocks, disposable test database, stubbed external services. ${viewportSummary(selected.length ? screens.filter((s) => selected.includes(s.id)) : screens)} Chromium emulation only: not a physical-device check.`,
    findings: [],
    ...(selected.length ? { partial: selected } : {}),
  };
  fs.writeFileSync(path.join(root, "meta.json"), JSON.stringify(meta, null, 2));
  const python = process.env.VISUAL_PYTHON || path.resolve("venv/bin/python");
  const result = spawnSync(
    python,
    // A fixed port: pages print absolute local links (status pages, embed snippets) that
    // must read the same in every run. Captures never overlap (regression lock).
    ["-m", "pytest", `tests/visual/capture_${fixture}.py`, "-p", "testing.browser",
      "-p", "no:cacheprovider", "--reuse-db", "--maxfail=1", "--liveserver=localhost:8765"],
    {
      stdio: "inherit",
      env: {
        ...process.env,
        PONTORA_VISUAL_OUTPUT: root,
        PONTORA_VISUAL_LABEL: label,
        PONTORA_VISUAL_SCREENS: selected.join(","),
      },
    },
  );
  const report = buildReport(root, inventory, meta);
  console.log(JSON.stringify({ report: path.join(root, "index.html"), summary: report.summary }));
  // Failed captures are recorded in the report; the exit code still reports them.
  if (result.status !== 0) process.exitCode = 1;
}
// Pair two saved fixture runs (e.g. before and after) into one comparison.
function compareRuns(first, second) {
  const runs = [first, second].map((dir) => {
    const root = path.resolve(dir);
    return { root, meta: JSON.parse(fs.readFileSync(path.join(root, "meta.json"))) };
  });
  const [a, b] = runs.map((r) => r.meta);
  if (!a.fixture || a.fixture !== b.fixture || a.candidate || b.candidate)
    throw Error("Compare two single-label captures of the same fixture");
  if (a.reference === b.reference) throw Error("The two runs need different labels");
  const root = path.resolve("local-artifacts/ui-baselines", runId(a.fixture, a.reference, "vs", b.reference));
  fs.mkdirSync(root, { recursive: true });
  for (const { root: source, meta } of runs)
    for (const name of fs.readdirSync(source))
      if (new RegExp(`-${meta.reference}\\.(json|jpg)$`).test(name))
        fs.copyFileSync(path.join(source, name), path.join(root, name));
  const meta = {
    title: `${a.fixture[0].toUpperCase()}${a.fixture.slice(1)} fixture: ${a.reference} versus ${b.reference}`,
    fixture: a.fixture,
    reference: a.reference,
    candidate: b.reference,
    revisions: { ...a.revisions, ...b.revisions },
    fingerprints: { ...a.fingerprints, ...b.fingerprints },
    sources: runs.map((r) => path.basename(r.root)),
    scope: a.scope,
    findings: [],
  };
  fs.writeFileSync(path.join(root, "meta.json"), JSON.stringify(meta, null, 2));
  const report = buildReport(root, inventory, meta);
  console.log(JSON.stringify({ report: path.join(root, "index.html"), summary: report.summary }));
  if (report.rows.some((r) => r.status !== "unchanged")) process.exitCode = 1;
}
async function main() {
  const rest = process.argv.slice(2);
  if (rest[0] === "--compare") {
    if (rest.length !== 3 || rest.slice(1).some((r) => r.startsWith("--")))
      throw Error("Use --compare <first run folder> <second run folder>");
    return compareRuns(rest[1], rest[2]);
  }
  const options = args(rest);
  if (options.fixture) return captureFixture(options);
  if (options.report) {
    const root = path.resolve(options.report);
    const meta = JSON.parse(fs.readFileSync(path.join(root, "meta.json")));
    buildReport(root, inventory, meta);
    console.log(path.join(root, "index.html"));
    return;
  }
  const reference = options.reference || "demo",
    candidate = options.candidate || "local";
  if (
    reference === candidate ||
    ![reference, candidate].every((e) => inventory.environments[e])
  )
    throw Error("Choose two distinct known environments");
  if (
    [reference, candidate].includes("production") &&
    !options["allow-production-readonly"]
  )
    throw Error(
      "Production requires explicit --allow-production-readonly approval",
    );
  const live = inventory.screens.filter((s) => !s.fixture);
  const selected = options.screens
    ? String(options.screens).split(",")
    : live.map((s) => s.id);
  if (selected.some((id) => !live.some((s) => s.id === id)))
    throw Error("Unknown scenario (fixture screens use --fixture)");
  const id = new Date().toISOString().replace(/[:.]/g, "-");
  const root = path.resolve("local-artifacts/ui-baselines", id);
  fs.mkdirSync(root, { recursive: true });
  const meta = {
    title: "Pontora visual comparison",
    reference,
    candidate,
    revisions: {
      local: revision(),
      demo: process.env.VISUAL_DEMO_REVISION || "unverified",
      production: process.env.VISUAL_PRODUCTION_REVISION || "unverified",
    },
    fingerprint: fingerprint(),
    configurations: Object.fromEntries(
      [reference, candidate].map((e) => [
        e,
        inventory.environments[e].configuration,
      ]),
    ),
    scope:
      "Read-only capture; no business mutations. Role equivalence must be established for supplied storage states.",
    findings: [],
    accessNotes: Object.fromEntries(
      [reference, candidate].map((name) => [
        name,
        process.env[`VISUAL_${name.toUpperCase()}_STORAGE_STATE`]
          ? "Operator storage state supplied; Ops access checked before capture."
          : "No operator storage state supplied; staff captures pending.",
      ]),
    ),
  };
  fs.writeFileSync(path.join(root, "meta.json"), JSON.stringify(meta, null, 2));
  // Loaded here so the pure helpers stay testable without node_modules.
  const { chromium } = require("@playwright/test");
  const browser = await chromium.launch({ headless: true });
  try {
    for (const envName of [reference, candidate])
      for (const screen of inventory.screens.filter(
        (s) => selected.includes(s.id) && s.path,
      )) {
        const env = inventory.environments[envName];
        if (
          envName === "production" &&
          (screen.plushie || screen.requiresScheduling)
        )
          continue;
        const storage =
          process.env[`VISUAL_${envName.toUpperCase()}_STORAGE_STATE`];
        if (screen.role !== "public" && !storage) continue;
        for (const [vp, viewport] of Object.entries(inventory.viewports).filter(
          ([n]) => screen.plushie || !n.startsWith("tablet"),
        )) {
          const context = await browser.newContext({
            viewport,
            deviceScaleFactor: 1,
            colorScheme: "light",
            timezoneId: "America/Los_Angeles",
            locale: "en-US",
            ...(screen.role !== "public" ? { storageState: storage } : {}),
          });
          const page = await context.newPage(),
            errors = [];
          await context.route("**/*", (route) => {
            const r = route.request(),
              u = new URL(r.url());
            const own = u.origin === env.origin;
            // Third-party static assets are readable; no external documents or writes.
            if (
              (own && permitted(r.url(), r.method(), env.origin)) ||
              (!own &&
                ["GET", "HEAD"].includes(r.method()) &&
                ["image", "stylesheet", "font", "script"].includes(
                  r.resourceType(),
                ))
            )
              return route.continue();
            return route.abort();
          });
          page.on("pageerror", () => errors.push("JavaScript error"));
          page.on("response", (r) => {
            if (r.status() >= 400 && new URL(r.url()).origin === env.origin)
              errors.push(`HTTP ${r.status()} ${new URL(r.url()).pathname}`);
          });
          const stem = `${screen.id}-${vp}-${envName}`;
          try {
            if (screen.role === "operator") {
              const probe = await page.goto(env.origin + "/ops/", {
                waitUntil: "domcontentloaded",
                timeout: 30000,
              });
              if (
                probe.status() !== 200 ||
                new URL(page.url()).pathname !== "/ops/" ||
                !(await page.title()).includes("Ops Portal")
              ) {
                fs.writeFileSync(
                  path.join(root, `${stem}.json`),
                  JSON.stringify({
                    environment: envName,
                    screen: screen.id,
                    viewportName: vp,
                    role: screen.role,
                    health: "inaccessible",
                    reason:
                      "Supplied session does not have verified Ops access.",
                    controls: [],
                  }),
                );
                continue;
              }
            }
            const response = await page.goto(
              env.origin + screen.path.replace("{sbmc}", env.sbmc),
              { waitUntil: "networkidle", timeout: 30000 },
            );
            await page.evaluate(() => document.fonts.ready);
            const data = await page.evaluate(inspectDOM);
            const health =
              response.status() >= 400 || data.errorPage || errors.length
                ? "failed"
                : data.login
                  ? "inaccessible"
                  : "captured";
            await page.screenshot({
              path: path.join(root, `${stem}.jpg`),
              type: "jpeg",
              animations: "disabled",
            });
            fs.writeFileSync(
              path.join(root, `${stem}.json`),
              JSON.stringify(
                {
                  ...data,
                  health,
                  errors,
                  httpStatus: response.status(),
                  environment: envName,
                  screen: screen.id,
                  role: screen.role,
                  roleVerified: true,
                  viewportName: vp,
                  image: `${stem}.jpg`,
                  capturedAt: new Date().toISOString(),
                },
                null,
                2,
              ),
            );
          } catch (error) {
            fs.writeFileSync(
              path.join(root, `${stem}.json`),
              JSON.stringify({
                environment: envName,
                screen: screen.id,
                viewportName: vp,
                role: screen.role,
                health: "failed",
                controls: [],
                reason:
                  "Capture failed or timed out; check environment/access.",
                errors: [error.name],
              }),
            );
          } finally {
            await context.close();
          }
        }
      }
  } finally {
    await browser.close();
  }
  const report = buildReport(root, inventory, meta);
  console.log(
    JSON.stringify({
      report: path.join(root, "index.html"),
      summary: report.summary,
    }),
  );
  if (report.rows.some((r) => r.status !== "unchanged")) process.exitCode = 1;
}
if (require.main === module)
  main().catch((e) => {
    console.error(e.message);
    process.exitCode = 2;
  });
module.exports = { permitted, checkLabel };
