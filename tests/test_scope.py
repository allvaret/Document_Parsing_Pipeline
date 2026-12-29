"""Escopo da seção: consolidado da empresa ou segmento/investida."""

import pytest

from resumo.summarizer.models import Confidence, Section
from resumo.summarizer.scope import Scope, classify


def _section(title: str) -> Section:
    return Section(title, 1, Confidence.HIGH, ())


@pytest.mark.parametrize("title", [
    "Resultado por Segmento",
    "Resultados por segmentos de negócio",
    "Desempenho por Negócios",
    "Resultado por área de atuação",
])
def test_titulo_de_segmento_nao_e_consolidado(title):
    verdict = classify(_section(title))
    assert verdict.scope is Scope.SEGMENT
    assert not verdict.consolidated
    assert title in verdict.reason          # sem recusa silenciosa: o motivo fica


@pytest.mark.parametrize("title", [
    "Destaques do Trimestre",
    "Principais Indicadores",
    "Demonstração do Resultado Consolidado",
])
def test_titulo_comum_e_consolidado(title):
    verdict = classify(_section(title))
    assert verdict.consolidated
    assert verdict.reason is None


# ---- cabeçalho de investidas dentro de uma seção (Itaúsa: "Anexos") ----

from resumo.summarizer.indicator_extractor import IndicatorExtractor
from resumo.summarizer.models import ContentItem, ContentType
from resumo.summarizer.scope import classify_tables

_TABLE = (
    "| R$ milhões | 3T26 | 3T25 | Δ |\n| --- | --- | --- | --- |\n"
    "| Receita Líquida | 2.336 | 2.128 | 9,8% |"
)


def _text(text):
    return ContentItem(ContentType.TEXT, Confidence.HIGH, text=text)


def _table(markdown=_TABLE):
    return ContentItem(ContentType.TABLE, Confidence.HIGH, markdown=markdown, page=13,
                       unit="R$ milhões")


def test_cabecalho_de_investidas_vale_para_as_tabelas_seguintes():
    section = Section("Anexos", 11, Confidence.HIGH, (
        _table(),
        _text("6.  6.1. Desempenho financeiro das investidas  Colocamos nossos valores em ação"),
        _table(),
    ))
    antes, depois = classify_tables(section)
    assert antes.consolidated
    assert depois.scope is Scope.INVESTEE
    assert "investidas" in depois.reason


def test_frase_solta_sobre_investidas_nao_marca():
    section = Section("Destaques", 1, Confidence.HIGH, (
        _text("Neste trimestre, o desempenho das investidas foi positivo."),
        _table(),
    ))
    assert classify_tables(section)[0].consolidated


def test_extrator_ignora_tabela_de_investida():
    consolidated = Section("Destaques", 1, Confidence.HIGH, (_table(),))
    annex = Section("Anexos", 11, Confidence.HIGH, (
        _text("6.1. Desempenho financeiro das investidas"), _table(),))
    assert [i.nome for i in IndicatorExtractor.extract((annex,), period="3T26")] == []
    assert [i.nome for i in IndicatorExtractor.extract((consolidated,), period="3T26")] == [
        "Receita Total"]


def test_texto_de_investida_nao_vira_metrica_da_empresa():
    annex = Section("Anexos", 11, Confidence.HIGH, (
        _text("6.1. Desempenho financeiro das investidas"),
        _text("Celulose Solúvel (DWP): Receita Líquida de R$ 816 milhões e EBITDA de R$ 404 milhões"),
    ))
    assert IndicatorExtractor.extract((annex,), period="3T26") == []
