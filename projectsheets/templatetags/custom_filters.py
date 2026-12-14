import re

from django import template
from django.template.defaultfilters import linebreaks
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from projectsheets.rich_text import render_rich_text

register = template.Library()
UNHYPHENATED_TOKEN = re.compile(
    r"(?i)(?:\b(?:https?://|www\.)[^\s<>]+|"
    r"[\w.!#$%&'*+/=?^`{|}~-]+@[\w-]+(?:\.[\w-]+)+)"
)

@register.filter
def split_lines(value):
    if value:
        return [line.strip() for line in value.splitlines() if line.strip()]
    return []


@register.filter
def linebreaks_no_hyphenation(value):
    formatted = str(linebreaks(str(value), autoescape=True))
    protected = UNHYPHENATED_TOKEN.sub(
        lambda match: str(
            format_html('<span class="no-hyphen">{}</span>', mark_safe(match.group(0)))
        ),
        formatted,
    )
    return mark_safe(protected)


@register.filter
def rich_text(value):
    return render_rich_text(value)