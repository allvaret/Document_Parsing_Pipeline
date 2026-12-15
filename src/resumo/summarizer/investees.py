"""Investidas de uma holding, lidas das tabelas do próprio relatório.

Uma tabela tem um grupo de investidas quando uma linha-pai ("âncora") tem nome de
investidas: "Resultado Recorrente das empresas investidas", "Resultado das participações",
"Equivalência patrimonial". As linhas-filhas com cara de empresa são as investidas.

Não há âncora "por soma" (linha cujo valor é a soma das de baixo): foi tentada e medida nos
PDFs de `assets/`, e fechar a conta por acaso é comum (Petrobras: "Participações
governamentais"; banco: "Nível I"; Cemig: "Carga Própria + GD").

A âncora sozinha NÃO prova holding: empresa comum tem a linha de DRE "Resultado de equivalência
patrimonial" (Petrobras, Vale, Klabin). Quem decide é `holding.py`, que soma outros sinais.

O valor lido é a CONTRIBUIÇÃO da investida ao resultado da holding (equivalência), não o
lucro da própria investida. Mesma coluna de período do extrator (`_read_by_header`).

Só é chamado para documento marcado como holding (ver `holding.py`); `find_groups` é puro
e também alimenta a detecção por busca.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from resumo.periods import Period

from .indicator_extractor import IndicatorExtractor
from .metric_labels import MetricSpec, match_metric, normalize_label
from .models import ContentItem, Indicator, Investee, Section
from .table_view import TableView, build_view, cell_kind, clean_label

CONTRIBUTION = "Contribuição ao resultado"
_SPEC = MetricSpec(CONTRIBUTION, False, ())

_ANCHOR = re.compile(
    r"(?:resultado|lucro|receita)s?(?: recorrentes?)? (?:das?|dos|de)"
    r"(?: suas| nossas)?(?: empresas)? (?:investidas|controladas|coligadas|participadas"
    r"|participacoes)"
    r"|^equivalencia patrimonial|^resultado de equivalencia patrimonial"
    r"|^resultado de participacoes")
# Fim do bloco de investidas numa âncora nomeada (começa a parte própria da holding).
_END_OF_BLOCK = re.compile(
    r"^(?:resultado proprio|resultado financeiro|lucro|despesas?|total|ir/cs|"
    r"imposto|ebitda|margem|patrimonio)")
# Rótulos que não são empresa, mesmo com cara de nome próprio.
_NOT_ENTITY = re.compile(
    r"\b(?:setor|negocios?|segmentos?|variacao|dividendos?|jcp|outr[oa]s?|resultado|receitas?|"
    r"despesas?|custos?|lucro|prejuizo|total|imposto|tributari[ao]s?|ebitda|margem|"
    r"ativo|passivo|patrimonio|caixa|divida|capex|roe|roae|eliminacoes?|ajustes?|"
    r"consolidado|holding|rentabilidade|doacoes|financeir[oa]s?|itens?|reconciliacao|"
    r"depreciacao|amortizacao|depleção|deplecao|perdas?|baixas?|provisao|provisoes|reversao|"
    r"ganhos?|juros|variacoes?|pagamentos?|recebimentos?|aumento|reducao)\b")
_MAX_WORDS = 5
_MIN_GROUP = 2


@dataclass
class _Group:
    anchor: str
    names: list[str]
    rows: list[list[str]]
    view: TableView
    section_index: int
    item: ContentItem
    order: int = 0


@dataclass
class RosterResult:
    investees: list[Investee] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    anchored: bool = False             # há ao menos um grupo (nomeado ou por soma)


def parse_br(cell: str) -> float | None:
    """'5.241' -> 5241.0; '(10)' -> -10.0; '1,5' -> 1.5; traço/texto -> None."""
    if cell_kind(cell) != "number":
        return None
    text = cell.strip().replace("R$", "").replace("US$", "").replace("−", "-").replace("–", "-")
    negative = text.startswith("(") or text.startswith("-")
    text = text.strip("()+- ").replace(".", "").replace(",", ".")
    try:
        number = float(text)
    except ValueError:
        return None
    return -number if negative else number


def _is_entity(label: str) -> bool:
    """Rótulo com cara de empresa: nome próprio curto, que não é métrica nem conta contábil."""
    clean = clean_label(label)
    if not clean or not clean[0].isalpha() or not clean[0].isupper() or "," in clean:
        return False                      # nome de empresa não tem vírgula; conta contábil tem
    if len(clean.split()) > _MAX_WORDS or match_metric(clean) is not None:
        return False
    return not _NOT_ENTITY.search(normalize_label(clean))


def _named_group(view: TableView, start: int) -> list[int]:
    """Linhas-filhas de uma âncora nomeada, até o início da parte própria da holding."""
    children: list[int] = []
    for i in range(start + 1, len(view.rows)):
        label = view.rows[i][0] if view.rows[i] else ""
        norm = normalize_label(label)
        if _ANCHOR.search(norm) or _END_OF_BLOCK.match(norm):
            break
        if _is_entity(label):
            children.append(i)
    return children


def _cell(row: list[str], index: int) -> str:
    return row[index] if index < len(row) else ""


def find_groups(sections: tuple[Section, ...], target: Period | None) -> list[_Group]:
    """Todos os grupos de investidas (uma âncora e seus filhos por tabela), sem escolher."""
    groups: list[_Group] = []
    order = 0
    for sec_idx, section in enumerate(sections):
        for item in section.table_items:
            view = build_view(item.markdown)
            if view is None:
                continue
            for i, row in enumerate(view.rows):
                if not row or not _ANCHOR.search(normalize_label(row[0])):
                    continue
                order += 1
                children = _named_group(view, i)
                if len(children) < _MIN_GROUP:
                    continue
                groups.append(_Group(
                    anchor=clean_label(row[0]),
                    names=[clean_label(view.rows[c][0]) for c in children],
                    rows=[view.rows[c] for c in children], view=view,
                    section_index=sec_idx, item=item, order=order))
    return groups


def find_investees(
    sections: tuple[Section, ...], target: Period | None,
) -> RosterResult:
    """Investidas e a contribuição de cada uma. Sem grupo, lista vazia e o motivo."""
    groups = find_groups(sections, target)
    result = RosterResult()
    if not groups:
        result.reasons.append("nenhuma tabela com investidas encontrada")
        return result
    result.anchored = True

    # O grupo com mais investidas; empate, o primeiro: o relatório abre com a tabela resumo e
    # repete nomes em conciliações menores.
    best_len = max(len(g.names) for g in groups)
    group = min((g for g in groups if len(g.names) == best_len), key=lambda g: g.order)
    result.reasons.append(f"{len(group.names)} investidas sob '{group.anchor}'")

    page = group.item.page if group.item.page is not None else sections[group.section_index].page
    seen: set[str] = set()
    for name, row in zip(group.names, group.rows):
        key = normalize_label(name)
        if key in seen:
            continue
        seen.add(key)
        cells = row + [""] * (len(group.view.header) - len(row))
        # Sem períodos no cabeçalho vale a posição, como no extrator.
        read = (IndicatorExtractor._read_by_header(group.view, cells, _SPEC, target)
                if group.view.has_periods else
                IndicatorExtractor._read_by_position(cells, _SPEC))
        indicators: list[Indicator] = []
        if read is not None:
            value, variation, period, _ = read
            indicators.append(Indicator(
                nome=CONTRIBUTION, valor=value, variacao=variation,
                periodo=period.label() if period else None,
                source_section=group.section_index, page=page, unit=group.item.unit))
        result.investees.append(Investee(nome=name, origem=group.anchor, indicadores=indicators))
    _fill_shares(result)
    return result


def _fill_shares(result: RosterResult) -> None:
    """Participação de cada investida no total das contribuições listadas (determinístico).

    Base = soma das contribuições lidas, não a linha-âncora: a âncora pode incluir empresa que o
    relatório não detalha (BB Corretora). Sem total positivo não há percentual (evita divisão
    por zero e participação sem sentido com contribuições de sinais opostos).
    """
    values = {id(i): parse_br(i.indicadores[0].valor or "") if i.indicadores else None
              for i in result.investees}
    total = sum(v for v in values.values() if v is not None)
    if total <= 0:
        return
    for inv in result.investees:
        value = values[id(inv)]
        if value is not None:
            inv.participacao = round(value / total * 100, 1)
    result.reasons.append(
        "participação sobre o total das contribuições listadas ("
        + f"{total:,.0f}".replace(",", ".") + ")")
