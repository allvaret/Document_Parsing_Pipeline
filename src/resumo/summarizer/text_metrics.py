"""Métricas citadas em texto corrido ("o lucro líquido totalizou US$ 1,3 bilhão, 54% menor a/a").

É o último recurso, só para o que nenhuma tabela trouxe. Patrimônio Líquido fica de fora: no
texto ele aparece como efeito ("impacto de R$ 164 milhões no patrimônio líquido"), quase nunca
como o saldo. Regras (todas para NÃO adivinhar):
  - valor monetário exige moeda (R$ ou US$) e a unidade, quando citada, vem junto: "US$ 1,3 bilhão";
  - métrica percentual (ROE, margem) usa o primeiro % depois do rótulo; "Rótulo (%)" é título
    de gráfico e é pulado; p.p. contra Selic/CDI (alpha) não é variação;
  - `%` depois do valor é a VARIAÇÃO, nunca o valor, e só com o sinal dado por uma palavra
    ("54% menor" -> "-54%"); sem palavra de direção a variação fica vazia;
  - a busca para no fim da frase.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_SCALE = r"(?:milh(?:ões|oes|ão|ao)|bilh(?:ões|oes|ão|ao)|mil\b)"
_MONEY = re.compile(rf"(?:R\$|US\$)\s*\d[\d.,]*(?:\s*{_SCALE})?", re.IGNORECASE)
_PERCENT = re.compile(r"[-−]?\d[\d.,]*\s*%")
_POINTS = re.compile(r"([-−+]?\d[\d.,]*)\s*p\.?p\.?(?!\w)", re.IGNORECASE)
# "ROE (%) 21,6%" é título de gráfico seguido do rótulo de uma barra, de período desconhecido.
_CHART_TITLE = re.compile(r"\s*\(\s*%\s*\)")
# p.p. acima da Selic/CDI (o "alpha") é prêmio sobre a taxa, não variação contra outro período.
_ALPHA = re.compile(r"\bal(?:ph|f)a\b", re.IGNORECASE)
_OVER_RATE = re.compile(r"\s*(?:em\s+rela[çc][ãa]o|acima|abaixo|sobre)\s+(?:[aà]o?\s+|d[ao]\s+)?(?:selic|cdi)\b",
                        re.IGNORECASE)
_SENTENCE_END = re.compile(r"\.\s+[A-ZÀ-Ú]|;")
_DOWN = re.compile(r"menor|inferior|queda|redu[çc][ãa]o|recuo|retra[çc][ãa]o|diminui|abaixo|\bca[íi]u|caiu", re.IGNORECASE)
_UP = re.compile(r"maior|superior|alta\b|crescimento|aumento|avan[çc]o|expans[ãa]o|acima|cresceu|subiu", re.IGNORECASE)
_WINDOW = 110


@dataclass(frozen=True)
class TextMetric:
    name: str
    label: re.Pattern
    percent: bool = False


def _label(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.IGNORECASE)


TEXT_METRICS: tuple[TextMetric, ...] = (
    TextMetric("Receita Total", _label(r"(?<![\w/])receita\s+(?:l[ií]quida|total|operacional\s+l[ií]quida)\b")),
    TextMetric("Lucro Líquido", _label(
        r"(?<![\w/])lucro\s+l[ií]quido\b(?!\s+(?:recorrente|ajustado|proforma|pro\s+forma|por\s+a[çc][ãa]o|"
        r"atribu[íi]vel\s+a\s+n[ãa]o))")),
    TextMetric("EBITDA", _label(r"(?<![\w/])EBITDA(?:\s+ajustado)?\b(?!\s*(?:/|proforma|pro\s+forma|de\s+coligadas))")),
    TextMetric("Margem Líquida", _label(r"(?<![\w/])margem\s+l[ií]quida\b"), percent=True),
    TextMetric("ROAE", _label(r"(?<![\w/])ROAE\b"), percent=True),
    TextMetric("ROE", _label(r"(?<![\w/])ROE\b(?!\s+recorrente)"), percent=True),
    TextMetric("Índice de Basileia", _label(r"[íi]ndice\s+de\s+basil[ée]ia\b"), percent=True),
    TextMetric("Índice de Eficiência", _label(r"[íi]ndice\s+de\s+efici[êe]ncia\b"), percent=True),
)


def _clean_number(text: str) -> str:
    return text.replace("−", "-").strip()


def _direction(context: str) -> int:
    """+1/-1 pela palavra de direção em torno da variação; 0 se não houver (ou houver as duas)."""
    down, up = bool(_DOWN.search(context)), bool(_UP.search(context))
    return -1 if down and not up else 1 if up and not down else 0


def _signed_percent(window: str, start: int) -> str | None:
    match = _PERCENT.search(window, start)
    if not match:
        return None
    text = _clean_number(re.sub(r"\s+", "", match.group(0)))
    if text.startswith("-"):
        return text
    sign = _direction(window[max(match.start() - 25, start):match.end() + 25])
    return f"-{text}" if sign < 0 else text if sign > 0 else None


def _points_variation(window: str, start: int) -> str | None:
    points = _POINTS.search(window, start)
    if (not points or _ALPHA.search(window, start, points.start())
            or _OVER_RATE.match(window, points.end())):
        return None
    return f"{_clean_number(points.group(1))} p.p."


def find_in_text(text: str, skip: set[str]) -> list[tuple[str, str, str | None]]:
    """[(métrica, valor, variação)] da primeira citação utilizável de cada métrica."""
    found: list[tuple[str, str, str | None]] = []
    for metric in TEXT_METRICS:
        if metric.name in skip:
            continue
        for match in metric.label.finditer(text):
            window = text[match.end():match.end() + _WINDOW]
            end = _SENTENCE_END.search(window)
            window = window[:end.start() + 1] if end else window
            if metric.percent:
                if _CHART_TITLE.match(window):
                    continue
                value = _PERCENT.search(window)
                if not value:
                    continue
                variation = _points_variation(window, value.end())
                found.append((metric.name, _clean_number(re.sub(r"\s+", "", value.group(0))), variation))
            else:
                value = _MONEY.search(window)
                if not value:
                    continue
                found.append((metric.name, re.sub(r"\s+", " ", value.group(0)).strip(),
                              _signed_percent(window, value.end())))
            break
    return found
