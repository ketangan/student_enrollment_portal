"""Opt-in metadata-only diagnostics; never serialize provider payloads or errors."""
from contextlib import contextmanager
import json
import logging
import re
import time
import uuid

from django.conf import settings

logger = logging.getLogger("core.payments.square_diagnostics")
ERROR_CODES = frozenset({"UNAUTHORIZED", "ACCESS_TOKEN_EXPIRED", "ACCESS_TOKEN_REVOKED",
    "INVALID_ACCESS_TOKEN", "FORBIDDEN", "INSUFFICIENT_SCOPES", "NOT_FOUND", "BAD_REQUEST",
    "RATE_LIMITED", "INTERNAL_SERVER_ERROR", "SERVICE_UNAVAILABLE", "INTERNAL_ERROR",
    "INVALID_REQUEST_ERROR", "INVALID_VALUE", "MISSING_REQUIRED_PARAMETER",
    "DEVICE_NOT_FOUND", "DEVICE_OFFLINE", "CARD_DECLINED", "GENERIC_DECLINE",
    "INSUFFICIENT_FUNDS", "CARD_EXPIRED", "CVV_FAILURE", "ADDRESS_VERIFICATION_FAILURE"})
STATES = frozenset({"PENDING", "IN_PROGRESS", "CANCEL_REQUESTED", "CANCELED", "COMPLETED",
    "APPROVED", "FAILED", "PAIRED", "UNPAIRED", "EXPIRED"})


def error_codes(result):
    errors = result.get("errors", []) if isinstance(result, dict) else []
    if not isinstance(errors, list):
        return ["OTHER"]
    return sorted({e["code"] if isinstance(e, dict) and isinstance(e.get("code"), str)
                   and e["code"] in ERROR_CODES else "OTHER" for e in errors[:20]})


def endpoint(path):
    path = path.split("?", 1)[0]
    for pattern in (r"/oauth2/(token|token/status|revoke)", r"/locations", r"/payments",
                    r"/refunds", r"/devices/codes", r"/terminals/checkouts",
                    r"/terminals/checkouts/search", r"/terminals/actions"):
        if re.fullmatch(pattern, path):
            return path
    for base in ("/locations", "/payments", "/refunds", "/devices/codes",
                 "/terminals/checkouts", "/terminals/actions"):
        if re.fullmatch(re.escape(base) + r"/[^/]+", path):
            return base + "/:id"
        if re.fullmatch(re.escape(base) + r"/[^/]+/cancel", path):
            return base + "/:id/cancel"
    return "other"


@contextmanager
def trace(method, path, *, environment, profile_id=None):
    details = {}
    enabled = getattr(settings, "PAYMENTS_SQUARE_DIAGNOSTICS_ENABLED", False) is True
    start = time.monotonic() if enabled else 0
    outcome = "success"
    try:
        yield details
    except Exception:
        outcome = "rejected_or_failed"
        raise
    finally:
        if enabled:
            record = {"event": "square_request", "trace_id": uuid.uuid4().hex,
                "method": method if method in {"GET", "POST", "PUT", "DELETE"} else "other",
                "endpoint": endpoint(path), "environment": environment if environment in {"test", "live"} else "unknown",
                "outcome": outcome, "duration_ms": round((time.monotonic() - start) * 1000)}
            if type(profile_id) is int:
                record["profile_id"] = profile_id
            if type(details.get("http_status")) is int:
                record["http_status"] = details["http_status"]
            if details.get("state") in STATES:
                record["state"] = details["state"]
            if "error_codes" in details:
                record["error_codes"] = [c if c in ERROR_CODES else "OTHER" for c in details["error_codes"]]
            if details.get("failure_kind") in {"network", "invalid_json", "invalid_response"}:
                record["failure_kind"] = details["failure_kind"]
            try:
                logger.info("Square diagnostics %s", json.dumps(record, sort_keys=True))
            except Exception:
                # Optional diagnostics must never change a payment's outcome.
                pass
