"""Unidade de uma tabela ("R$ milhões"), pela referência mais próxima dela."""

from __future__ import annotations

import re

_SCALES = r"(milhares|milhão|milhões|mil|bilhão|bilhões)"
_UNIT_RE = re.compile(rf"(R\$|US\$)\s*{_SCALES}\b", re.IGNORECASE)
_SPELLED_RE = re.compile(rf"\bem\s+{_SCALES}\s+de\s+(reais|dólares)\b", re.IGNORECASE)
_CANONICAL = {"mil": "mil", "milhares": "mil", "milhão": "milhões",
              "milhões": "milhões", "bilhão": "bilhões", "bilhões": "bilhões"}


def find_units(text: str) -> list[str]:
    """Unidades citadas, na ordem em que aparecem."""
    found = [(m.start(), m.group(1).upper(), m.group(2)) for m in _UNIT_RE.finditer(text)]
    found += [(m.start(), "R$" if m.group(2).lower() == "reais" else "US$", m.group(1))
              for m in _SPELLED_RE.finditer(text)]
    return [f"{currency} {_CANONICAL[scale.lower()]}" for _, currency, scale in sorted(found)]


def detect_unit(header: str, caption: str, page_text: str) -> str | None:
    """Cabeçalho da tabela > legenda logo acima > nota da página.

    A página só vale se citar uma única unidade: com duas, escolher seria adivinhar."""
    if units := find_units(header):
        return units[0]
    if units := find_units(caption):
        return units[-1]                      # a última é a mais próxima da tabela
    units = set(find_units(page_text))
    return units.pop() if len(units) == 1 else None
