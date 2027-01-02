"""Prove the checks reject known regressions, not just the screens we have today."""
import os
from pathlib import Path

import pytest

from testing.browser import assert_design, inspect_design


@pytest.mark.browser
@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(os.environ.get("PONTORA_BROWSER_QA") != "1", reason="Browser stage")
def test_rendered_design_guard(browser_page):
    page = browser_page
    page.set_content("""
        <!doctype html>
        <body class="pt-page">
          <label class="pt-label">Amount</label><input class="pt-input">
          <div class="records-search">
            <form class="pt-search"><button class="pt-btn">Search</button></form>
            <div class="student-tags__picker"><button class="pt-btn">Tags</button></div>
          </div>
          <div class="pt-card"><header class="pt-card__header"><h2 class="pt-title-3">Bill</h2></header></div>
          <section class="pt-card"><h3 class="pt-overline">Summary</h3></section>
          <input class="pt-input" disabled><a class="pt-title-3 pt-link" href="#">Booking</a>
          <div class="pt-btn-group"><button class="pt-btn">Save</button><button class="pt-btn">Cancel</button></div>
          <dl class="pt-dl"><dt>Student</dt><dd>A</dd><dt>Payer</dt><dd>B</dd></dl>
          <table class="pt-table"><thead><tr><th>Amount</th></tr></thead><tbody><tr><td>10</td></tr></tbody></table>
          <div class="pt-summary pt-summary--full"><dl><div><dt>Price</dt><dd>10</dd></div>
            <div class="pt-summary__total"><dt>Paid</dt><dd>10</dd></div></dl></div>
          <dialog class="pt-dialog" open><div class="pt-dialog__body">Details</div></dialog>
          <p>teacher@example.test</p>
        </body>
    """)
    styles = Path(__file__).resolve().parents[2] / "static/pontora"
    for sheet in ("tokens.css", "components.css"):
        page.add_style_tag(path=styles / sheet)
    page.add_style_tag(path=styles.parent / "school_admin/records.css")
    page.add_style_tag(path=styles.parent / "scheduling/admin-theme.css")
    page.locator("body").evaluate("el => el.classList.add('booking-admin')")
    assert_design(page, "label", "button", "field", "detail value", "card heading", "table heading",
                  "summary", "total", "dialog body", payments=True)
    page.evaluate("document.body.insertAdjacentHTML('beforeend', '<dialog>Test mode</dialog>')")
    assert_design(page, "label")  # Provider safety notices outside Payments are legitimate.
    assert inspect_design(page, payments=True)["issues"] == ["copy: test-only wording"]

    # Break the second value, not the first. Even an otherwise unchanged screen must fail.
    page.add_style_tag(content="""
        .pt-overline { text-transform: none; }
        .pt-input:disabled { color: transparent; }
        .pt-title-3.pt-link { font-weight: 300; }
        .pt-label { color: transparent; font-weight: 400; }
        .pt-dl dd:last-child { font-size: 16px; }
        .pt-card { padding: 1px; }
        .pt-btn-group .pt-btn:last-child { transform: translateY(4px); }
        .student-tags__picker .pt-btn { height: 52px; }
        .pt-input { min-height: 30px; }
        .pt-table thead th { font-size: 9px; padding-top: 0; }
        .pt-table tbody td { color: transparent; }
        .pt-table td, .pt-dl dt, .pt-summary dd { font-size: 10px; }
        .pt-dialog__body { padding: 7px; }
    """)
    page.locator("h2").evaluate("el => el.className = 'pt-title-2'")
    issues = inspect_design(page, ["dialog footer"], payments=True)["issues"]
    for expected in ("label: color", "label: fontWeight", "detail value: fontSize",
                     "card heading: textTransform", "section heading: fontWeight", "field: color",
                     "card: padding", "card heading: fontSize", "actions: misaligned controls in pt-btn-group",
                     "actions: misaligned controls in records-search",
                     "field: minHeight", "table heading: fontSize", "copy: test-only",
                     "summary: fontSize", "total: fontSize", "dialog body: padding",
                     "table cell: fontSize", "table cell: color", "table heading: paddingTop",
                     "detail label: fontSize", "missing component: dialog footer"):
        assert any(issue.startswith(expected) for issue in issues), (expected, issues)
