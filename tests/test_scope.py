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


# ---- legenda "Tabela N – Entidade | Demonstração" (BB Seguridade) ----

from resumo.summarizer.own_names import is_own, normalize

_OWN = frozenset({"bb seguridade", "bb seguridade participacoes"})


def _captioned(caption, markdown=_TABLE):
    return Section("Balanço Patrimonial", 49, Confidence.HIGH, (_text(caption), _table(markdown)))


def test_legenda_de_investida_tira_a_tabela_do_consolidado():
    section = _captioned("Tabela 47 – Brasildental | Demonstração do resultado Fluxo Trimestral")
    (verdict,) = classify_tables(section, _OWN)
    assert verdict.scope is Scope.INVESTEE
    assert "Brasildental" in verdict.reason


def test_legenda_da_propria_empresa_continua_consolidada():
    section = _captioned("Tabela 61 – BB Seguridade | Balanço patrimonial R$ mil")
    assert classify_tables(section, _OWN)[0].consolidated


def test_legenda_sem_nome_da_empresa_nao_decide_nada():
    """Sem `own` não dá para dizer que o sujeito é outra entidade: sinal desligado."""
    section = _captioned("Tabela 47 – Brasildental | Demonstração do resultado")
    assert classify_tables(section)[0].consolidated


def test_legenda_sem_barra_nao_vira_sujeito():
    section = _captioned("Tabela 5 – Balanço patrimonial R$ mil Set/25 Jun/26")
    assert classify_tables(section, _OWN)[0].consolidated


def test_proxima_legenda_da_empresa_encerra_a_anterior():
    section = Section("Anexo", 49, Confidence.HIGH, (
        _text("Tabela 47 – Brasildental | Demonstração do resultado"), _table(),
        _text("Tabela 61 – BB Seguridade | Demonstração do resultado"), _table(),
    ))
    first, second = classify_tables(section, _OWN)
    assert first.scope is Scope.INVESTEE and second.consolidated


def test_subsidiaria_com_sufixo_nao_e_a_propria_empresa():
    own = frozenset({"cemig"})
    assert is_own("Cemig", own) and not is_own("Cemig D", own) and not is_own("Cemig GT", own)
    assert normalize("BB Seguridade Participações S.A.") == "bb seguridade participacoes"


def test_extrator_com_nomes_ignora_tabela_de_investida():
    section = _captioned("Tabela 47 – Brasildental | Demonstração do resultado")
    assert IndicatorExtractor.extract((section,), period="3T26", own_names=_OWN) == []
    assert [i.nome for i in IndicatorExtractor.extract((section,), period="3T26")] == [
        "Receita Total"]


def test_legenda_vale_ate_a_proxima_mesmo_em_outra_secao():
    """BB: a tabela da BB Corretora fecha uma seção; o texto sobre ela abre a seguinte."""
    from resumo.summarizer.scope import classify_sections
    first = Section("Resultado", 52, Confidence.HIGH, (
        _text("Tabela 50 – BB Corretora | Demonstração do resultado"), _table()))
    second = Section("Lucro Líquido", 53, Confidence.HIGH, (
        _text("a margem líquida teve retração"), _table()))
    third = Section("Brasilseg", 54, Confidence.HIGH, (
        _text("Tabela 62 – BB Seguridade | Demonstração do resultado"), _table()))
    scopes = classify_sections((first, second, third), _OWN)
    assert [v.scope for v in scopes[1]] == [Scope.INVESTEE, Scope.INVESTEE]
    assert [v.consolidated for v in scopes[2]] == [True, True]


# ---- legenda "TABELA N – RESULTADOS DO X" depois de seção de segmento (Petrobras) ----

def test_resultados_do_x_depois_de_secao_de_segmento_e_segmento():
    from resumo.summarizer.scope import classify_sections
    segmento = Section("Resultados por segmento de negócio", 16, Confidence.HIGH, (
        _text("TABELA 7 - RESULTADO DA EXPLORAÇÃO E PRODUÇÃO"), _table()))
    refino = Section("Refino, Transporte e Comercialização", 18, Confidence.HIGH, (
        _text("TABELA 8 – RESULTADOS DO RTC"), _table()))
    reconciliacao = Section("Reconciliação do EBITDA Ajustado", 20, Confidence.HIGH, (
        _text("O EBITDA é um indicador calculado como sendo o lucro líquido"), _table()))
    scopes = classify_sections((segmento, refino, reconciliacao))
    assert [v.scope for v in scopes[1]] == [Scope.SEGMENT, Scope.SEGMENT]
    assert "RTC" in scopes[1][0].reason
    assert all(v.consolidated for v in scopes[2])      # a legenda de segmento não vaza


def test_resultados_do_x_sem_secao_de_segmento_nao_decide_nada():
    solo = Section("Destaques", 3, Confidence.HIGH, (
        _text("TABELA 2 – RESULTADOS DO TRIMESTRE"), _table()))
    assert classify_tables(solo)[0].consolidated


def test_resultado_do_periodo_ou_consolidado_continua_consolidado():
    from resumo.summarizer.scope import classify_sections
    segmento = Section("Resultados por segmento", 16, Confidence.HIGH, ())
    caso = Section("Demonstrações", 21, Confidence.HIGH, (
        _text("TABELA 11 - RESULTADO DO PERÍODO CONSOLIDADO"), _table()))
    assert classify_sections((segmento, caso))[1][1].consolidated
