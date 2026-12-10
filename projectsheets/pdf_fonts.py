import logging
import re
import subprocess
import time
from dataclasses import dataclass
from functools import lru_cache
from threading import Lock
from typing import Mapping

from django.utils.translation import gettext_lazy as _

logger = logging.getLogger(__name__)

DEFAULT_FONT_ID = "Aptos"
DEFAULT_FONT_SIZE = 10
DEFAULT_HYPHENATION = True
MIN_FONT_SIZE = 8
MAX_FONT_SIZE = 16
FONT_SIZE_OPTIONS = (8, 9, 10, 11, 12, 13, 14, 15, 16)
FONT_AVAILABILITY_CACHE_SECONDS = 300

FONT_CATEGORIES = (
    {"id": "aptos", "label": _("Microsoft Aptos")},
    {"id": "sans", "label": _("Serifenlose Schriftarten")},
    {"id": "serif", "label": _("Serifenschriftarten")},
    {"id": "mono", "label": _("Nichtproportionale Schriftarten")},
)


@dataclass(frozen=True)
class FontDefinition:
    id: str
    display_name: str
    family: str
    category: str
    fallback_families: tuple[str, ...]

    @property
    def generic_family(self) -> str:
        if self.category == "mono" or self.family == "Aptos Mono":
            return "monospace"
        if self.category == "serif" or self.family == "Aptos Serif":
            return "serif"
        return "sans-serif"

    @property
    def css_stack(self) -> str:
        family_names = (self.family, *self.fallback_families)
        quoted_families = (f'"{family}"' for family in family_names)
        return ", ".join((*quoted_families, self.generic_family))


def _font(family: str, category: str, *fallbacks: str) -> FontDefinition:
    return FontDefinition(
        id=family,
        display_name=family,
        family=family,
        category=category,
        fallback_families=tuple(fallbacks),
    )


FONT_REGISTRY = (
    _font("Aptos", "aptos", "Carlito", "Liberation Sans"),
    _font("Aptos Display", "aptos", "Liberation Sans"),
    _font("Aptos Narrow", "aptos", "Liberation Sans Narrow", "Liberation Sans"),
    _font("Aptos Serif", "aptos", "Liberation Serif"),
    _font("Aptos Mono", "aptos", "Liberation Mono"),
    _font("Arial", "sans", "Liberation Sans"),
    _font("Calibri", "sans", "Carlito", "Liberation Sans"),
    _font("Helvetica", "sans", "Liberation Sans"),
    _font("Verdana", "sans", "DejaVu Sans"),
    _font("Tahoma", "sans", "DejaVu Sans"),
    _font("Trebuchet MS", "sans", "Liberation Sans"),
    _font("Segoe UI", "sans", "Noto Sans", "DejaVu Sans"),
    _font("Roboto", "sans", "Liberation Sans", "DejaVu Sans"),
    _font("Open Sans", "sans", "Liberation Sans", "DejaVu Sans"),
    _font("Lato", "sans", "Liberation Sans", "DejaVu Sans"),
    _font("Inter", "sans", "Liberation Sans", "DejaVu Sans"),
    _font("Montserrat", "sans", "Liberation Sans", "DejaVu Sans"),
    _font("Poppins", "sans", "Liberation Sans", "DejaVu Sans"),
    _font("Noto Sans", "sans", "DejaVu Sans", "Liberation Sans"),
    _font("Source Sans 3", "sans", "Liberation Sans", "DejaVu Sans"),
    _font("Ubuntu", "sans", "Liberation Sans", "DejaVu Sans"),
    _font("Liberation Sans", "sans", "DejaVu Sans"),
    _font("DejaVu Sans", "sans", "Liberation Sans"),
    _font("Carlito", "sans", "Liberation Sans", "DejaVu Sans"),
    _font("Times New Roman", "serif", "Liberation Serif"),
    _font("Cambria", "serif", "Caladea", "Liberation Serif"),
    _font("Georgia", "serif", "Noto Serif", "Liberation Serif"),
    _font("Garamond", "serif", "EB Garamond", "Liberation Serif"),
    _font("Palatino Linotype", "serif", "TeX Gyre Pagella", "Liberation Serif"),
    _font("Book Antiqua", "serif", "TeX Gyre Pagella", "Liberation Serif"),
    _font("Noto Serif", "serif", "Liberation Serif", "DejaVu Serif"),
    _font("Liberation Serif", "serif", "DejaVu Serif"),
    _font("DejaVu Serif", "serif", "Liberation Serif"),
    _font("Merriweather", "serif", "Noto Serif", "Liberation Serif"),
    _font("Caladea", "serif", "Liberation Serif", "DejaVu Serif"),
    _font("Courier New", "mono", "Liberation Mono"),
    _font("Consolas", "mono", "DejaVu Sans Mono", "Liberation Mono"),
    _font("Roboto Mono", "mono", "DejaVu Sans Mono", "Liberation Mono"),
    _font("DejaVu Sans Mono", "mono", "Liberation Mono"),
    _font("Liberation Mono", "mono", "DejaVu Sans Mono"),
)

FONT_BY_ID = {font.id: font for font in FONT_REGISTRY}
if len(FONT_BY_ID) != len(FONT_REGISTRY):
    raise RuntimeError("PDF font identifiers must be unique.")


@dataclass(frozen=True)
class PDFFormattingSettings:
    font_id: str
    font_family: str
    font_stack: str
    font_size: int
    hyphenation: bool


def validate_pdf_formatting_settings(
    parameters: Mapping[str, object],
) -> PDFFormattingSettings:
    font_id = parameters.get("font", DEFAULT_FONT_ID)
    if not isinstance(font_id, str) or font_id not in FONT_BY_ID:
        font_id = DEFAULT_FONT_ID

    raw_size = parameters.get("font_size", DEFAULT_FONT_SIZE)
    if isinstance(raw_size, int) and not isinstance(raw_size, bool):
        font_size = raw_size
    elif isinstance(raw_size, str) and raw_size.isdecimal():
        font_size = int(raw_size)
    else:
        font_size = DEFAULT_FONT_SIZE
    if not MIN_FONT_SIZE <= font_size <= MAX_FONT_SIZE:
        font_size = DEFAULT_FONT_SIZE

    raw_hyphenation = parameters.get("hyphenation", None)
    if raw_hyphenation is None:
        hyphenation = DEFAULT_HYPHENATION
    elif raw_hyphenation in ("1", "true", "on", True):
        hyphenation = True
    elif raw_hyphenation in ("0", "false", "off", False):
        hyphenation = False
    else:
        hyphenation = DEFAULT_HYPHENATION

    font = FONT_BY_ID[font_id]
    return PDFFormattingSettings(
        font_id=font.id,
        font_family=font.family,
        font_stack=font.css_stack,
        font_size=font_size,
        hyphenation=hyphenation,
    )


def _normalise_family(family: str) -> str:
    return re.sub(r"\s+", " ", family.strip()).casefold()


def _fontconfig_weight(style: str) -> int:
    style = style.casefold()
    if any(token in style for token in ("thin", "hairline")):
        return 100
    if "extralight" in style or "ultralight" in style:
        return 200
    if "light" in style:
        return 300
    if "semibold" in style or "demibold" in style:
        return 600
    if "extrabold" in style or "ultrabold" in style:
        return 800
    if "black" in style or "heavy" in style:
        return 900
    if "bold" in style:
        return 700
    if "medium" in style:
        return 500
    return 400


def _run_fontconfig(arguments: list[str]) -> str | None:
    try:
        result = subprocess.run(
            arguments,
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError) as error:
        logger.warning("Unable to query Fontconfig using %s: %s", arguments[0], error)
        return None
    return result.stdout.strip()


def _parse_font_inventory(output: str) -> dict[str, set[str]]:
    inventory: dict[str, set[str]] = {}
    for line in output.splitlines():
        family_names, separator, style = line.partition("\t")
        if not separator:
            continue
        for family in family_names.split(","):
            normalized = _normalise_family(family)
            if normalized:
                inventory.setdefault(normalized, set()).add(style.strip())
    return inventory


_font_inventory_lock = Lock()


@lru_cache(maxsize=2)
def _cached_font_inventory(
    cache_bucket: int,
) -> tuple[dict[str, set[str]] | None, dict[str, str | None]]:
    del cache_bucket
    output = _run_fontconfig(["fc-list", "--format=%{family}\\t%{style}\\n"])
    if output is None:
        return None, {}

    inventory = _parse_font_inventory(output)
    generic_fallbacks = {}
    for generic in ("sans-serif", "serif", "monospace"):
        matched_family = _run_fontconfig(
            ["fc-match", "--format=%{family}", generic]
        )
        generic_fallbacks[generic] = (
            matched_family.split(",")[0].strip() if matched_family else None
        )
    return inventory, generic_fallbacks


def refresh_font_availability_cache() -> None:
    _cached_font_inventory.cache_clear()


def get_font_registry() -> list[dict[str, object]]:
    cache_bucket = int(time.monotonic() // FONT_AVAILABILITY_CACHE_SECONDS)
    with _font_inventory_lock:
        inventory, generic_fallbacks = _cached_font_inventory(cache_bucket)

    result = []
    for font in FONT_REGISTRY:
        exact_styles = (
            inventory.get(_normalise_family(font.family), set())
            if inventory is not None
            else set()
        )
        available = bool(exact_styles)
        actual_fallback = None
        if not available and inventory is not None:
            actual_fallback = next(
                (
                    candidate
                    for candidate in font.fallback_families
                    if _normalise_family(candidate) in inventory
                ),
                generic_fallbacks.get(font.generic_family),
            )

        styles = sorted(exact_styles)
        supported_weights = sorted({_fontconfig_weight(style) for style in styles})
        supported_styles = sorted(
            {
                "italic" if "italic" in style.casefold() or "oblique" in style.casefold()
                else "normal"
                for style in styles
            }
        )
        result.append(
            {
                "id": font.id,
                "display_name": font.display_name,
                "family": font.family,
                "category": font.category,
                "generic_family": font.generic_family,
                "css_stack": font.css_stack,
                "supported_weights": supported_weights,
                "supported_styles": supported_styles,
                "available": available,
                "actual_fallback": actual_fallback,
                "availability_known": inventory is not None,
            }
        )
    return result


def get_font_groups() -> list[dict[str, object]]:
    fonts = get_font_registry()
    return [
        {
            **category,
            "fonts": [font for font in fonts if font["category"] == category["id"]],
        }
        for category in FONT_CATEGORIES
    ]
