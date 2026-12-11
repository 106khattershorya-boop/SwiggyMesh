"""Deterministic preference parsing for the agent's intake step.

The LLM is good at fuzzy language but unreliable at numbers (a model can read
"30 mins, ... food by 10:45" as a 10-minute limit). So the numbers and diet
come from these rules; the LLM only fills gaps (e.g. a craving).

All functions are pure and offline.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Dict, Iterable, Optional

_CRAVINGS = (
    "paratha", "pizza", "momo", "biryani", "dosa", "burger", "idli", "sandwich",
    "sub", "noodles", "rice", "paneer", "chicken", "cheese", "cake", "brownie",
    "fries", "roll", "thali", "chaat",
)
_MONEY = r"(?:rs\.?|₹|inr)"


def parse_diet(text: str) -> Optional[str]:
    t = text.lower()
    if re.search(r"non[\s_-]?veg|chicken|mutton|\bfish\b|prawn", t):
        return "non_veg"
    if "jain" in t:
        return "jain"
    if re.search(r"\begg", t):
        return "eggetarian"
    if re.search(r"\bveg(?:etarian)?\b", t):
        return "veg"
    return None


def parse_budget(text: str) -> Optional[int]:
    t = text.lower()
    pats = (
        rf"(?:under|below|within|upto|up to|max(?:imum)?|budget(?: of| is)?|less than|<=?|around|about)\s*{_MONEY}?\s*(\d{{2,4}})\b(?!\s*(?:min|:|am|pm))",
        rf"{_MONEY}\s*(\d{{2,4}})\b",
        rf"\b(\d{{2,4}})\s*(?:rs\b|rupees|₹|/-)",
    )
    for p in pats:
        m = re.search(p, t)
        if m:
            return int(m.group(1))
    return None


def _clock_minutes(text: str, ref: datetime) -> Optional[int]:
    """'by 10:45' / 'by 10:45 pm' / 'by 11 pm' → minutes from ``ref``."""
    m = re.search(r"\b(?:by|before|till|until|at)\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b", text.lower())
    if not m:
        return None
    hour, minute, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if hour > 23 or minute > 59:
        return None
    if ap == "pm" and hour < 12:
        hour += 12
    elif ap == "am" and hour == 12:
        hour = 0
    target = ref.replace(hour=hour % 24, minute=minute, second=0, microsecond=0)
    if ap is None:
        # No am/pm: pick the nearest future occurrence (12-hour ambiguity).
        for add in (0, 12, 24):
            cand = target + timedelta(hours=add)
            if cand > ref:
                target = cand
                break
    elif target <= ref:
        target += timedelta(days=1)
    return int((target - ref).total_seconds() // 60)


def parse_time_limit(text: str, ref: Optional[datetime] = None) -> Optional[int]:
    t = text.lower()
    m = re.search(r"(\d{1,3})\s*(?:mins?|minutes?)\b", t)
    if m:
        return int(m.group(1))
    if re.search(r"half an hour|half[- ]hour", t):
        return 30
    m = re.search(r"(\d(?:\.\d)?)\s*(?:hours?|hrs?)\b", t)
    if m:
        return int(float(m.group(1)) * 60)
    if re.search(r"\ban hour\b", t):
        return 60
    if ref is not None:
        mins = _clock_minutes(t, ref)
        if mins is not None and 5 <= mins <= 240:
            return mins
    return None


def parse_craving(text: str) -> Optional[str]:
    t = text.lower()
    m = re.search(r"(?:craving|craving for|want|in the mood for|feel like)\s+([a-z ]{3,25})", t)
    if m:
        words = [w for w in m.group(1).split() if w not in {"some", "a", "an", "the", "something", "to", "eat"}]
        if words:
            return words[0]
    for word in _CRAVINGS:
        if word in t:
            return word
    return None


def parse_preferences(texts: Iterable[str], ref: Optional[datetime] = None) -> Dict[str, Any]:
    """Parse one or several user messages (oldest first); later messages win."""
    out: Dict[str, Any] = {}
    for text in texts:
        for key, val in (
            ("diet", parse_diet(text)),
            ("budget", parse_budget(text)),
            ("time_limit_min", parse_time_limit(text, ref)),
            ("craving", parse_craving(text)),
        ):
            if val is not None:
                out[key] = val
    return out


def sane(prefs: Dict[str, Any]) -> Dict[str, Any]:
    """Drop LLM values that are implausible (so a bad guess can't poison a signal)."""
    clean = dict(prefs)
    b = clean.get("budget")
    if not isinstance(b, (int, float)) or not 1 <= b <= 5000:
        clean.pop("budget", None)
    else:
        clean["budget"] = int(b)
    t = clean.get("time_limit_min")
    if not isinstance(t, (int, float)) or not 10 <= t <= 240:
        clean.pop("time_limit_min", None)
    else:
        clean["time_limit_min"] = int(t)
    return clean
