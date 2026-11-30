"""
Demo views — serve school-specific integration demo pages.

URL structure:
  /demo/<demo-slug>/               → index listing all demo options
  /demo/<demo-slug>/<demo-name>/   → individual demo page

No authentication required (these are public sales demos).
New school demo = add an entry to DEMO_REGISTRY + templates in templates/demo/<dir>/.
"""
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse

DEMO_REGISTRY = {
    "brigitte-demo": {
        "school_slug": "learn-french-with-brigitte",
        "template_dir": "demo/configured",
        "demos": ["dedicated-page", "modal", "bottom-section", "link-out", "standalone-form"],
        "configured": True,
    },
    "plushumi": {
        "template_dir": "demo/plushumi",
        "demos": [],  # Standalone storyboard; no enrollment form or school record.
    },
    "ymla-demo": {
        "school_slug": "young-minds-la",
        "template_dir": "demo/ymla",
        "demos": ["dedicated-page", "modal", "bottom-section", "link-out", "standalone-form"],
    },
    "enrollment-demo": {
        "school_slug": "enrollment-request-demo",
        "template_dir": "demo/enrollment-demo",
        "demos": ["dedicated-page", "modal", "bottom-section", "link-out"],
    },
    "duc-learning-center-demo": {
        "school_slug": "duc-learning-center",
        "template_dir": "demo/duc",
        "demos": ["dedicated-page", "modal", "bottom-section", "link-out", "standalone-form"],
    },
    "bhg-demo": {
        "school_slug": "beverly-hills-gymnastics",
        "template_dir": "demo/bhg",
        "demos": ["dedicated-page", "modal", "bottom-section", "link-out", "standalone-form"],
    },
    "sbmc-demo": {
        "school_slug": "south-bay-music",
        "template_dir": "demo/sbmc",
        "demos": ["dedicated-page", "modal", "bottom-section", "link-out", "standalone-form"],
    },
    "wfm-demo": {
        "school_slug": "world-famed-masters",
        "template_dir": "demo/wfm",
        "demos": ["dedicated-page", "modal", "bottom-section", "link-out", "standalone-form"],
    },
    "kidworks-demo": {
        "school_slug": "kidworks-childrens-center",
        "template_dir": "demo/kw",
        "demos": ["dedicated-page", "modal", "bottom-section", "link-out", "standalone-form"],
    },
}


def configured_context(config):
    """Optional school-owned content for integration examples using a shared layout."""
    if not config.get("configured"):
        return {}
    from core.services.config_loader import load_school_config
    school_config = load_school_config(config["school_slug"])
    if school_config is None:
        raise Http404
    return {"demo_school": school_config.raw.get("demo", {}),
            "school_website_url": school_config.raw.get("school", {}).get("website_url", ""),
            "branding": school_config.branding, "school_slug": config["school_slug"]}


def demo_index(request, demo_slug):
    config = DEMO_REGISTRY.get(demo_slug)
    if not config:
        raise Http404
    from core.services.url_builder import demo_url
    return render(request, f"{config['template_dir']}/index.html", {
        "demo_slug": demo_slug,
        "base_url": demo_url(f"/demo/{demo_slug}/"),
        **configured_context(config),
    })


def demo_detail(request, demo_slug, demo_name):
    config = DEMO_REGISTRY.get(demo_slug)
    if not config or demo_name not in config["demos"]:
        raise Http404
    school_slug = config["school_slug"]
    from core.services.url_builder import app_reverse, request_reverse
    form_url = (request_reverse(request, "apply", kwargs={"school_slug": school_slug})
                if config.get("configured") else app_reverse("apply", kwargs={"school_slug": school_slug}))
    return render(request, f"{config['template_dir']}/{demo_name}.html", {
        "form_url": form_url,
        "embed_form_url": form_url + "?embed=1",
        "demo_slug": demo_slug,
        "demo_name": demo_name,
        **configured_context(config),
    })
