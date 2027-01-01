"""Read-only release checks. No Django initialization, login, deploy or job trigger."""
import argparse
import http.client
from html.parser import HTMLParser
import json
import os
import re
import sys
import time


HOSTS = {"demo": "demo.mypontora.com", "production": "app.mypontora.com"}
OPS_PATHS = ("/ops/", "/ops/audit/", "/ops/schools/", "/ops/users/")
CSS_PATH = re.compile(r"/static/pontora/components(?:\.[a-f0-9]+)?\.css(?:\?v=[A-Za-z0-9_-]+)?")
SHA = re.compile("[0-9a-f]{40}")


class Unverified(Exception):
    """Only safe, fixed messages belong in the release output."""


def get(host, path, *, status=200, content_type=None, headers=None):
    # A fresh HTTPS connection neither follows redirects nor carries cookies forward.
    conn = http.client.HTTPSConnection(host, timeout=12)
    try:
        conn.request("GET", path, headers={"User-Agent": "Pontora-Release-Check/1", **(headers or {})})
        with conn.getresponse() as response:
            if response.status != status:
                raise Unverified(f"unexpected HTTP {response.status}")
            if content_type is None:
                return response.headers, b""
            if response.headers.get_content_type() != content_type:
                raise Unverified("unexpected content type")
            data = response.read(2_000_001)
            if len(data) > 2_000_000:
                raise Unverified("response too large")
            return response.headers, data
    finally:
        conn.close()


class LoginForm(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_login = False
        self.ready = False
        self.css = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "link" and a.get("rel") == "stylesheet" and CSS_PATH.fullmatch(a.get("href") or ""):
            self.css = a["href"]
        if tag == "form":
            self.in_login = (a.get("method") or "").lower() == "post" and a.get("action") == "/login/"
            self.controls = set()
        if self.in_login and "disabled" not in a:
            self.controls.add((tag, a.get("name"), a.get("type")))

    def handle_endtag(self, tag):
        if tag == "form" and self.in_login:
            self.ready = {
                ("input", "username", "text"),
                ("input", "password", "password"),
                ("input", "csrfmiddlewaretoken", "hidden"),
                ("button", None, "submit"),
            } <= self.controls
            self.in_login = False


def smoke(host):
    print("Checking database health")
    headers, data = get(host, "/healthz/", content_type="application/json")
    directives = {part.strip().lower() for part in headers.get("Cache-Control", "").split(",")}
    if json.loads(data) != {"status": "ok"} or "no-store" not in directives:
        raise Unverified("health or cache policy mismatch")

    print("Checking sign-in controls")
    form = LoginForm()
    form.feed(get(host, "/login/", content_type="text/html")[1].decode())
    form.close()
    if not form.ready:
        raise Unverified("missing sign-in controls")

    print("Checking linked stylesheet")
    if not form.css or b".pt-btn" not in get(host, form.css, content_type="text/css")[1]:
        raise Unverified("missing shared button styles")

    for path in OPS_PATHS:
        print(f"Checking signed-out redirect for {path}")
        headers, _ = get(host, path, status=302)
        if headers.get("Location") != "/login/?next=" + path:
            raise Unverified("unexpected redirect destination")


def live_deploy(service_id, token):
    _, data = get(
        "api.render.com", f"/v1/services/{service_id}/deploys?status=live&limit=2",
        content_type="application/json", headers={"Authorization": f"Bearer {token}"},
    )
    rows = json.loads(data)
    if not isinstance(rows, list) or len(rows) != 1:
        raise Unverified("expected exactly one live deployment")
    deploy = rows[0]["deploy"]
    revision = deploy["commit"]["id"]
    if (deploy["status"] != "live" or not SHA.fullmatch(revision)
            or not re.fullmatch("dep-[a-z0-9]+", deploy["id"])):
        raise Unverified("invalid live deployment metadata")
    return revision, deploy["id"]


def service_ids(environment):
    prefix = "PONTORA_" + environment.upper()
    services = {
        "web": os.environ.get(prefix + "_WEB_ID", ""),
        "maintenance": os.environ.get(prefix + "_MAINTENANCE_ID", ""),
    }
    if not (re.fullmatch("srv-[a-z0-9]+", services["web"])
            and re.fullmatch("crn-[a-z0-9]+", services["maintenance"])):
        raise Unverified(f"configure both {prefix} service IDs")
    return services


def verify(environment, expected, wait):
    services = service_ids(environment)
    # Demo usually already has the target build. Never accept its IDs as production evidence.
    if environment == "production":
        demo = service_ids("demo")
        if any(services[role] == demo[role] for role in services):
            raise Unverified("production and demo must use different services")
    token = os.environ.get(f"PONTORA_{environment.upper()}_DEPLOY_READ_KEY")
    if not token:
        raise Unverified(f"missing {environment} deployment read key")

    def snapshot():
        result = {}
        for role, service_id in services.items():
            print(f"Checking {environment} {role}", flush=True)
            revision, deploy_id = live_deploy(service_id, token)
            print(f"{role}: {deploy_id} live {revision}")
            result[role] = (revision, deploy_id)
        return result

    deadline = time.monotonic() + (600 if wait else 0)
    before = snapshot()
    while any(rev != expected for rev, _ in before.values()):
        if time.monotonic() >= deadline:
            raise Unverified("expected revision is not live on both services")
        time.sleep(15)
        before = snapshot()
    smoke(HOSTS[environment])
    if snapshot() != before:
        raise Unverified("deployment changed during checks")
    print(f"{environment}: both configured builds match {expected}; seven anonymous checks passed.")
    print("Still manual: next scheduled run and release-specific business checks.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("environment", choices=HOSTS)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--sha", help="Full, approved commit to verify")
    mode.add_argument("--smoke-only", action="store_true", help="No deployment evidence")
    parser.add_argument("--wait", action="store_true", help="Wait up to ten minutes for demo builds")
    args = parser.parse_args(argv)
    if args.wait and (args.environment != "demo" or args.smoke_only):
        parser.error("--wait requires demo and --sha")
    if args.sha is not None and not SHA.fullmatch(args.sha):
        parser.error("supply a full 40-character lowercase commit SHA")

    try:
        if args.smoke_only:
            smoke(HOSTS[args.environment])
            print(f"{args.environment}: seven anonymous checks passed. Deployment NOT verified.")
        else:
            verify(args.environment, args.sha, args.wait)
        return 0
    except Unverified as error:
        print(f"UNVERIFIED: {error}", file=sys.stderr)
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, RecursionError):
        # Do not dump response bodies, headers or request exceptions into release logs.
        print("UNVERIFIED: network error or invalid response", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
