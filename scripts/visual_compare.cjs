#!/usr/bin/env node
// Separate from the seeded E2E harness: existing servers only, no business writes.
const fs = require("node:fs"),
  path = require("node:path"),
  crypto = require("node:crypto");
const { execFileSync } = require("node:child_process");
const { chromium } = require("@playwright/test");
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
async function main() {
  const options = args(process.argv.slice(2));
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
  const selected = options.screens
    ? String(options.screens).split(",")
    : inventory.screens.map((s) => s.id);
  if (selected.some((id) => !inventory.screens.some((s) => s.id === id)))
    throw Error("Unknown scenario");
  const id = new Date().toISOString().replace(/[:.]/g, "-");
  const root = path.resolve("local-artifacts/ui-baselines", id);
  fs.mkdirSync(root, { recursive: true });
  const revision = execFileSync("git", ["rev-parse", "HEAD"], {
    encoding: "utf8",
  }).trim();
  const fingerprintHash = crypto
    .createHash("sha256")
    .update(execFileSync("git", ["diff", "HEAD", "--", ".", "!test-results"]));
  for (const file of execFileSync(
    "git",
    ["ls-files", "--others", "--exclude-standard", "-z"],
    { encoding: "utf8" },
  )
    .split("\0")
    .filter(Boolean)
    .sort()) {
    fingerprintHash.update(file).update(fs.readFileSync(file));
  }
  const fingerprint = fingerprintHash.digest("hex");
  const meta = {
    title: "Pontora visual comparison",
    reference,
    candidate,
    revisions: {
      local: revision,
      demo: process.env.VISUAL_DEMO_REVISION || "unverified",
      production: process.env.VISUAL_PRODUCTION_REVISION || "unverified",
    },
    fingerprint,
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
module.exports = { permitted };
