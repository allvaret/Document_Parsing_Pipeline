"""
IndicatorExtractor — Extrai KPIs financeiros de tabelas e textos via regex.
"""

from __future__ import annotations

from dataclasses import dataclass

from .metric_labels import MetricSpec, match_metric
from .models import ContentItem, ContentType, Indicator, Section
from .scope import classify_sections, consolidated_texts, table_verdicts
from resumo.periods import Period, parse_period
from .text_metrics import TEXT_METRICS, find_in_text
from .table_view import Column, TableView, build_view, cell_kind, header_from_text, infer_period, inherit_columns, with_header



# Numa holding o texto livre só fornece o que a holding tem de próprio. "Índice de Eficiência de
# 37,5%" num tópico da Itaúsa é do Itaú Unibanco, e a frase não diz isso. As tabelas, que o
# escopo já separa, continuam fornecendo qualquer métrica.
_HOLDING_TEXT_METRICS = frozenset({"Lucro Líquido", "Patrimônio Líquido", "ROE"})


@dataclass
class _Candidate:
    indicator: Indicator
    key: tuple          # menor vence: (rank do período, tier do rótulo, página, -score, ordem)


class IndicatorExtractor:
    """Extrai indicadores financeiros de seções usando regex patterns."""

    @staticmethod
    def extract(
        sections: tuple[Section, ...],
        section_scores: dict[int, float] | None = None,
        period: str | None = None,
        own_names: frozenset[str] = frozenset(),
        holding: bool = False,
    ) -> list[Indicator]:
        """
        Extrai indicadores financeiros de tabelas e textos.

        Estratégia:
            1. Tabelas: cada linha cujo rótulo INTEIRO é uma métrica conhecida; o valor vem
               da coluna do período do relatório (`period`), a variação da coluna de
               variação desse período.
            2. Texto livre: só para o que nenhuma tabela trouxe.
            3. Para cada métrica fica o melhor candidato: tabela com o período no
               cabeçalho > rótulo preferido > página mais cedo > score da seção.

        Args:
            sections: Seções validadas.
            section_scores: section_index -> relevance_score (último critério de desempate).
            period: período do relatório ("3T26", "9M26"); sem ele vale a primeira coluna
                    de período de cada tabela.
            own_names: nomes da própria empresa (`own_names.own_names(ticker)`); com eles, a
                    tabela cuja legenda nomeia outra entidade fica fora do consolidado.
            holding: documento de holding; o texto livre só fornece `_HOLDING_TEXT_METRICS`.
        """
        section_scores = section_scores or {}

        views = IndicatorExtractor._views(sections, own_names)
        # O período é fato do documento inteiro: infere de TODAS as tabelas, não só das
        # consolidadas (poucas sobrariam para a regra "em duas ou mais tabelas").
        target = IndicatorExtractor.target_period(sections, period)

        candidates: list[_Candidate] = []
        order = 0
        for sec_idx, section, item, view in views:
            for row in view.rows:
                order += 1
                found = IndicatorExtractor._candidate_from_row(
                    view, row, target, sec_idx, item.page, item.unit)
                if found is None:
                    continue
                ind, rank, tier = found
                page = item.page if item.page is not None else section.page
                candidates.append(_Candidate(
                    ind, (rank, tier, page, -section_scores.get(sec_idx, 0.0), order)))

        found_names = {c.indicator.nome for c in candidates}
        if holding:
            found_names |= {m.name for m in TEXT_METRICS} - _HOLDING_TEXT_METRICS
        scopes = classify_sections(sections, own_names)
        for sec_idx, section in enumerate(sections):
            for item in consolidated_texts(section, scopes[sec_idx]):
                for name, value, variation in find_in_text(item.text, found_names):
                    order += 1
                    page = item.page if item.page is not None else section.page
                    candidates.append(_Candidate(
                        Indicator(nome=name, valor=value, variacao=variation,
                                  source_section=sec_idx, page=page),
                        (9, 0, page, -section_scores.get(sec_idx, 0.0), order)))
                    found_names.add(name)

        best: dict[str, _Candidate] = {}
        for cand in candidates:
            current = best.get(cand.indicator.nome)
            if current is None or cand.key < current.key:
                best[cand.indicator.nome] = cand
        return [c.indicator for c in best.values()]

    @staticmethod
    def _views(
        sections: tuple[Section, ...], own: frozenset[str] = frozenset(),
        consolidated_only: bool = True,
    ) -> list[tuple[int, Section, ContentItem, TableView]]:
        views: list[tuple[int, Section, ContentItem, TableView]] = []
        scopes = classify_sections(sections, own)
        for sec_idx, section in enumerate(sections):
            # dado de segmento/investida não é o da empresa: a tabela fora do consolidado
            # não entra (o motivo fica no veredito de `scope.classify_sections`)
            previous: tuple[int | None, TableView] | None = None   # (página, última com cabeçalho)
            before = IndicatorExtractor._text_before_tables(section)
            for item, verdict, text in zip(
                    section.table_items, table_verdicts(section, scopes[sec_idx]), before):
                view = build_view(item.markdown)
                if view is None:
                    continue
                if text:
                    view = with_header(view, header_from_text(text, len(view.header)))
                if previous is not None and previous[0] == item.page:
                    view = inherit_columns(view, previous[1])
                if view.has_periods:
                    previous = (item.page, view)
                if consolidated_only and not verdict.consolidated:
                    continue
                views.append((sec_idx, section, item, view))
        return views

    @staticmethod
    def _text_before_tables(section: Section) -> list[str | None]:
        """Para cada tabela (ordem de `table_items`), o texto que vem logo antes dela."""
        before: list[str | None] = []
        last_text: str | None = None
        for item in section.content:
            if item.type == ContentType.TEXT and item.text:
                last_text = item.text
            elif item.type == ContentType.TABLE and item.markdown:
                before.append(last_text)
                last_text = None
        return before

    @staticmethod
    def target_period(sections: tuple[Section, ...], period: str | None) -> Period | None:
        """Período-alvo do relatório: o da capa/identificação ou, sem ele, o inferido das
        tabelas. Compartilhado com `investees`, para as duas leituras usarem a mesma coluna."""
        views = IndicatorExtractor._views(sections, consolidated_only=False)
        return parse_period(period) or infer_period([v for *_, v in views])

    @staticmethod
    def _candidate_from_row(
        view: TableView,
        row: list[str],
        target: Period | None,
        section_index: int,
        page: int | None,
        unit: str | None,
    ) -> tuple[Indicator, int, int] | None:
        """(indicador, rank do período, tier do rótulo) de uma linha, ou None."""
        if not row or not row[0].strip():
            return None
        matched = match_metric(row[0])
        if matched is None:
            return None
        spec, tier = matched
        cells = row + [""] * (len(view.header) - len(row))

        if view.has_periods:
            read = IndicatorExtractor._read_by_header(view, cells, spec, target)
        else:
            read = IndicatorExtractor._read_by_position(cells, spec)
        if read is None:
            return None
        value, variation, period, rank = read
        return (
            Indicator(nome=spec.name, valor=value, variacao=variation,
                      periodo=period.label() if period else None,
                      source_section=section_index, page=page, unit=unit),
            rank, tier,
        )

    @staticmethod
    def _read_by_header(
        view: TableView, cells: list[str], spec: MetricSpec, target: Period | None,
    ) -> tuple[str, str | None, Period, int] | None:
        """Valor na coluna do período do relatório; variação na coluna desse período.

        None quando a tabela tem períodos e nenhum é o do relatório (tabela de outro
        período, de segmento acumulado, etc.): ler "a primeira coluna" ali daria o dado errado."""
        values = [c for c in view.columns if c.kind == "value" and c.period]
        wanted = target.quarterly if target else values[0].period.quarterly
        column, rank = next(((c, 0) for c in values if c.period == wanted), (None, 0))
        if column is None:
            column = next((c for c in values if c.period.cumulative
                           and c.period.quarterly == wanted), None)
            rank = 1
        if column is None:
            return None

        value = IndicatorExtractor._value_text(cells[column.index], spec)
        if value is None:
            return None
        return value, IndicatorExtractor._variation_for(view, cells, column), column.period, rank

    @staticmethod
    def _variation_for(view: TableView, cells: list[str], value: Column) -> str | None:
        period = value.period

        def preference(col: Column) -> int:
            if col.yoy or col.base == period.minus_year():
                return 0
            if col.qoq or col.base == period.previous_quarter():
                return 1
            return 2

        options = sorted((c for c in view.columns
                          if c.kind == "variation" and c.numerator == period),
                         key=preference)
        for col in options:
            text = IndicatorExtractor._variation_text(cells[col.index])
            if text:
                return text
        return None

    @staticmethod
    def _read_by_position(
        cells: list[str], spec: MetricSpec,
    ) -> tuple[str, str | None, None, int] | None:
        """Tabela sem períodos no cabeçalho: primeira célula do tipo do valor, e a primeira
        variação depois dela. Rank 2: só vale se nenhuma tabela com período trouxe a métrica."""
        wanted = ("percent",) if spec.percent else ("number",)
        for i, cell in enumerate(cells[1:], start=1):
            if cell_kind(cell) not in wanted:
                continue
            for after in cells[i + 1:]:
                # Sem cabeçalho, só % e p.p. são variação: um número solto é outra coluna.
                variation = (IndicatorExtractor._variation_text(after)
                             if cell_kind(after) in ("percent", "points") else None)
                if variation:
                    return cell.strip(), variation, None, 2
            return cell.strip(), None, None, 2
        if spec.percent:                      # "Índice de eficiência 39,1": % sem o sinal
            for cell in cells[1:]:
                if cell_kind(cell) == "number":
                    return cell.strip() + "%", None, None, 2
        return None

    @staticmethod
    def _value_text(cell: str, spec: MetricSpec) -> str | None:
        kind = cell_kind(cell)
        if spec.percent:
            if kind == "percent":
                return cell.strip()
            return cell.strip() + "%" if kind == "number" else None
        return cell.strip() if kind == "number" else None

    @staticmethod
    def _variation_text(cell: str) -> str | None:
        """Variação como texto: "(24,2)" -> "-24,2". Só % ou p.p., ou número em coluna de
        variação; múltiplos ("0,13x") e traços não são variação."""
        if cell_kind(cell) not in ("percent", "points", "number"):
            return None
        text = cell.strip().replace("−", "-").replace("–", "-")
        if text.startswith("(") and text.endswith(")"):
            text = "-" + text[1:-1]
        return text
