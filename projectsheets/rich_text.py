import html
import re

import nh3
from django.utils.html import strip_tags
from django.utils.safestring import mark_safe

RICH_TEXT_FIELDS = (
    "performance_short",
    "task_description",
    "performance_description",
    "tech_value_header",
    "tech_value_text",
)

RICH_TEXT_TAGS = {
    "p",
    "br",
    "strong",
    "b",
    "em",
    "i",
    "u",
    "ol",
    "ul",
    "li",
    "span",
}
RICH_TEXT_CLASSES = {
    "ql-align-left",
    "ql-align-center",
    "ql-align-right",
    "ql-align-justify",
    *(f"ql-indent-{level}" for level in range(1, 9)),
}
RICH_TEXT_CLASSES_BY_TAG = {
    tag: RICH_TEXT_CLASSES for tag in ("p", "ol", "ul", "li", "span")
}
RICH_TEXT_HTML_START = re.compile(r"^\s*<(?:p|br|ol|ul|li)\b", re.IGNORECASE)
PARAGRAPH_BREAKS = re.compile(r"\n[ \t]*\n+")
EMPTY_HTML_ENTITIES = re.compile(r"[\s\u00a0]+")
NONBREAKING_SPACE_ENTITIES = re.compile(
    r"&(?:nbsp|NonBreakingSpace);|&#0*160;|&#x0*a0;", re.IGNORECASE
)


def _normalize_nonbreaking_spaces(value):
    return NONBREAKING_SPACE_ENTITIES.sub(" ", value).replace("\u00a0", " ")


def _legacy_text_to_html(value):
    normalized = _normalize_nonbreaking_spaces(
        str(value).replace("\r\n", "\n").replace("\r", "\n")
    ).strip()
    if not normalized:
        return ""

    paragraphs = PARAGRAPH_BREAKS.split(normalized)
    return "".join(
        f"<p>{'<br>'.join(html.escape(line, quote=False) for line in paragraph.splitlines())}</p>"
        for paragraph in paragraphs
    )


def sanitize_rich_text(value):
    if value is None or value == "":
        return ""

    source = str(value)
    if not RICH_TEXT_HTML_START.match(source):
        return _legacy_text_to_html(source)

    cleaned = nh3.clean(
        source,
        tags=RICH_TEXT_TAGS,
        clean_content_tags={
            "embed",
            "iframe",
            "object",
            "script",
            "style",
            "svg",
            "template",
        },
        attributes={},
        allowed_classes=RICH_TEXT_CLASSES_BY_TAG,
        strip_comments=True,
    )
    text = html.unescape(strip_tags(cleaned))
    if not EMPTY_HTML_ENTITIES.sub("", text):
        return ""
    return _normalize_nonbreaking_spaces(cleaned)


def render_rich_text(value):
    return mark_safe(sanitize_rich_text(value))
