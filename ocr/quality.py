"""Conservative OCR quality gate. No publication authorization."""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ocr.engine import PageResult

MAX_REFERENCE_CHARS = 200_000
MAX_EDIT_CELLS = 10_000_000
NUMBER = re.compile(r"(?<!\w)(?:[$€£]\s*)?[+-]?\d+(?:[.,:/-]\d+)*(?:\s*%)?")


def normalize(text: str) -> str:
    if len(text) > MAX_REFERENCE_CHARS:
        raise ValueError("Text exceeds evaluation limit")
    return " ".join(unicodedata.normalize("NFC", text).split())


def edit_distance(a, b) -> int:
    """Exact Levenshtein distance with bounded work and linear memory."""
    if len(a) * len(b) > MAX_EDIT_CELLS:
        raise ValueError("Evaluation too large; split into aligned segments")
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        current = [i]
        for j, y in enumerate(b, 1):
            current.append(min(current[-1] + 1, previous[j] + 1,
                               previous[j - 1] + (x != y)))
        previous = current
    return previous[-1]


def error_rate(reference, observed) -> float | None:
    return edit_distance(reference, observed) / len(reference) if reference else None


@dataclass(frozen=True)
class ReferenceScore:
    cer: float | None
    wer: float | None
    missing_numbers: tuple[str, ...]
    extra_numbers: tuple[str, ...]
    missing_names: tuple[str, ...]


def numbers(text: str) -> Counter[str]:
    return Counter(match.group().replace(" ", "") for match in NUMBER.finditer(text))


def compare_reference(reference: str, observed: str,
                      names: tuple[str, ...] = ()) -> ReferenceScore:
    reference, observed = normalize(reference), normalize(observed)
    expected, actual = numbers(reference), numbers(observed)
    missing = []
    for name in names:
        name = normalize(name)
        if not name:
            raise ValueError("Empty reference name")
        pattern = r"(?<!\w)" + re.escape(name) + r"(?!\w)"
        count = len(re.findall(pattern, reference))
        if not count:
            raise ValueError("Reference name absent from transcription")
        if len(re.findall(pattern, observed)) < count:
            missing.append(name)
    return ReferenceScore(
        error_rate(reference, observed),
        error_rate(reference.split(), observed.split()),
        tuple(sorted((expected - actual).elements())),
        tuple(sorted((actual - expected).elements())),
        tuple(missing),
    )


@dataclass(frozen=True)
class QualityDecision:
    page: int
    eligible: bool
    reasons: tuple[str, ...]
    text: str | None = None


def assess_page(page: PageResult, *, visual_reviewed: bool = False,
                min_confidence: float = 75.0) -> QualityDecision:
    """Fail closed. visual_reviewed must come from trusted human review.

    Never return native text or partially sanitized page content.
    Eligibility is not historical verification or publication approval.
    """
    if not 0 <= min_confidence <= 100:
        raise ValueError("Invalid confidence threshold")
    reasons = []
    if page.status != "extracted":
        reasons.append("page_not_cleanly_extracted")
    if not visual_reviewed:
        reasons.append("visual_review_required")
    if page.regions:
        reasons.append("sensitive_or_complex_layout")
    if page.warnings:
        reasons.append("engine_warnings")
    layer = page.ocr
    if layer is None or layer.method != "tesseract" or not layer.text.strip():
        reasons.append("visible_ocr_unavailable")
    else:
        confidence = layer.quality.mean_ocr_confidence
        if confidence is None or not min_confidence <= confidence <= 100:
            reasons.append("low_or_invalid_confidence")
        if layer.reading_order != "single_column_heuristic" or layer.warnings:
            reasons.append("uncertain_reading_order")
        if page.native is not None and page.native.text.strip():
            if numbers(normalize(page.native.text)) != numbers(normalize(layer.text)):
                reasons.append("numeric_layer_disagreement")
    return QualityDecision(page.page, not reasons, tuple(reasons),
                           layer.text if not reasons and layer is not None else None)


def assess_failed_page(page: int) -> QualityDecision:
    if page < 1:
        raise ValueError("Invalid physical page number")
    return QualityDecision(page, False, ("page_failed",))
