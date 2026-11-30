from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .integrations import square_connection
from .integrations.square_terminals import context as terminal_context
from .views import _context


@never_cache
@login_required
@require_GET
def index(request, school_slug):
    profile, role = square_connection.access(request, school_slug)
    context = _context(request, profile, role, "integrations")
    context["square"] = square_connection.context(request, profile)
    context.update(terminal_context(profile))
    return render(request, "scheduling/integrations/index.html", context)
