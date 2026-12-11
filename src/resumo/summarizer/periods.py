"""Períodos de relatório ("3T26", "9M26", "1S26", "set/26", "30/09/2026") em forma comparável.

Um período é um trimestre (`months=3`) ou um acumulado até o fim de um trimestre
(`months=6, 9, 12`). Data de balanço ("30/09/2026") vale como o trimestre que ela fecha.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_MONTHS = {"jan": 1, "fev": 2, "mar": 3, "abr": 4, "mai": 5, "jun": 6,
           "jul": 7, "ago": 8, "set": 9, "out": 10, "nov": 11, "dez": 12}

# 3T26, 3Q26, 9M26, 1S26. Aceita ano de 4 dígitos e uma nota de rodapé colada ("3T257").
_TOKEN = re.compile(
    r"(?<![\dA-Za-z])(\d{1,2})([TtQqMmSs])(20\d{2}|\d{2})(?!\d{2})", re.UNICODE)
_NUMERIC_DATE = re.compile(r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](20\d{2}|\d{2})(?!\d)")
_NAMED_DATE = re.compile(
    r"(?<![A-Za-zÀ-ÿ])(jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez)[a-zç]*"
    r"[./\- ]+(?:de\s+)?(20\d{2}|\d{2})(?!\d)", re.IGNORECASE)


@dataclass(frozen=True)
class Period:
    year: int            # 2026
    quarter: int         # trimestre em que fecha (1-4)
    months: int          # 3 = trimestre; 6, 9, 12 = acumulado no ano

    @property
    def cumulative(self) -> bool:
        return self.months > 3

    @property
    def quarterly(self) -> "Period":
        """O trimestre em que o período fecha (9M26 -> 3T26)."""
        return Period(self.year, self.quarter, 3)

    def minus_year(self) -> "Period":
        return Period(self.year - 1, self.quarter, self.months)

    def previous_quarter(self) -> "Period":
        return Period(self.year, self.quarter - 1, 3) if self.quarter > 1 \
            else Period(self.year - 1, 4, 3)

    def label(self) -> str:
        yy = self.year % 100
        return f"{self.quarter}T{yy:02d}" if self.months == 3 else f"{self.months}M{yy:02d}"


def _year(text: str) -> int:
    value = int(text)
    return 2000 + value if value < 100 else value


def _from_token(count: int, kind: str, year: int) -> Period | None:
    kind = kind.upper()
    if kind in "TQ" and 1 <= count <= 4:
        return Period(year, count, 3)
    if kind == "M" and count in (3, 6, 9, 12):
        return Period(year, count // 3, count)
    if kind == "S" and count in (1, 2):
        return Period(year, count * 2, 6)
    return None


def find_periods(text: str) -> list[Period]:
    """Períodos citados no texto, na ordem em que aparecem."""
    found: list[tuple[int, Period]] = []
    for m in _TOKEN.finditer(text):
        period = _from_token(int(m.group(1)), m.group(2), _year(m.group(3)))
        if period:
            found.append((m.start(), period))
    for m in _NUMERIC_DATE.finditer(text):
        month = int(m.group(2))
        if month in (3, 6, 9, 12):
            found.append((m.start(), Period(_year(m.group(3)), month // 3, 3)))
    for m in _NAMED_DATE.finditer(text):
        month = _MONTHS[m.group(1).lower()]
        if month in (3, 6, 9, 12):
            found.append((m.start(), Period(_year(m.group(2)), month // 3, 3)))
    return [p for _, p in sorted(found, key=lambda item: item[0])]


def parse_period(text: str | None) -> Period | None:
    """Primeiro período do texto (o `metadata.period` do payload, ex. '3T26' ou '9M26')."""
    periods = find_periods(text or "")
    return periods[0] if periods else None
