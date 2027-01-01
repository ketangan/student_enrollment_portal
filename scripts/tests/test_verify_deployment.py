"""Exercise the complete command against synthetic HTTPS responses only."""
from email.message import Message
import json
from unittest.mock import Mock

import pytest

from scripts import verify_deployment as checks


SHA = "a" * 40
OLD = "b" * 40
TOKEN = "synthetic-only"
CSS = "/static/pontora/components.css?v=6"
LOGIN = f"""
<link rel="stylesheet" href="{CSS}">
<form method="post" action="/login/">
  <input name="csrfmiddlewaretoken" type="hidden" value="never-print">
  <input name="username" type="text">
  <input name="password" type="password">
  <button type="submit">Sign in</button>
</form>"""


def response(data=b"", kind="application/json", status=200, **headers):
    result = Mock(status=status)
    result.__enter__ = Mock(return_value=result)
    result.__exit__ = Mock(return_value=False)
    result.headers = Message()
    result.headers["Content-Type"] = kind
    for name, value in headers.items():
        result.headers[name] = value
    result.read.return_value = data
    return result


def deploy(revision=SHA, deploy_id="dep-1", status="live"):
    return response(json.dumps([{"deploy": {
        "commit": {"id": revision}, "status": status, "id": deploy_id,
    }}]).encode())


def pages():
    return [
        response(b'{"status":"ok"}', **{"Cache-Control": "no-store"}),
        response(LOGIN.encode(), "text/html"),
        response(b".pt-btn{}", "text/css"),
        *(response(status=302, Location="/login/?next=" + p) for p in checks.OPS_PATHS),
    ]


@pytest.fixture
def http(monkeypatch):
    for env in ("DEMO", "PRODUCTION"):
        monkeypatch.setenv(f"PONTORA_{env}_DEPLOY_READ_KEY", TOKEN)
        monkeypatch.setenv(f"PONTORA_{env}_WEB_ID", f"srv-{env.lower()}")
        monkeypatch.setenv(f"PONTORA_{env}_MAINTENANCE_ID", f"crn-{env.lower()}")
    queue, requests = [], []

    def connect(host, timeout):
        assert timeout > 0
        conn = Mock()
        def record(method, path, headers):
            assert headers.pop("User-Agent") == "Pontora-Release-Check/1"
            requests.append((host, method, path, headers))

        conn.request.side_effect = record
        conn.getresponse.side_effect = lambda: queue.pop(0)
        return conn

    monkeypatch.setattr(checks.http.client, "HTTPSConnection", connect)
    return queue, requests


@pytest.mark.parametrize(("environment", "origin"), [
    ("demo", "demo.mypontora.com"), ("production", "app.mypontora.com"),
])
def test_full_check_only_gets_expected_hosts_and_paths(http, capsys, environment, origin):
    queue, requests = http
    queue.extend([deploy(), deploy(), *pages(), deploy(), deploy()])
    assert checks.main([environment, "--sha", SHA]) == 0
    expected = [
        ("api.render.com", "GET", f"/v1/services/{kind}-{environment}/deploys?status=live&limit=2",
         {"Authorization": f"Bearer {TOKEN}"}) for kind in ("srv", "crn")
    ]
    public = [(origin, "GET", p, {}) for p in (
        "/healthz/", "/login/", CSS, "/ops/", "/ops/audit/", "/ops/schools/", "/ops/users/",
    )]
    assert requests == expected + public + expected
    output = capsys.readouterr().out
    assert TOKEN not in output and "never-print" not in output
    assert "Still manual" in output and SHA in output


def test_smoke_only_no_render_calls_or_revision_claim(http, capsys):
    queue, requests = http
    queue.extend(pages())
    assert checks.main(["demo", "--smoke-only"]) == 0
    assert len(requests) == 7
    assert all(host == "demo.mypontora.com" and not headers for host, _, _, headers in requests)
    assert "Deployment NOT verified" in capsys.readouterr().out


@pytest.mark.parametrize("args", [
    ["demo"], ["demo", "--sha", SHA[:7]], ["production", "--sha", SHA, "--wait"],
    ["demo", "--smoke-only", "--wait"], ["production", "--smoke-only", "--sha", SHA],
    ["arbitrary.example", "--smoke-only"],
])
def test_bad_invocation_never_connects(http, args):
    with pytest.raises(SystemExit) as error:
        checks.main(args)
    assert error.value.code == 2 and not http[1]


@pytest.mark.parametrize(("setting", "value"), [
    ("DEPLOY_READ_KEY", ""), ("WEB_ID", "srv-x/?other"), ("MAINTENANCE_ID", "srv-demo"),
])
def test_bad_environment_never_falls_back_to_demo(http, monkeypatch, setting, value):
    monkeypatch.setenv(f"PONTORA_PRODUCTION_{setting}", value)
    assert checks.main(["production", "--sha", SHA]) == 1
    assert not http[1]


@pytest.mark.parametrize("setting", ["WEB_ID", "MAINTENANCE_ID"])
@pytest.mark.parametrize("misconfigured", ["missing", "copied"])
def test_production_requires_distinct_demo_references(http, monkeypatch, setting, misconfigured):
    demo = "PONTORA_DEMO_" + setting
    if misconfigured == "missing":
        monkeypatch.delenv(demo)
    else:
        monkeypatch.setenv("PONTORA_PRODUCTION_" + setting, checks.os.environ[demo])
    assert checks.main(["production", "--sha", SHA]) == 1
    assert not http[1]


@pytest.mark.parametrize("bad", [
    deploy(OLD), deploy(status="deactivated"), deploy(deploy_id="untrusted\nfield"),
    response(b"[]"), response(b"[{}, {}]"), response(b"{}"), response(b"not JSON"),
    response(status=302, Location="https://other.example"), response(status=403), response(status=502),
])
def test_invalid_or_stale_maintenance_blocks_checks(http, bad):
    queue, requests = http
    queue.extend([deploy(), bad])
    assert checks.main(["production", "--sha", SHA]) == 1
    assert len(requests) == 2


def test_demo_waits_for_both_and_rechecks(http, monkeypatch):
    sleep = Mock()
    monkeypatch.setattr(checks.time, "sleep", sleep)
    http[0].extend([deploy(OLD), deploy(), deploy(), deploy(), *pages(), deploy(), deploy()])
    assert checks.main(["demo", "--sha", SHA, "--wait"]) == 0
    sleep.assert_called_once_with(15)


def test_demo_wait_times_out(http, monkeypatch):
    times = iter([0, 600])
    monkeypatch.setattr(checks.time, "monotonic", lambda: next(times))
    http[0].extend([deploy(), deploy(OLD)])
    assert checks.main(["demo", "--sha", SHA, "--wait"]) == 1


@pytest.mark.parametrize("replacement", [deploy(OLD), deploy(deploy_id="dep-2")])
def test_build_changed_during_smoke_is_not_verified(http, replacement):
    http[0].extend([deploy(), deploy(), *pages(), replacement, deploy()])
    assert checks.main(["demo", "--sha", SHA]) == 1


@pytest.mark.parametrize(("index", "bad"), [
    (0, response(b'{"status":"ok"}')),
    (0, response(b'{"status":"ok"}', **{"Cache-Control": "x-no-store"})),
    (0, response(b'{"status":"unavailable"}', **{"Cache-Control": "no-store"})),
    (0, response(status=503)),
    (1, response(b"Challenge", "text/html")),
    (1, response(LOGIN.replace("password", "other").encode(), "text/html")),
    (1, response(LOGIN.replace(CSS, "//other.example/style.css").encode(), "text/html")),
    (1, response(LOGIN.replace("/login/", "https://other.example/").encode(), "text/html")),
    (2, response(b"body{}", "text/css")),
    (2, response(b".pt-btn", "text/html")),
    (2, response(b"x" * 2_000_001, "text/css")),
    (3, response(status=200)),
    (4, response(status=302, Location="/login/")),
    (6, response(status=302, Location="https://other.example")),
])
def test_smoke_stops_on_first_mismatch(http, index, bad):
    queue, requests = http
    queue.extend([*pages()[:index], bad])
    assert checks.main(["demo", "--smoke-only"]) == 1
    assert len(requests) == index + 1


def test_does_not_log_request_errors(http, monkeypatch, capsys):
    monkeypatch.setattr(checks, "get", Mock(side_effect=OSError(TOKEN)))
    assert checks.main(["demo", "--sha", SHA]) == 1
    captured = capsys.readouterr()
    assert "UNVERIFIED" in captured.err
    assert TOKEN not in captured.out + captured.err
