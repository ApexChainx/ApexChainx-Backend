"""Remove secrets from free text before it is logged."""

import re

_PATTERNS = (
    (re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=-]+"), r"\1 [REDACTED]"),
    (
        re.compile(
            r"(?i)\b(password|secret|token|api[_-]?key|authorization)"
            r"(['\"]?\s*[=:]\s*['\"]?)(?!bearer\b)[^\s'\",&}]+"
        ),
        r"\1\2[REDACTED]",
    ),
    (re.compile(r"\bS[A-Z2-7]{55}\b"), "[REDACTED_STELLAR_SECRET]"),
    (re.compile(r"(://[^/\s:@]+:)[^/\s@]+@"), r"\1[REDACTED]@"),
)


def redact_text(text: str) -> str:
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text
