"""Helpers for keeping elevator directory fields consistent."""

import re
from typing import Optional


CHINESE_DIGITS = {
    "零": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}


def _normalize_text(value: str = "") -> str:
    return str(value or "").strip()


def _parse_chinese_number(value: str) -> Optional[int]:
    text = _normalize_text(value)
    if not text:
        return None
    if text.isdigit():
        return int(text)
    if text == "十":
        return 10
    if "十" in text:
        left, _, right = text.partition("十")
        tens = CHINESE_DIGITS.get(left, 1 if left == "" else None)
        ones = CHINESE_DIGITS.get(right, 0 if right == "" else None)
        if tens is None or ones is None:
            return None
        return tens * 10 + ones
    if text in CHINESE_DIGITS:
        return CHINESE_DIGITS[text]
    return None


def normalize_building_label(value: str = "") -> str:
    """Normalize building labels like 一栋/一号楼 to 1栋."""

    text = _normalize_text(value)
    if not text:
        return ""

    match = re.fullmatch(r"([A-Za-z0-9一二两三四五六七八九十]+)\s*(?:号)?\s*(栋|幢|楼|座)", text, re.I)
    if not match:
        return text

    raw_number, suffix = match.groups()
    number = _parse_chinese_number(raw_number)
    normalized_number = str(number) if number is not None else raw_number.upper()
    normalized_suffix = "栋" if suffix in {"栋", "幢", "楼"} else suffix
    return f"{normalized_number}{normalized_suffix}"
