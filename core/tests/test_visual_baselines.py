import json

import pytest
from django.http import Http404
from django.test import RequestFactory
from django.contrib.auth.models import User

from core import views_visual_baselines as views


@pytest.fixture
def evidence(tmp_path, monkeypatch, settings):
    settings.DEBUG = True
    settings.ALLOWED_HOSTS = ['127.0.0.1', 'demo.mypontora.com']
    monkeypatch.setattr(views, 'root', lambda: tmp_path)
    folder = tmp_path / 'run-1'
    folder.mkdir()
    (folder / 'report.json').write_text(json.dumps({
        'title': 'Baseline', 'generatedAt': '2026-12-06', 'summary': {},
        'rows': [{'reference': {'image': 'safe.png'}}],
    }))
    (folder / 'index.html').write_text('<h1>Baseline</h1>')
    (folder / 'safe.png').write_bytes(b'PNG')
    (folder / 'private.jpg').write_bytes(b'not approved')
    return folder


def request(host='127.0.0.1', remote='127.0.0.1', superuser=True):
    req = RequestFactory().get('/ops/ui-baselines/', HTTP_HOST=host, REMOTE_ADDR=remote)
    req.user = User(pk=1, username='baseline-operator', is_superuser=superuser)
    return req


@pytest.mark.django_db
def test_local_report(evidence):
    response = views.index(request())
    assert response.status_code == 200
    assert b'Baseline' in response.content
    assert response['Cache-Control'] == 'private, no-store'
    assert b'href="/ops/design-system/">Design system gallery' in response.content


@pytest.mark.parametrize('host,remote', [('demo.mypontora.com', '127.0.0.1'), ('127.0.0.1', '10.0.0.2')])
def test_hosted_or_remote_denied(evidence, host, remote):
    with pytest.raises(Http404):
        views.index(request(host, remote))


def test_debug_off_denied(evidence, settings):
    settings.DEBUG = False
    with pytest.raises(Http404):
        views.index(request())


def test_non_operator_denied(evidence):
    assert views.index(request(superuser=False)).status_code == 302


@pytest.mark.django_db
def test_asset_policy(evidence):
    response = views.asset(request(), 'run-1', 'safe.png')
    assert response.status_code == 200
    assert "default-src 'none'" in response['Content-Security-Policy']
    response.close()
    for filename in ['private.jpg', 'report.json', '../secret.png']:
        with pytest.raises(Http404):
            views.asset(request(), 'run-1', filename)


def test_symlink_escape_denied(evidence, tmp_path):
    outside = tmp_path / 'outside.png'
    outside.write_bytes(b'secret')
    (evidence / 'safe.png').unlink()
    (evidence / 'safe.png').symlink_to(outside)
    with pytest.raises(Http404):
        views.asset(request(), 'run-1', 'safe.png')


def test_post_rejected(evidence):
    req = request()
    req.method = 'POST'
    assert views.index(req).status_code == 405
