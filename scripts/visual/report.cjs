const fs = require("node:fs"),
  path = require("node:path"),
  { spawnSync } = require("node:child_process");
const { compareControls } = require("./capture.cjs");
const escape = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
function classify(screen, a, b, changes, pixels, meta = {}) {
  if (a?.health === "failed" || b?.health === "failed")
    return {
      status: "failed",
      reason: "A page or essential request failed. This is not a visual match.",
    };
  const includesProduction = [
    a?.environment,
    b?.environment,
    meta.reference,
    meta.candidate,
  ].includes("production");
  if (
    (a || b) &&
    includesProduction &&
    (screen.requiresScheduling || screen.plushie)
  )
    return {
      status: "non-comparable",
      reason: screen.plushie
        ? "Plushie has no SBMC production counterpart; demo reference retained."
        : "Production scheduling is disabled; demo reference retained.",
    };
  if (!a || !b)
    return {
      status: "pending",
      reason:
        screen.pending ||
        (screen.role === "operator" && meta.accessNotes
          ? Object.entries(meta.accessNotes)
              .map(([env, note]) => `${env}: ${note}`)
              .join(" ")
          : "One or both environment captures are missing."),
    };
  if (a.health !== "captured" || b.health !== "captured")
    return {
      status: "non-comparable",
      reason: "Login, permissions or a missing screen prevented comparison.",
    };
  if (a.role !== b.role)
    return { status: "non-comparable", reason: "Roles differ." };
  if (
    screen.requiresScheduling &&
    (a.environment === "production" || b.environment === "production")
  )
    return {
      status: "non-comparable",
      reason:
        "Production scheduling is disabled; no equivalent production screen.",
    };
  if (
    screen.plushie &&
    (a.environment === "production" || b.environment === "production")
  )
    return {
      status: "non-comparable",
      reason: "Plushie demo is not an SBMC production counterpart.",
    };
  if (pixels.reason) return { status: "non-comparable", reason: pixels.reason };
  const stateDiff =
    screen.dataDependent &&
    JSON.stringify(a.structure) !== JSON.stringify(b.structure);
  if (stateDiff)
    return {
      status: "non-comparable",
      reason:
        "Record counts or calendar density differ. Control changes are retained below; pixel changes are not automatically regressions.",
    };
  return {
    status: changes.length || pixels.changedPixels ? "changed" : "unchanged",
    reason: changes.length
      ? "Application controls or layout differ. Review against approved changes."
      : pixels.changedPixels
        ? "Pixel changes need review; not automatically a regression."
        : "No differences detected in the captured viewport and control inventory.",
  };
}
function buildReport(root, inventory, meta) {
  const captures = fs
    .readdirSync(root)
    .filter((n) => /-(production|demo|local)\.json$/.test(n))
    .map((n) => JSON.parse(fs.readFileSync(path.join(root, n))));
  const rows = [];
  const python = process.env.VISUAL_PYTHON || path.resolve("venv/bin/python");
  const image = (req) => {
    const result = spawnSync(python, [path.join(__dirname, "image_diff.py")], {
      input: JSON.stringify({ root, ...req }),
      encoding: "utf8",
    });
    if (result.status !== 0)
      throw Error(result.stderr || "Image comparison failed");
    return JSON.parse(result.stdout);
  };
  for (const screen of inventory.screens)
    for (const viewport of Object.keys(inventory.viewports).filter(
      (v) => screen.plushie || !v.startsWith("tablet"),
    )) {
      const a = captures.find(
        (c) =>
          c.screen === screen.id &&
          c.viewportName === viewport &&
          c.environment === meta.reference,
      );
      const b = captures.find(
        (c) =>
          c.screen === screen.id &&
          c.viewportName === viewport &&
          c.environment === meta.candidate,
      );
      const changes = a && b ? compareControls(a, b) : [];
      let pixels = {};
      for (const c of [a, b].filter((c) => c?.image)) {
        if (!screen.redactTableRecords) c.masks = [];
        const prepared = image({ left: c });
        c.image = prepared.image;
        c.regionImages = prepared.regionImages;
      }
      if (a?.image && b?.image)
        pixels = image({
          left: a,
          right: b,
          filename: `${screen.id}-${viewport}-diff.png`,
        });
      rows.push({
        id: screen.id,
        title: screen.title,
        viewport,
        role: screen.role,
        state: screen.state,
        ...classify(screen, a, b, changes, pixels, meta),
        changes,
        pixels,
        reference: a,
        candidate: b,
      });
    }
  const report = {
    schema: 1,
    ...meta,
    generatedAt: new Date().toISOString(),
    rows,
    summary: rows.reduce(
      (n, r) => ((n[r.status] = (n[r.status] || 0) + 1), n),
      {},
    ),
  };
  fs.writeFileSync(
    path.join(root, "report.json"),
    JSON.stringify(report, null, 2),
  );
  const picture = (capture, label) =>
    capture?.image
      ? `<figure><figcaption>${escape(label)}: ${escape(capture.health)}</figcaption><a href="${escape(capture.image)}"><img loading="lazy" src="${escape(capture.image)}" alt="${escape(label)} reference screenshot"></a>${(capture.regionImages || []).map((region) => `<details><summary>${escape(region.name)}</summary><img loading="lazy" src="${escape(region.image)}" alt="${escape(region.name)}"></details>`).join("")}</figure>`
      : `<figure><figcaption>${escape(label)}: not captured</figcaption></figure>`;
  const findings = (meta.findings || [])
    .map(
      (f) =>
        `<tr><td>${escape(f.id)}</td><td>${escape(f.classification)}</td><td><strong>${escape(f.title)}</strong><p>${escape(f.evidence)}</p><p>${escape(f.action)}</p></td></tr>`,
    )
    .join("");
  const screenRows = rows
    .map(
      (r) => `
    <details id="${escape(r.id)}-${escape(r.viewport)}">
      <summary class="${escape(r.status)}">${escape(r.title)} / ${escape(r.viewport)}: ${escape(r.status)}</summary>
      <p>${escape(r.reason)} Role: ${escape(r.role)}. State: ${escape(r.state)}.</p>
      <div class="images">
        ${picture(r.reference, meta.reference)}${picture(r.candidate, meta.candidate)}
        ${r.pixels.image ? picture({ image: r.pixels.image, health: "highlighted pixel differences" }, "Diff") : ""}
      </div>
      <details><summary>${r.changes.length} control/layout differences</summary>
        <pre>${escape(JSON.stringify(r.changes, null, 2))}</pre>
      </details>
    </details>`,
    )
    .join("");
  const html = `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${escape(meta.title)}</title>
<style>
  *{box-sizing:border-box}body{font:14px system-ui,sans-serif;margin:24px;color:#17212b;background:#f7f8fa;letter-spacing:0}
  h1{font-size:24px}h2{font-size:18px}p{line-height:1.5}table{border-collapse:collapse;width:100%;background:white}
  td,th{text-align:left;padding:12px;border-bottom:1px solid #d7dce1;vertical-align:top;overflow-wrap:anywhere}
  .images{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}figure{margin:0;min-width:0}
  img{width:100%;height:auto;border:1px solid #ccd2d9}figcaption{font-weight:600;padding:10px 0}
  details{border-top:1px solid #ccd2d9;padding:10px 0}summary{cursor:pointer;font-weight:600;min-height:44px;align-content:center}
  .failed{color:#b42318}.pending,.non-comparable{color:#76510c}.changed{color:#174db0}
  code{overflow-wrap:anywhere}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px}
  .counts{display:flex;gap:16px;flex-wrap:wrap;padding:12px 0}.counts strong{font-size:18px}a{color:#174db0}
  @media(max-width:700px){body{margin:12px}.images{grid-template-columns:1fr}thead{display:none}tr,td{display:block}td{padding:8px 12px}tr{border-bottom:2px solid #d7dce1}}
</style></head><body>
<h1>${escape(meta.title)}</h1>
<p>${escape(meta.reference)} versus ${escape(meta.candidate)}. Not release approval.</p>
<div class="counts">${Object.entries(report.summary)
    .map(
      ([label, count]) =>
        `<span class="${escape(label)}"><strong>${count}</strong> ${escape(label)}</span>`,
    )
    .join("")}</div>
<details><summary>Revisions, configuration and coverage limits</summary>
  <p>${escape(meta.scope)}</p>
  <pre>${escape(JSON.stringify({ revisions: meta.revisions, configurations: meta.configurations, fingerprint: meta.fingerprint }, null, 2))}</pre>
</details>
<h2>Classified findings</h2>
<table><thead><tr><th>ID</th><th>Classification</th><th>Evidence and next action</th></tr></thead><tbody>${findings}</tbody></table>
<h2>Screen inventory</h2>${screenRows}
</body></html>`;
  fs.writeFileSync(path.join(root, "index.html"), html);
  return report;
}
module.exports = { classify, buildReport };
