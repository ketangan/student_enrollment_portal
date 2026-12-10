"""Account forms for staff pages, rendered with Pontora FormField markup."""
from django.contrib.auth.forms import PasswordChangeForm as DjangoPasswordChangeForm

from core.design_system.forms import PontoraFormRenderer


class PasswordChangeForm(DjangoPasswordChangeForm):
    default_renderer = PontoraFormRenderer
