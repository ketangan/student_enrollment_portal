"""Exact Content-Security-Policy allowances for pages served under a strict policy.

``scheduling.views_family.private_page`` serves family and booking pages with
``default-src 'self'``. That blocks a school's own logo (usually on the school's
website) and the <style> element carrying its brand colour. Rather than loosen the
policy, the template tags that emit those record exactly what they emitted on the
request, and the strict policy admits only that: the logo's origin and the hash of
that one <style> element. Pages without a strict policy ignore the record.
"""
import base64
import hashlib
import re
from urllib.parse import urlsplit

HOST = re.compile(r"^[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?$")
ATTRIBUTE = "pontora_csp"
DIRECTIVES = ("img-src", "style-src")


def _record(request, directive, source):
    if request is None or not source:
        return
    request.__dict__.setdefault(ATTRIBUTE, {}).setdefault(directive, set()).add(source)


def style_hash(css):
    return "'sha256-" + base64.b64encode(hashlib.sha256(css.encode()).digest()).decode() + "'"


def record_style(request, css):
    """Allow one <style> element whose text is exactly ``css``."""
    _record(request, "style-src", style_hash(css))


def image_source(url):
    """The CSP source that admits ``url``: an https origin or data:. None for same-origin
    paths (already allowed) and for anything else, which a strict page then blocks."""
    if not isinstance(url, str):
        return None
    if url.startswith("data:image/"):
        return "data:"
    try:
        parts = urlsplit(url)
        host, port = (parts.hostname or ""), parts.port
    except ValueError:
        return None
    # The source goes into a response header: admit only a plain DNS name and port.
    if parts.scheme != "https" or parts.username or parts.password or not HOST.match(host):
        return None
    return f"https://{host}" + (f":{port}" if port else "")


def record_image(request, url):
    _record(request, "img-src", image_source(url))


def extend(policy, request):
    """``policy`` plus the img-src and style-src sources recorded while rendering."""
    allowed = getattr(request, ATTRIBUTE, None) or {}
    for directive in DIRECTIVES:
        if allowed.get(directive):
            policy += f"; {directive} 'self' " + " ".join(sorted(allowed[directive]))
    return policy
