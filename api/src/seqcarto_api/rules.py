"""What the sequence routes accept and make of it, without Flask or a
database: values in, (result, None) or (None, error text) out."""

from __future__ import annotations

from seqcarto_core import normalize_runs, outline_level, utf16_length

# A tag of level 1 starts a paragraph; level 2 is text between clips inside
# one (see the editor). Headings are paragraphs with an outline level.
PARAGRAPH_LEVEL = 1
LEVEL_NAME_MAX = 64

PAGE_FORMATS = {"A3", "A4", "A5", "Letter", "Legal"}
PAGE_MARGINS = ("marginTop", "marginRight", "marginBottom", "marginLeft")


def merge_page(current: dict, changes) -> tuple[dict | None, str | None]:
    """Shallow merge of page-layout changes; a null value clears the key
    back to the default."""
    if not isinstance(changes, dict):
        return None, "page must be an object"
    page = dict(current or {})
    for key, value in changes.items():
        if value is None:
            page.pop(key, None)
        elif key == "format":
            if not isinstance(value, str) or value not in PAGE_FORMATS:
                return None, f"format must be one of {sorted(PAGE_FORMATS)}"
            page[key] = value
        elif key == "orientation":
            if value not in ("portrait", "landscape"):
                return None, "orientation must be portrait or landscape"
            page[key] = value
        elif key == "tocDepth":  # how many outline levels the table of contents shows
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 6:
                return None, "tocDepth must be a whole number from 1 to 6"
            page[key] = value
        elif key in PAGE_MARGINS:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 100:
                return None, f"{key} must be a number of mm between 0 and 100"
            page[key] = value
        else:
            return None, f"unknown page attribute {key!r}"
    return page, None


def effective_outline_level(tag, paragraph_styles: dict) -> int | None:
    """A paragraph's Gliederungsebene: its own setting if it has one (0 or
    null there means body text on purpose), else its paragraph style's."""
    if tag.level != PARAGRAPH_LEVEL:
        return None
    own = tag.style or {}
    if "outlineLevel" in own:
        return outline_level(own["outlineLevel"])
    style = paragraph_styles.get(tag.style_id)
    return outline_level((style.attributes or {}).get("outlineLevel")) if style is not None else None


def merge_level_names(current: dict, changes) -> tuple[dict | None, str | None]:
    """Names of the outline levels, e.g. {"1": "Akt", "2": "Szene"} --
    project vocabulary for H1..H9 (Bauprompt section 0). Null or an empty
    name clears a level's name."""
    if not isinstance(changes, dict):
        return None, "hierarchy_profile must be an object"
    names = dict(current or {})
    for key, value in changes.items():
        if outline_level(int(key) if isinstance(key, str) and key.isascii() and key.isdigit() else None) is None:
            return None, f"level {key!r} must be 1..9"
        if value is None or (isinstance(value, str) and not value.strip()):
            names.pop(key, None)
        elif not isinstance(value, str) or len(value.strip()) > LEVEL_NAME_MAX:
            return None, f"level name must be a string of at most {LEVEL_NAME_MAX} characters"
        else:
            names[key] = value.strip()
    return names, None


def parse_style_patch(value) -> tuple[dict | None, str | None]:
    """Direct formatting; a null value means "not set"."""
    if not isinstance(value, dict):
        return None, "style must be an object"
    return {k: v for k, v in value.items() if v is not None}, None


def parse_runs(value, title: str) -> tuple[list | None, str | None]:
    """Validates a runs list against its text: (runs, None) or (None, error
    text). Ranges are clamped to the text, empty and unstyled ones
    dropped, overlaps resolved and equal neighbours merged."""

    if not isinstance(value, list):
        return None, "runs must be a list"
    runs = []
    for run in value:
        if not isinstance(run, dict) or not isinstance(run.get("style"), dict):
            return None, "each run needs start, end and a style object"
        try:
            start, end = int(run["start"]), int(run["end"])
        except (KeyError, TypeError, ValueError, OverflowError):
            return None, "run start/end must be integers"
        runs.append({"start": start, "end": end, "style": run["style"]})
    # offsets count UTF-16 code units, as the browser's strings do (an
    # emoji is two there, one in Python); stored in the editor's
    # normalized form
    return normalize_runs(runs, utf16_length(title)), None
