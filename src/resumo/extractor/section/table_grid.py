"""Reconstrói a grade de uma tabela a partir das coordenadas das palavras.

As colunas vêm da posição dos NÚMEROS, que se alinham em qualquer layout. O cabeçalho não
serve de referência: costuma ser centralizado, ocupar várias linhas e ter mais ou menos
palavras do que há colunas.

Palavra = dict do pdfplumber (`text`, `x0`, `x1`, `top`, `bottom`).
"""

from __future__ import annotations

import re

_VALUE_RE = re.compile(
    r"^(?:(?:R\$|US\$)?[(+\-−–▲▼∆]*\d+(?:[.,]\d+)*\)?(?:%|x|bps| ?p\.?p\.?)?\)?|[-−–—])$"
)
_YEAR_RE = re.compile(r"^(?:19|20)\d{2}$")
_FOOTNOTE_RE = re.compile(r"^\(?\d\)$")          # "(1)" não define coluna
_UNIT_TOKENS = {"%", "p.p.", "p.p", "pp", "bps"}
_LINE_TOLERANCE = 3.0
_MAX_TEXT_CELLS = 0.3      # acima disso o trecho é prosa, não tabela


def _is_value(word: dict) -> bool:
    return bool(_VALUE_RE.match(word["text"]))


def _group_lines(words: list[dict]) -> dict[float, list[dict]]:
    lines: dict[float, list[dict]] = {}
    top = None
    for w in sorted(words, key=lambda w: w["top"]):
        if top is None or w["top"] - top > _LINE_TOLERANCE:
            top = w["top"]
        lines.setdefault(top, []).append(w)
    return {t: _attach_signs(_attach_units(sorted(ws, key=lambda w: w["x0"])))
            for t, ws in lines.items()}


_SIGNS = {"-", "−", "–", "+"}


def _attach_signs(words: list[dict]) -> list[dict]:
    """"- 1 p.p." é um valor só: o sinal solto volta para o número à direita. Sem isso o
    sinal virava uma coluna própria e deslocava o cabeçalho das variações."""
    joined: list[dict] = []
    i = 0
    while i < len(words):
        w = words[i]
        nxt = words[i + 1] if i + 1 < len(words) else None
        if (nxt and w["text"] in _SIGNS and nxt["text"][:1].isdigit() and _is_value(nxt)
                and nxt["x0"] - w["x1"] <= w["bottom"] - w["top"]):
            joined.append({**nxt, "text": w["text"] + nxt["text"], "x0": w["x0"]})
            i += 2
        else:
            joined.append(w)
            i += 1
    return joined


def _attach_units(words: list[dict]) -> list[dict]:
    """"2 %" é um valor só: a unidade solta volta para o número à esquerda."""
    joined: list[dict] = []
    for w in words:
        last = joined[-1] if joined else None
        if (last and w["text"] in _UNIT_TOKENS and _is_value(last)
                and w["x0"] - last["x1"] <= w["bottom"] - w["top"]):
            sep = "" if w["text"] == "%" else " "
            joined[-1] = {**last, "text": last["text"] + sep + w["text"], "x1": w["x1"]}
        else:
            joined.append(w)
    return joined


def _is_data_line(words: list[dict]) -> bool:
    return any(_is_value(w) and not _YEAR_RE.match(w["text"]) and not _FOOTNOTE_RE.match(w["text"])
               for w in words)


def _column_spans(data_lines: list[list[dict]]) -> list[tuple[float, float]]:
    """Faixas horizontais ocupadas por números que se sobrepõem entre as linhas."""
    per_line = [[w for w in ws if _is_value(w) and not _FOOTNOTE_RE.match(w["text"])]
                for ws in data_lines]
    # Linhas com vários números são as tabulares; número solto no meio de uma frase não.
    rich = [v for v in per_line if len(v) >= 2] or per_line
    spans: list[list[float]] = []                # [x0, x1, apoio]
    for w in sorted((w for v in rich for w in v), key=lambda w: w["x0"]):
        if spans and w["x0"] < spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], w["x1"])
            spans[-1][2] += 1
        else:
            spans.append([w["x0"], w["x1"], 1])
    min_support = 2 if len(rich) >= 4 else 1
    return [(x0, x1) for x0, x1, support in spans if support >= min_support]


def _overlapping(word: dict, columns: list[tuple[float, float]]) -> int | None:
    best, best_overlap = None, 0.0
    for i, (x0, x1) in enumerate(columns):
        overlap = min(word["x1"], x1) - max(word["x0"], x0)
        if overlap > best_overlap:
            best, best_overlap = i, overlap
    return best


def _nearest(word: dict, columns: list[tuple[float, float]]) -> int:
    center = (word["x0"] + word["x1"]) / 2
    return min(range(len(columns)), key=lambda i: abs(sum(columns[i]) / 2 - center))


def _append(row: list[str], col: int, text: str) -> None:
    row[col] = f"{row[col]} {text}".strip()


def _header_rows(lines: list[list[dict]], columns: list[tuple[float, float]]) -> list[list[str]]:
    """Cabeçalho (uma linha por coluna, mesmo que o PDF use várias) seguido dos
    subtítulos que vierem entre ele e os dados."""
    header = [""] * (len(columns) + 1)
    subheaders: list[list[str]] = []
    has_column_header = False
    for words in lines:
        in_columns = [w for w in words if w["x1"] > columns[0][0]]
        if not in_columns and has_column_header:
            subheaders.append([" ".join(w["text"] for w in words)] + [""] * len(columns))
            continue
        has_column_header = has_column_header or bool(in_columns)
        for w in words:
            _append(header, _nearest(w, columns) + 1 if w in in_columns else 0, w["text"])
    return [header] + subheaders


def _data_row(words: list[dict], columns: list[tuple[float, float]]) -> list[str]:
    row = [""] * (len(columns) + 1)
    for w in sorted(words, key=lambda w: w["x0"]):
        col = _overlapping(w, columns)
        if col is None and _is_value(w) and w["x0"] > columns[0][1]:
            col = _nearest(w, columns)
        # Texto que avança sobre a primeira coluna continua sendo rótulo.
        if col is None or (not _is_value(w) and w["x0"] < columns[0][0] - 2):
            _append(row, 0, w["text"])
        else:
            _append(row, col + 1, w["text"])
    return row


# ── linhas lógicas ───────────────────────────────────────────────────────────────

def _is_prose(data_rows: list[list[str]]) -> bool:
    """Em tabela o texto fica no rótulo; colunas cheias de palavras são frases cortadas."""
    cells = [c for row in data_rows for c in row[1:] if c]
    wordy = sum(not any(_VALUE_RE.match(t) for t in c.split()) for c in cells)
    return bool(cells) and wordy / len(cells) > _MAX_TEXT_CELLS


def _word_content_type(text: str) -> str:
    """
    'numeric' → valor financeiro (número, %, p.p., traço placeholder)
    'label'   → texto descritivo ((fees), (capital), nomes, conectores)
    """
    t = text.strip()
    if not t:
        return "label"
    return "numeric" if _VALUE_RE.match(t) or t == "p.p." else "label"


def _classify_line_by_content(words: list[dict]) -> str:
    types = {_word_content_type(w["text"]) for w in words if w["text"].strip()}
    has_n = "numeric" in types
    has_l = "label"   in types
    if has_n and has_l: return "data"
    if has_n:           return "values"
    return "label"


def _median_line_spacing(lines: dict[float, list[dict]], sorted_tops: list[float]) -> float:
    numeric_tops = [
        t for t in sorted_tops
        if any(_word_content_type(w["text"]) == "numeric" for w in lines[t])
    ]
    if len(numeric_tops) < 2:
        return 15.0
    deltas = [numeric_tops[i+1] - numeric_tops[i] for i in range(len(numeric_tops)-1)]
    return sorted(deltas)[len(deltas) // 2]


# ── classificação e mesclagem de linhas ────────────────────────────────────────

def _classify_and_merge_lines(
    lines:       dict[float, list[dict]],
    sorted_tops: list[float],
) -> list[dict]:
    """
    Classifica linhas por CONTEÚDO e mescla linhas adjacentes que formam
    uma única linha lógica.

    Padrões:
      A: label → values → label  (span pequeno → uma linha)
      B: label → values           (label acima dos valores)
      C: values → label           (label abaixo dos valores, mesma linha física)
      D: data completo + values→label adjacentes → duas linhas distintas
      E: label (+ label adjacente) → subheader
    """
    median_sp = _median_line_spacing(lines, sorted_tops)
    threshold = median_sp * 0.5     # linhas dentro de 50% do espaçamento → mesma linha lógica

    classified = [
        {"top": t, "words": lines[t], "type": _classify_line_by_content(lines[t])}
        for t in sorted_tops
    ]

    merged = []
    i = 0
    while i < len(classified):
        cur  = classified[i]
        nxt  = classified[i+1] if i+1 < len(classified) else None
        nxt2 = classified[i+2] if i+2 < len(classified) else None

        d01  = (nxt["top"]  - cur["top"]) if nxt         else 9999.
        d12  = (nxt2["top"] - nxt["top"]) if (nxt and nxt2) else 9999.
        span = (nxt2["top"] - cur["top"]) if (nxt and nxt2) else 9999.

        # A: label → values → label (span pequeno)
        if (cur["type"] == "label" and
                nxt  and nxt["type"]  == "values" and
                nxt2 and nxt2["type"] == "label" and
                span <= threshold * 2):
            merged.append({"words": cur["words"] + nxt["words"] + nxt2["words"],
                           "type": "data", "top": cur["top"]})
            i += 3; continue

        # B: label → values (delta pequeno)
        if (cur["type"] == "label" and
                nxt and nxt["type"] == "values" and d01 <= threshold):
            merged.append({"words": cur["words"] + nxt["words"],
                           "type": "data", "top": cur["top"]})
            i += 2; continue

        # C: values → label (delta pequeno)
        if (cur["type"] == "values" and
                nxt and nxt["type"] == "label" and d01 <= threshold):
            merged.append({"words": cur["words"] + nxt["words"],
                           "type": "data", "top": cur["top"]})
            i += 2; continue

        # D: linha data completa + values+label adjacentes formam outra linha
        # ex: Treasury com valores próprios + Gestão de Patrimônio abaixo
        if (cur["type"] == "data" and
                nxt  and nxt["type"]  == "values" and
                nxt2 and nxt2["type"] == "label" and d12 <= threshold):
            merged.append({"words": cur["words"],
                           "type": "data", "top": cur["top"]})
            merged.append({"words": nxt["words"] + nxt2["words"],
                           "type": "data", "top": nxt["top"]})
            i += 3; continue

        # E: label sem values adjacente → subheader
        if cur["type"] == "label":
            if nxt and nxt["type"] == "label" and d01 <= threshold:
                merged.append({"words": cur["words"] + nxt["words"],
                               "type": "subheader", "top": cur["top"]})
                i += 2; continue
            merged.append({"words": cur["words"], "type": "subheader", "top": cur["top"]})
            i += 1; continue

        merged.append(cur)
        i += 1

    return merged


# ── grade ────────────────────────────────────────────────────────────────────────

def build_grid(words: list[dict]) -> list[list[str]] | None:
    """Palavras de uma tabela → linhas de células (a primeira é o cabeçalho).
    None quando não há colunas numéricas: o trecho segue como texto."""
    lines = _group_lines(words)
    tops = sorted(lines)
    data_tops = [t for t in tops if _is_data_line(lines[t])]
    columns = _column_spans([lines[t] for t in data_tops])
    if not columns:
        return None

    first = tops.index(data_tops[0])
    rows = _header_rows([lines[t] for t in tops[:first]], columns)
    body_start = len(rows)
    for line in _classify_and_merge_lines(lines, tops[first:]):
        if line["type"] == "subheader":
            text = " ".join(w["text"] for w in sorted(line["words"], key=lambda w: w["x0"]))
            rows.append([text] + [""] * len(columns))
        else:
            rows.append(_data_row(line["words"], columns))

    if _is_prose(rows[body_start:]):
        return None
    return rows if len(rows) >= 2 else None
