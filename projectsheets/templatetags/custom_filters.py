from django import template

register = template.Library()

@register.filter
def split_lines(value):
    if value:
        return [line.strip() for line in value.splitlines() if line.strip()]
    return []