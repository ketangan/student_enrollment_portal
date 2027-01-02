"""Account notices shown under the staff AppHeader, as Alerts (templates/ui/alert.html).

{% school_notices school billing_url as shell_notices %} lists, in order: the sales-demo strip, the
subscription payment state and the trial countdown (trial=False leaves the countdown out). Each
notice is a dict with variant, message and an optional single action, so every staff shell words
and colours them the same way.
"""
from django import template
from django.template.defaultfilters import date as format_date, pluralize
from django.utils import timezone

register = template.Library()


@register.simple_tag
def payment_workspace(user, school):
    from core.payments.requests import can_manage
    return bool(school and can_manage(user, school))


@register.simple_tag
def payment_readiness(user, school):
    from core.payments import requests
    from core.payments.accounts import recurring_checkout_configured
    if not payment_workspace(user, school):
        return ""
    if requests.request_sandbox(school) is False:
        return {"once": "Collection paused", "monthly": "Collection paused"}
    ready = requests.can_collect(user, school)
    return {
        "once": "Available" if ready else "Setup incomplete",
        "monthly": "Available" if ready and recurring_checkout_configured() else "Setup incomplete",
    }


@register.simple_tag(takes_context=True)
def school_notices(context, school, billing_url, trial=True):
    if school is None:
        return []
    notices = []
    if context.get("is_demo_session"):
        notices.append({"variant": "info", "message": (
            f"Built specifically for {school.display_name} · Programs configured · "
            "Enrollment workflows set up · Sample data loaded")})
    if school.is_payment_overdue:
        if school.is_payment_access_expired:
            notices.append({"variant": "danger", "message": "Subscription payment overdue. School access is paused.",
                            "action_url": billing_url, "action_label": "Review billing"})
        else:
            # Called outside a template, the filter gets no automatic local-time conversion.
            deadline = format_date(timezone.localtime(school.payment_grace_ends_at), "M j, Y, g:i A")
            notices.append({"variant": "warning",
                            "message": f"Subscription payment failed. Resolve it by {deadline} to keep access.",
                            "action_url": billing_url, "action_label": "Review billing"})
    request = context.get("request")
    superuser = bool(request and request.user.is_superuser)
    if trial and school.show_trial_banner and not superuser:
        days = school.trial_days_left
        if days > 0:
            notices.append({"variant": "warning",
                            "message": f"Trial ends in {days} day{pluralize(days)}. New submissions will stop after this.",
                            "action_url": billing_url,
                            "action_label": "View trial details" if school.subscription_checkout_paused else "Upgrade now"})
        else:
            notices.append({"variant": "danger", "message": "Your trial has expired. New submissions are paused.",
                            "action_url": billing_url, "action_label": "Upgrade to resume"})
    return notices
