"""Leitura de uma tabela markdown do payload como colunas tipadas.

O parser entrega o cabeçalho como a primeira linha ("| R$ milhões | 3T26 | 3T25 | Δ a/a |").
Aqui cada coluna vira "valor de um período" ou "variação" (com numerador e base), para que o
extrator pegue a célula da coluna certa em vez da primeira que parecer número.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from resumo.periods import Period, find_periods

_P = r"(?:\d{1,2}[TtQqMmSs]\d{2,4}|(?:jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez)[a-zç]*[./\- ]\d{2,4})"
_PAIR = re.compile(rf"({_P})\s*(?:x|X|/|vs\.?|×)\s*({_P})", re.IGNORECASE)
_BASE_ONLY = re.compile(r"(?:^|\s)(?:s/|vs\.?|sobre)\s*(?=\S)", re.IGNORECASE)
_VARIATION = re.compile(r"[Δ∆]|\bvar|varia[çc]|\ba/a\b|\bt/t\b|\ba\.a\.|\bvs\b|^%$", re.IGNORECASE)

_NUMBER = re.compile(r"^\(?[-−–+]?\s*(?:R\$|US\$)?\s*\d[\d.]*(?:,\d+)?\)?$")
_PERCENT = re.compile(r"^\(?[-−–+▲▼]?\s*\d[\d.]*(?:,\d+)?\s*%\)?$")
_POINTS = re.compile(r"^\(?[-−–+▲▼]?\s*\d[\d.]*(?:,\d+)?\s*p\.?p\.?\)?$", re.IGNORECASE)
_MULTIPLE = re.compile(r"^[-−–+]?\d[\d.]*(?:,\d+)?\s*x$", re.IGNORECASE)
_FOOTNOTE = re.compile(r"(?<=[^\W\d_])[\d,]{1,3}$|[¹²³⁴⁵⁶⁷⁸⁹⁰]+$|\(\d\)")


@dataclass(frozen=True)
class Column:
    index: int
    kind: str                        # "value" | "variation" | "other"
    period: Period | None = None     # value: o período da coluna
    numerator: Period | None = None  # variation: o que variou (None = colunas da esquerda)
    base: Period | None = None       # variation: contra o quê
    yoy: bool = False                # "a/a"
    qoq: bool = False                # "t/t"


@dataclass
class TableView:
    columns: list[Column]
    rows: list[list[str]]            # linhas de dados (sem cabeçalho nem separador)
    header: list[str] = field(default_factory=list)

    @property
    def has_periods(self) -> bool:
        return any(c.kind == "value" and c.period for c in self.columns)


def parse_markdown(markdown: str) -> list[list[str]]:
    rows: list[list[str]] = []
    for line in markdown.strip().split("\n"):
        line = line.strip()
        if not line.startswith("|"):
            continue
        if "-" in line and not line.replace("|", "").replace("-", "").replace(" ", "").replace(":", ""):
            continue                                      # separador ("| --- | --- |")
        cells = [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line)]
        rows.append(cells[1:-1] if cells[-1] == "" else cells[1:])
    return rows


def cell_kind(cell: str) -> str | None:
    """'percent' | 'points' | 'multiple' | 'number' | None (texto, traço, vazio)."""
    text = cell.strip()
    if _PERCENT.match(text):
        return "percent"
    if _POINTS.match(text):
        return "points"
    if _MULTIPLE.match(text):
        return "multiple"
    if _NUMBER.match(text):
        return "number"
    return None


def _classify_header(index: int, text: str) -> Column:
    periods = find_periods(text)
    pair = _PAIR.search(text)
    if pair:
        found = find_periods(pair.group(0))
        if len(found) == 2:
            return Column(index, "variation", numerator=found[0], base=found[1])
    is_variation = bool(_VARIATION.search(text))
    low = text.lower()
    yoy, qoq = "a/a" in low or "a.a." in low, "t/t" in low
    if is_variation or _BASE_ONLY.search(text):
        base = periods[0] if periods and (_BASE_ONLY.search(text) or len(periods) == 1) else None
        return Column(index, "variation", base=base, yoy=yoy, qoq=qoq)
    if len(periods) == 1:
        return Column(index, "value", period=periods[0])
    return Column(index, "other")


def _resolve_numerators(columns: list[Column]) -> list[Column]:
    """Variação sem numerador explícito varia a "cabeça" do grupo à esquerda: a primeira coluna
    de valor, ou a que muda o tipo (trimestre -> acumulado) ou é mais recente."""
    head: Period | None = None
    resolved: list[Column] = []
    for col in columns:
        if col.kind == "value" and col.period:
            if (head is None or col.period.months != head.months
                    or (col.period.year, col.period.quarter) > (head.year, head.quarter)):
                head = col.period
        elif col.kind == "variation" and col.numerator is None and head is not None:
            col = Column(col.index, "variation", numerator=head, base=col.base,
                         yoy=col.yoy, qoq=col.qoq)
        resolved.append(col)
    return resolved


def build_view(markdown: str) -> TableView | None:
    rows = parse_markdown(markdown)
    if len(rows) < 2:
        return None
    header, data = rows[0], rows[1:]
    columns = _resolve_numerators(
        [_classify_header(i, text) for i, text in enumerate(header) if i > 0 and text])
    return TableView(columns=columns, rows=data, header=header)


def inherit_columns(view: TableView, previous: TableView | None) -> TableView:
    """Fragmento sem cabeçalho (primeira linha toda vazia) usa as colunas da tabela que o
    antecede, se tiver o mesmo número de células. O parser parte a tabela em pedaços e só o
    primeiro leva o cabeçalho ("Set/25 | Jun/26 | Set/26"); sem isso o pedaço seria lido
    pela posição, e a primeira coluna de um balanço datado é a mais antiga."""
    if (previous is None or view.columns or any(view.header)
            or len(view.header) != len(previous.header)):
        return view
    return TableView(columns=previous.columns, rows=view.rows, header=previous.header)


_HEADER_TOKEN = rf"(?:{_P}|var\.?\s*(?:a/a|t/t)?\s*%?|[Δ∆]\s*(?:a/a|t/t|%)?)"
_HEADER_RUN = re.compile(rf"^\s*((?:{_HEADER_TOKEN}\s*)+)", re.IGNORECASE)


def header_from_text(text: str, cells: int) -> list[str] | None:
    """Cabeçalho que o parser deixou num texto antes da tabela ("1T26 1T25 VAR. % Destaques
    Operacionais"). Só vale se o texto COMEÇA com uma fila de períodos/variações e a fila tem
    exatamente uma célula a menos que a tabela (a primeira é o rótulo); do contrário não
    adivinha."""
    run = _HEADER_RUN.match(text)
    if not run:
        return None
    tokens = re.findall(_HEADER_TOKEN, run.group(1), flags=re.IGNORECASE)
    tokens = [re.sub(r"\s+", " ", t).strip() for t in tokens]
    if len(tokens) != cells - 1 or not any(find_periods(t) for t in tokens):
        return None
    return [""] + tokens


def with_header(view: TableView, header: list[str] | None) -> TableView:
    """Aplica um cabeçalho reconstruído a uma tabela de cabeçalho vazio."""
    if header is None or view.columns or any(view.header) or len(header) != len(view.header):
        return view
    columns = _resolve_numerators(
        [_classify_header(i, t) for i, t in enumerate(header) if i > 0 and t])
    return TableView(columns=columns, rows=view.rows, header=header)


def clean_label(label: str) -> str:
    """Rótulo sem nota de rodapé ('Lucro Líquido1', 'Receita Líquida²', 'EBITDA (1)')."""
    text = re.sub(r"\s*\(%\)", "", label.strip())
    text = _FOOTNOTE.sub("", text)
    return re.sub(r"\s+", " ", text).strip(" :")


def infer_period(views: list[TableView]) -> Period | None:
    """Período do relatório quando a capa não o informa: o trimestre mais recente que
    aparece em colunas de ao menos duas tabelas (um período citado numa tabela só pode ser
    projeção ou acaso). Sem isso, cada tabela valeria pela sua primeira coluna, que em
    balanços datados ("Set/25  Jun/26  Set/26") é a mais antiga."""
    seen: dict[Period, int] = {}
    for view in views:
        for period in {c.period.quarterly for c in view.columns if c.kind == "value" and c.period}:
            seen[period] = seen.get(period, 0) + 1
    repeated = [p for p, count in seen.items() if count >= 2]
    return max(repeated, key=lambda p: (p.year, p.quarter)) if repeated else None
