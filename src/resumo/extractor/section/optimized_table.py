from __future__ import annotations
import re
from collections import Counter
from typing import Callable

import pdfplumber

from resumo.extractor.group_text_line import TextLine
from resumo.extractor.section.detect_region_text import LineRegion, PageBBox, TableRegion
from resumo.extractor.section.table_grid import _group_lines, build_grid, _is_value, _YEAR_RE, _FOOTNOTE_RE
from resumo.periods import find_periods
from resumo.extractor.section.table_unit import detect_unit


# ── conversão de coordenadas ───────────────────────────────────────────────────

def _plumber_bbox_to_fitz(
    bbox:        tuple[float, float, float, float],
    page:        int,
    page_height: float,
    page_width:  float,
) -> PageBBox:
    """
    bbox do pdfplumber: (x0, top, x1, bottom)
    onde top < bottom no sistema pdfplumber (y cresce para baixo nessa API).

    Nota: pdfplumber expõe .bbox como (x0, top, x1, bottom) já em coords
    de página com y crescendo para baixo — mesmo sistema do fitz.
    A conversão só é necessária se você usar .y0/.y1 do objeto Table.
    """
    x0, top, x1, bottom = bbox
    return PageBBox(
        page    = page, 
        x_start = 0, # sempre — captura coluna de labels
        x_end   = page_width,
        y_start = max(top,    0),
        y_end   = min(bottom, page_height),
    )


# ── detecção via pdfplumber ────────────────────────────────────────────────────

def _detect_tables_plumber(
    plumber_pdf:  pdfplumber.PDF, # type: ignore
    page_heights: dict[int, float],
) -> list[PageBBox]:
    """
    Varre todas as páginas e coleta bboxes de tabelas detectadas pelo pdfplumber.
    Coordenadas convertidas para o sistema fitz.
    """
    detected: list[PageBBox] = []

    for page_index, page in enumerate(plumber_pdf.pages):
        tables = page.find_tables()
        if not tables:
            continue

        page_height = page_heights.get(page_index, page.height)

        for table in tables:
            bbox = _plumber_bbox_to_fitz(table.bbox, page_index, page_height, page.width)
            detected.append(bbox)

    return detected


_CAPTION_HEIGHT = 60      # pontos acima da tabela onde se procura a legenda


# ── extração e formatação ──────────────────────────────────────────────────────

def _is_coherent_table(rows: list[list[str | None]]) -> bool:
    if not rows or len(rows) < 2:
        return False
    col_count = max(len(row) for row in rows)
    if col_count < 2:
        return False

    total  = sum(len(row) for row in rows)
    filled = sum(1 for row in rows for cell in row if cell and cell.strip())
    if (filled / total) < 0.4:
        return False

    # Checa header financeiro OU densidade numérica suficiente
    NUMBER_RE = re.compile(r'[\d]')
    HEADER_RE = re.compile(r'\d{1}[TM]\d{2}|R\$|20\d{2}|milhões|bilhões', re.IGNORECASE)

    header_text = ' '.join(c for c in rows[0] if c)
    has_financial_header = bool(HEADER_RE.search(header_text))

    data_cells = [c for row in rows[1:] for c in row if c and c.strip()]
    numeric_rate = sum(1 for c in data_cells if NUMBER_RE.search(c)) / max(len(data_cells), 1)

    return has_financial_header or numeric_rate > 0.4


def _rows_to_markdown(rows: list[list[str | None]]) -> str:
    def clean(cell: str | None) -> str:
        return (cell or "").replace("|", "\\|").strip()

    lines: list[str] = []
    for i, row in enumerate(rows):
        lines.append("| " + " | ".join(clean(c) for c in row) + " |")
        if i == 0:
            lines.append("| " + " | ".join("---" for _ in row) + " |")
    return "\n".join(lines)


# ── cabeçalho acima da área detectada e tabelas sem bordas ──────────────────────

_MAX_HEADER_LINES = 3
_HEADER_GAP = 14          # pontos: distância máxima entre linhas do cabeçalho e a tabela
_MIN_RUN = 3              # linhas numéricas seguidas para considerar tabela sem bordas
_RUN_GAP = 28             # pontos entre linhas de uma mesma tabela
_MAX_LABEL_LINES = 2      # linhas de rótulo quebrado toleradas dentro do trecho
_MAX_LABEL_CHARS = 40
_SYMBOLS = re.compile(r"^[\W_ΔΔ∆%]+$")


def _extend_to_header(page, y_start: float, words: list[dict] | None = None) -> float:
    """Sobe `y_start` para incluir as linhas de cabeçalho logo acima da tabela.

    O pdfplumber só enxerga a grade desenhada; o cabeçalho ("3T26  3T25  Var. A/A")
    costuma ficar de fora e a tabela chegava sem os períodos das colunas. Vale a linha
    colada na tabela que cita um período; "∆ ∆ ∆" acima de um cabeçalho também entra."""
    if y_start <= 1:
        return y_start
    if words is None:
        words = page.extract_words()
    lines = _group_lines([w for w in words if w["bottom"] <= y_start + 2])
    top, extended, took_period = y_start, y_start, False
    for line_top in sorted(lines, reverse=True)[:_MAX_HEADER_LINES]:
        words = lines[line_top]
        bottom = max(w["bottom"] for w in words)
        if top - bottom > _HEADER_GAP:
            break
        text = " ".join(w["text"] for w in words)
        has_period = bool(find_periods(text))
        if not has_period and not (took_period and _SYMBOLS.match(text.replace(" ", ""))):
            break
        took_period = took_period or has_period
        top = extended = min(w["top"] for w in words)
    return extended if took_period else y_start


def _numeric_tokens(text: str) -> int:
    return sum(1 for token in text.split()
               if re.match(r"^(?:R\$|US\$)?[(+\-−–]*\d[\d.,]*\)?%?$", token)
               and not _YEAR_RE.match(token) and not _FOOTNOTE_RE.match(token))


def _borderless_runs(regions: list[LineRegion], tables: list[TableRegion],
                     is_title: Callable[[str, int], bool]) -> list[list[TextLine]]:
    """Trechos de 3+ linhas seguidas com 2+ números cada, fora de qualquer tabela detectada:
    a tabela-resumo sem bordas (cabeçalho e linhas só alinhados) que o pdfplumber não vê."""
    runs: list[list[TextLine]] = []
    current: list[TextLine] = []
    pending: list[TextLine] = []   # linhas curtas sem número: rótulo quebrado em duas linhas

    def close() -> None:
        if len(current) >= _MIN_RUN:
            runs.append(list(current))
        current.clear()
        pending.clear()

    for region in regions:
        for line in region.lines:
            if is_title(line.text.strip(), line.page) or _table_at(line, tables) is not None:
                close()
                continue
            if current and (line.page != current[-1].page
                            or line.atoms[0].y0 - current[-1].atoms[0].y0 > _RUN_GAP):
                close()
            if _numeric_tokens(line.text) >= 2:
                current.extend(pending)
                pending.clear()
                current.append(line)
            elif current and _is_label_fragment(line) and len(pending) < _MAX_LABEL_LINES:
                pending.append(line)
            else:
                close()
    close()
    return runs


def _is_label_fragment(line: TextLine) -> bool:
    """Linha curta, sem número e sem ponto final: o pedaço de um rótulo que quebrou
    ("Resultado antes dos impostos e" / "participações"). Só entra no trecho se uma linha
    numérica vier depois; parágrafo, com ponto e mais longo, continua fechando o trecho."""
    text = line.text.strip()
    return (0 < len(text) <= _MAX_LABEL_CHARS and not text.endswith(".")
            and _numeric_tokens(text) == 0)


_NUMBER = re.compile(r"\d[\d.,]*\d|\d")


def _keeps_numbers(run: list[TextLine], markdown: str) -> bool:
    """A tabela sem bordas só vale se carregar TODOS os números das linhas de origem.
    Em PDFs de texto com letras espaçadas ("1 .9 9 8") o pdfplumber quebra os números em
    palavras e a grade os picota: nesse caso o trecho continua como texto."""
    source = Counter(n for line in run for n in _NUMBER.findall(line.text))
    return not (source - Counter(_NUMBER.findall(markdown)))


def _atom_words(regions: list[LineRegion], bbox: PageBBox) -> list[dict]:
    """Palavras dos átomos do PyMuPDF dentro de `bbox`, no formato que o `build_grid` lê."""
    words = []
    for region in regions:
        for line in region.lines:
            for a in line.atoms:
                if a.page == bbox.page and bbox.y_start <= (a.y0 + a.y1) / 2 <= bbox.y_end:
                    words.append({"text": a.text, "x0": a.x0, "x1": a.x1,
                                  "top": a.y0, "bottom": a.y1})
    return words


def _borderless_tables(plumber_pdf, regions, tables, is_title) -> list[TableRegion]:
    found: list[TableRegion] = []
    for run in _borderless_runs(regions, tables, is_title):
        page_index = run[0].page
        page = plumber_pdf.pages[page_index]
        y0 = max(min(a.y0 for ln in run for a in ln.atoms) - 1, 0)
        y1 = min(max(a.y1 for ln in run for a in ln.atoms) + 1, page.height)
        bbox = PageBBox(page_index, 0, page.width, _extend_to_header(page, y0), y1)
        extracted = _extract_table_from_bbox(plumber_pdf, bbox)
        if extracted is None or not _keeps_numbers(run, extracted["markdown"]):
            # O pdfplumber picota palavras de alguns PDFs (caracteres que se sobrepõem em
            # frações de ponto). Os átomos do PyMuPDF, que já detectaram o trecho, vêm inteiros.
            above = _atom_words(regions, PageBBox(page_index, 0, page.width, 0, y1))
            bbox = PageBBox(page_index, 0, page.width, _extend_to_header(page, y0, above), y1)
            extracted = _extract_table_from_bbox(
                plumber_pdf, bbox, words=_atom_words(regions, bbox))
            if extracted is None or not _keeps_numbers(run, extracted["markdown"]):
                continue
        found.append(TableRegion(
            region_type="table", page_spans=[bbox], page=page_index,
            y_start=bbox.y_start, y_end=bbox.y_end, **extracted))
    return found


# ── enriquecimento ─────────────────────────────────────────────────────────────

def _merge_bboxes(bboxes: list[PageBBox]) -> list[PageBBox]:
    """Une bboxes que se sobrepõem na vertical. Como todas ocupam a largura da página,
    duplicadas e tabelas lado a lado repetiriam o mesmo conteúdo."""
    merged: list[PageBBox] = []
    for box in sorted(bboxes, key=lambda b: (b.page, b.y_start)):
        last = merged[-1] if merged else None
        if last and last.page == box.page and box.y_start < last.y_end - 2:
            last.y_end = max(last.y_end, box.y_end)
        else:
            merged.append(PageBBox(box.page, box.x_start, box.x_end, box.y_start, box.y_end))
    return merged


def _table_at(line: TextLine, tables: list[TableRegion]) -> int | None:
    center = sum((a.y0 + a.y1) / 2 for a in line.atoms) / len(line.atoms)
    for i, table in enumerate(tables):
        if table.page == line.page and table.y_start <= center <= table.y_end:
            return i
    return None


def _prose(lines: list[TextLine]) -> LineRegion:
    return LineRegion(
        region_type = "prose",
        lines       = lines,
        page        = lines[0].page,
        y_start     = lines[0].y,
        y_end       = lines[-1].y,
    )


# ── função principal ───────────────────────────────────────────────────────────

def enrich_line_regions(
    regions:   list[LineRegion],
    pdf_path:  str,
    is_title:  Callable[[str, int], bool] = lambda text, page: False,
) -> list[LineRegion | TableRegion]:
    """
    Extrai TODAS as tabelas que o pdfplumber detecta e as coloca na ordem de leitura.

    Cada linha vai para a tabela cuja bbox a contém; as demais continuam como texto.
    Nada é descartado: se a extração de uma bbox falhar, as linhas dela viram texto.
    Linhas de título nunca entram em tabela (é o título que abre a seção).
    """
    with pdfplumber.open(pdf_path) as plumber_pdf:
        tables: list[TableRegion] = []
        for bbox in _merge_bboxes(_detect_tables_plumber(plumber_pdf, {})):
            bbox.y_start = _extend_to_header(plumber_pdf.pages[bbox.page], bbox.y_start)
            extracted = _extract_table_from_bbox(plumber_pdf, bbox)
            if extracted is None:
                continue
            tables.append(TableRegion(
                region_type = "table",
                page_spans  = [bbox],
                page        = bbox.page,
                y_start     = bbox.y_start,
                y_end       = bbox.y_end,
                **extracted,
            ))
        tables += _borderless_tables(plumber_pdf, regions, tables, is_title)

    result: list[LineRegion | TableRegion] = []
    emitted: set[int] = set()
    for region in regions:
        pending: list[TextLine] = []
        for line in region.lines:
            index = None if is_title(line.text.strip(), line.page) else _table_at(line, tables)
            if index is None:
                pending.append(line)
                continue
            if pending:
                result.append(_prose(pending))
                pending = []
            if index not in emitted:
                emitted.add(index)
                result.append(tables[index])
        if pending:
            result.append(_prose(pending))
    return result


# ── extração principal ─────────────────────────────────────────────────────────

def _extract_financial_table(
    page:        pdfplumber.page.Page, # type: ignore
    bbox:        PageBBox,
    words:       list[dict] | None = None,
) -> list[list[str]] | None:
    cropped = page.crop((
        max(bbox.x_start, 0), max(bbox.y_start, 0),
        min(bbox.x_end, page.width), min(bbox.y_end, page.height),
    ))

    if words is None:
        words = cropped.extract_words()
    words = [w for w in words if w["x0"] >= 0 and w["x1"] <= page.width]
    if not words:
        return None

    return build_grid(words)


def _score_table_confidence(
    rows:      list[list[str]],
    row_types: list[str],
) -> tuple[str, str | None]:
    """
    Avalia a qualidade da tabela extraída.

    Retorna:
      ("high" | "low", note | None)

    Critérios:
      fill_rate  < 0.5  → low  (muitas células vazias)
      leak_count > 0    → note (valores no label)
      fill_rate >= 0.5 e leak_count == 0 → high
    """
    data_rows = [
        row for row, t in zip(rows, row_types)
        if t == "data"
    ]
    if not data_rows:
        return ("low", "sem linhas de dados")

    # fill rate apenas nas colunas numéricas (ignora col 0)
    numeric_cells = [cell for row in data_rows for cell in row[1:]]
    if not numeric_cells:
        return ("low", "sem colunas numéricas")

    filled    = sum(1 for c in numeric_cells if c.strip())
    fill_rate = filled / len(numeric_cells)

    # detecta linhas onde o label termina com número — vazamento
    _ends_with_number = re.compile(r"[\d,\.]+\s*[\)\%]?\s*$")
    leak_rows = [
        row[0] for row in data_rows
        if row[0].strip() and _ends_with_number.search(row[0])
    ]
    leak_count = len(leak_rows)

    note = None
    if leak_count > 0:
        note = f"{leak_count} célula(s) com possível vazamento de valor para coluna de label"

    confidence = "high" if fill_rate >= 0.5 and leak_count == 0 else "low"
    return (confidence, note)


def _extract_table_from_bbox(
    plumber_pdf: pdfplumber.PDF, # type: ignore
    bbox:        "PageBBox",
    words:       list[dict] | None = None,
) -> dict | None:
    """
    Retorna:
      {
        "markdown":   str,
        "confidence": "high" | "low",
        "note":       str | None,
      }
    ou None se a extração for incoerente.
    """
    page = plumber_pdf.pages[bbox.page]

    x0 = max(bbox.x_start, 0)
    y0 = max(bbox.y_start, 0)
    x1 = min(bbox.x_end,   page.width)
    y1 = min(bbox.y_end,   page.height)

    if x1 <= x0 or y1 <= y0:
        return None

    clipped = PageBBox(
        page    = bbox.page,
        x_start = x0, x_end = x1,
        y_start = y0, y_end = y1,
    )

    rows = _extract_financial_table(page, clipped, words)
    if not rows or not _is_coherent_table(rows): # type: ignore
        return None

    # reconstrói row_types para o scorer
    row_types = ["header"] + ["data"] * (len(rows) - 1)

    confidence, note = _score_table_confidence(rows, row_types)

    header = " ".join(" ".join(row) for row in rows[:3])
    caption = page.crop((0, max(y0 - _CAPTION_HEIGHT, 0), page.width, y0)).extract_text() if y0 > 1 else ""
    return {
        "unit":       detect_unit(header, caption or "", page.extract_text() or ""),
        "markdown":   _rows_to_markdown(rows), # type: ignore
        "confidence": confidence,
        "note":       note,
    }
