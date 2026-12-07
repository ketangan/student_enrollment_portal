from django import template

register = template.Library()


@register.simple_tag(takes_context=True)
def local_visual_baselines(context):
    from core.views_visual_baselines import available

    request = context.get('request')
    return bool(request and request.user.is_superuser and available(request))
