"""The customer page frame (CustomerHeader/CustomerFooter) and the strict-policy allowances it records."""
import base64
import hashlib
import re
from types import SimpleNamespace

import pytest
from django.template import Context, Template
from django.template.loader import render_to_string
from django.test import Client, RequestFactory

from core import csp
from scheduling import customer_experience
from scheduling.tests.test_lessons import music, url  # noqa: F401  (fixture)

pytestmark = pytest.mark.django_db

BRANDED = {"branding": {"tokens": {"brand": "#2f6f5e", "on_brand": "#ffffff"}}}


def directives(header):
    return dict((part.strip().split(" ", 1) + [""])[:2] for part in header.split(";"))


@pytest.mark.parametrize("value,source", [
    ("https://school.example/wp/logo.png", "https://school.example"),
    ("https://CDN.School.example:8443/logo.png?v=1&x=2", "https://cdn.school.example:8443"),
    ("data:image/png;base64,AAAA", "data:"),
    ("/static/demo/logo.png", None),
    ("http://school.example/logo.png", None),
    ("https://user:pw@school.example/logo.png", None),
    ("https://a;script-src *.example/logo.png", None),
    ("https://[::1/logo.png", None),
    ("javascript:alert(1)", None),
    ("", None),
    (None, None),
])
def test_image_source_admits_only_a_plain_https_origin_or_data(value, source):
    assert csp.image_source(value) == source


def test_extend_adds_only_what_was_recorded_and_keeps_existing_directives():
    request = RequestFactory().get("/")
    assert csp.extend("default-src 'self'", request) == "default-src 'self'"
    csp.record_image(request, "https://school.example/logo.png")
    csp.record_image(request, "https://school.example/other.png")
    csp.record_style(request, ":root{--pt-brand:#2f6f5e}")
    policy = directives(csp.extend("default-src 'self'; form-action 'self' https://checkout.stripe.com", request))
    assert policy["form-action"] == "'self' https://checkout.stripe.com"
    assert policy["img-src"] == "'self' https://school.example"
    digest = base64.b64encode(hashlib.sha256(b":root{--pt-brand:#2f6f5e}").digest()).decode()
    assert policy["style-src"] == f"'self' 'sha256-{digest}'"


def test_style_tags_record_the_exact_text_they_emit():
    request = RequestFactory().get("/")
    html = Template("{% load pontora %}{% pt_backdrop_style colour %}{% pt_backdrop_style bad %}").render(
        Context({"request": request, "colour": "#20A020", "bad": "red;}body{display:none"}))
    css = re.fullmatch(r"<style data-pontora>(.*)</style>", html).group(1)
    assert css == ".pt-appbar__backdrop{background-color:#20a020}"
    assert request.pontora_csp == {"style-src": {csp.style_hash(css)}}


def test_capture_lets_the_deepest_child_block_feed_a_component():
    # workshop_followup -> party_inquiry -> public_base: the deepest public_home wins, escaped once.
    from django.template import engines
    engine = engines["django"].engine
    parent = engine.from_string("{% load pontora %}{% pt_capture as home %}{% block home %}/a{% endblock %}"
                                "{% endpt_capture %}[{{ home }}]")
    middle = engine.from_string("{% extends parent %}{% block home %}/b{% endblock %}")
    child = engine.from_string("{% extends middle %}{% block home %}/c?x=1&amp;y={{ y }}{% endblock %}")
    assert child.render(Context({"parent": parent, "middle": middle, "y": "<"})) == "[/c?x=1&amp;y=&lt;]"
    assert middle.render(Context({"parent": parent})) == "[/b]"


def test_customer_logo_prefers_the_booking_experience_logo():
    school = SimpleNamespace(slug="s", logo_url="https://school.example/logo.png")
    assert customer_experience.customer_logo(school, {"logo": "/static/x.png"}) == "/static/x.png"
    assert customer_experience.customer_logo(school, {}) == "https://school.example/logo.png"
    assert customer_experience.customer_logo(None, {}) == ""


@pytest.mark.parametrize("raw,plain", [({}, True), (BRANDED, False)])
def test_bar_is_plain_white_without_a_brand_colour(monkeypatch, raw, plain):
    monkeypatch.setattr(customer_experience, "load_school_config", lambda slug: SimpleNamespace(raw=raw))
    school = SimpleNamespace(slug="s", logo_url="")
    shell = customer_experience.presentation(school)
    html = render_to_string("ui/customer_header.html", {"shell": shell, "home_url": "/home/", "name": "Harbor Strings"})
    assert ('class="pt-brandbar pt-brandbar--plain"' in html) == plain
    assert '<a class="pt-brandbar__logo" href="/home/"><span class="pt-brandbar__name">Harbor Strings</span></a>' in html
    no_link = render_to_string("ui/customer_header.html", {"shell": shell, "name": "Harbor Strings"})
    assert '<div class="pt-brandbar__logo">' in no_link and "<a " not in no_link


def test_strict_family_page_shows_school_logo_and_brand_under_exact_policy(music, monkeypatch):
    school = music["profile"].school
    school.logo_url = "https://school.example/uploads/logo.png"
    school.save(update_fields=["logo_url"])
    monkeypatch.setattr(customer_experience, "load_school_config", lambda slug: SimpleNamespace(raw=BRANDED))
    response = Client().get(url(music, "family_entry"))
    html = response.content.decode()
    assert response.status_code == 200
    assert f'<img src="https://school.example/uploads/logo.png" alt="{school}">' in html
    assert "pontora-wordmark" not in html and "Powered by Pontora" in html
    style = re.search(r"<style data-pontora>(:root\{[^<]*)</style>", html).group(1)
    policy = directives(response["Content-Security-Policy"])
    assert policy["default-src"] == "'self'" and policy["form-action"] == "'self'"
    assert policy["img-src"] == "'self' https://school.example"
    assert policy["style-src"] == f"'self' {csp.style_hash(style)}"


def test_strict_page_without_logo_or_brand_keeps_the_original_policy(music):
    response = Client().get(url(music, "family_entry"))
    assert response["Content-Security-Policy"] == (
        "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
    assert 'class="pt-brandbar pt-brandbar--plain"' in response.content.decode()
