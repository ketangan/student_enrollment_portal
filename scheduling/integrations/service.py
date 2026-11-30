"""Shared authorization for supported payment integrations."""
from scheduling.access import require_access


def access(user, slug):
    return require_access(user, slug, "setup.edit", capability="integrations")
