# Pontora design system in code

The visual reference is the **Pontora Design System** artifact
(https://claude.ai/artifact/HE6YdB9pTVMvXrMEmr1HQn): components, usage rules and the
old-to-new class mapping. This page explains how product code uses it. A live
gallery rendered by the real templates and CSS is at **`/ops/design-system/`**
(Ops access).

## Pieces

| Piece | Where | Notes |
|---|---|---|
| Tokens (source) | `core/design_system/tokens.json` | Base (staff) theme only. Never add a school here. |
| Tokens (CSS) | `static/pontora/tokens.css` | Generated: `python manage.py design_system build`. Every name starts `--pt-`. |
| Components | `static/pontora/components.css` | Every selector starts with a `pt-` class, so it changes nothing until markup opts in. |
| School brand values | school YAML `branding.tokens` and `branding.fonts` | Emitted by `{% pontora_brand school %}`; validated, see below. |
| Template tags | `{% load pontora %}` | `pontora_tokens`, `pontora_components`, `pontora_brand`, `pt_icon`, `pt_dialog` |
| Partials | `templates/ui/` | `alert.html`, `dialog.html` (via `pt_dialog`), `forms/` |
| Forms | `core/design_system/forms.py` | `default_renderer = PontoraFormRenderer` on a form renders FormField markup |
| Dialog behaviour | `static/pontora/dialog.js` | `data-pt-dialog-open="id"` opens, `data-pt-dialog-close` closes |
| Icons | `core/design_system/icons/` | Approved Lucide subset (ISC). `{% pt_icon "trash-2" %}`, `size="sm"` for 16px |

## Using it on a page

```django
{% load pontora %}
<head>{% pontora_tokens %}{% pontora_components %}{% pontora_brand school %}</head>
<body class="pt-page">
  <button class="pt-btn pt-btn--primary">{% pt_icon "plus" %}Add material</button>
  {% include "ui/alert.html" with variant="danger" message=error %}
  {% pt_dialog "cancel-booking" title="Cancel this booking?" danger=True %}
    <p>The family is emailed.</p>
  {% pt_dialog_footer %}
    <button class="pt-btn pt-btn--secondary" type="button" data-pt-dialog-close autofocus>Keep booking</button>
    <button class="pt-btn pt-btn--danger" type="submit" form="cancel-form">Cancel booking</button>
  {% endpt_dialog %}
  <script defer src="{% static 'pontora/dialog.js' %}"></script>
</body>
```

`pontora_brand` must come after `pontora_tokens`. Destructive actions always go through a
danger dialog with `autofocus` on the safe button.

## School brand values (YAML)

```yaml
branding:
  tokens:            # allowed: brand, brand_soft, brand_selected, brand_strong, on_brand, accent,
    brand: "#ff8a92" #   accent_hover, accent_soft, on_accent, link, focus, step_done, font_family
    on_brand: "#252525"
    font_family: "Jakarta, Arial, sans-serif"
  fonts:             # static files the font_family needs
    - {family: Jakarta, src: demo/plushumi/assets/regular.ttf, weight: 400}
```

Colours must be `#rrggbb`; font stacks are plain names; font files must be static
files. Invalid values are dropped and logged, and `core/tests/test_design_system.py`
rejects them in every repository config, including on-brand and focus contrast.

`branding.tokens` styles Pontora-hosted pages (booking, parties). It is a different
setting from `branding.theme` / `branding.custom_css`, which style the **embedded
enrollment and trial forms** to match each school's own website. Those forms are
deliberately outside the design system.

## Enforcement (CI)

`core/tests/test_design_system.py` runs `core/design_system/audit.py` against
`core/design_system/baseline.json`:

- **Ratchet.** Per file it counts inline `style=""` (custom-property-only styles such as
  `style="--pct:40%"` are allowed), `<style>` blocks, colour literals outside
  `tokens.css`, JavaScript that sets styles, and retired classes (`LEGACY_CLASSES`).
  A count may only go down; new files start at zero.
- **Dead code.** Unreferenced static files and templates, and `pt-` classes that no
  product template uses yet (`unadopted_class`). Debt only ever shrinks.
- Paying down debt fails the test until the baseline is tightened, so it can't grow back:

```
python manage.py design_system audit            # report
python manage.py design_system audit --tighten  # after removing debt; refuses if any grew
python manage.py design_system check            # tokens.css matches tokens.json
```

Outside the rules on purpose: embedded enrollment/trial/family-status forms and their
stylesheets (`forms.css`, `static/schools/`), email bodies, demo website mocks under
`templates/demo/` and `static/demo/`, and third-party code. The list lives in
`audit.EXEMPT`; extend it only for the same reasons.

## Migrating a screen

1. Replace markup with `pt-` components; put `pt-page` on `<body>` once the whole shell is migrated.
2. Delete the old CSS rules (and files) whose last user went away, in the same change.
3. Add retired class names to `LEGACY_CLASSES` so they cannot return.
4. Run `design_system audit --tighten` and commit the smaller baseline.
5. Compare before and after for every affected screen in `tests/visual/inventory.json`.
