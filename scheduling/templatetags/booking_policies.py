from django import template

from scheduling.booking_policies import notice

register = template.Library()


@register.simple_tag
def customer_presentation(school):
    from scheduling.customer_experience import presentation
    return presentation(school)


@register.inclusion_tag("scheduling/booking_policies.html")
def booking_policy(school, kind):
    return {"policy_notice": notice(school, kind)}
