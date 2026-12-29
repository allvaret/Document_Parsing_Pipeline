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
