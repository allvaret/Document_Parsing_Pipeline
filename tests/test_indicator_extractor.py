from resumo.summarizer.indicator_extractor import IndicatorExtractor
from resumo.summarizer.models import Confidence, ContentItem, ContentType, Section


def _section(*tables, title="Resultados", page=0):
    items = tuple(ContentItem(ContentType.TABLE, Confidence.HIGH, markdown=md, page=pg, unit="R$ milhões")
                  for md, pg in tables)
    return Section(title, page, Confidence.HIGH, items)


def _extract(*tables, period="3T26", title="Resultados"):
    sections = (_section(*tables, title=title),)
    return {i.nome: i for i in IndicatorExtractor.extract(sections, period=period)}


QUARTER = """| R$ milhões | 3T26 | 3T25 | Δ a/a | 2T26 | Δ t/t | 9M26 | 9M25 | Δ a/a |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Receita líquida | 10.599 | 10.420 | 2% | 10.498 | 1% | 30.355 | 27.343 | 11% |
| EBITDA ajustado | 3.327 | 4.369 | -24% | 3.676 | -9% | 10.833 | 10.870 | 0% |
| Dívida bruta / UDM EBITDA ajustado (x) | 1,2 | 1,3 | -8% | 1,2 | 0% | 1,2 | 1,3 | 0% |
| ROE sobre PL médio (%)1 | 20,7% | 18,2% | 2,4 p.p. | 19,0% | 1,7 p.p. | 21,0% | 18,0% | 3,0 p.p. |"""


def test_valor_da_coluna_do_periodo_e_variacao_anual():
    got = _extract((QUARTER, 4))
    assert (got["EBITDA"].valor, got["EBITDA"].variacao, got["EBITDA"].periodo) == ("3.327", "-24%", "3T26")
    assert got["EBITDA"].page == 4 and got["EBITDA"].unit == "R$ milhões"


def test_indice_nao_vira_ebitda():
    assert _extract((QUARTER, 0))["EBITDA"].valor == "3.327"


def test_percentual_valor_em_percentual_variacao_em_pontos():
    roe = _extract((QUARTER, 0))["ROE"]
    assert (roe.valor, roe.variacao) == ("20,7%", "2,4 p.p.")


def test_periodo_acumulado_escolhe_o_trimestre():
    assert _extract((QUARTER, 0), period="9M26")["Receita Total"].valor == "10.599"


def test_variacao_entre_parenteses_vira_negativa():
    md = """| R$ milhões | 3T26 | 2T26 | 3T26 X 2T26 | Variação (%) 3T26 X 3T25 |
| --- | --- | --- | --- | --- |
| Lucro líquido - Acionistas Petrobras | 39.750 | 52.445 | (24,2) | 21,5 |"""
    ll = _extract((md, 0))["Lucro Líquido"]
    assert (ll.valor, ll.variacao) == ("39.750", "21,5")          # a/a preferida a t/t


def test_tabela_de_outro_periodo_e_rejeitada():
    md = "| R$ milhões | 9M25 | 9M24 |\n| --- | --- | --- |\n| EBITDA | 1.000 | 900 |"
    assert "EBITDA" not in _extract((md, 0))


def test_tabela_com_o_periodo_vence_tabela_sem_cabecalho_mesmo_em_pagina_posterior():
    no_header = "|  |  |  |\n| --- | --- | --- |\n| EBITDA Ajustado | 1.856 | 1.962 |"
    got = _extract((no_header, 2), (QUARTER, 30))
    assert got["EBITDA"].valor == "3.327"


def test_sem_cabecalho_valor_e_primeira_celula_e_variacao_so_percentual():
    md = "|  |  |  |\n| --- | --- | --- |\n| Patrimônio Líquido | 505.631 | 417.587 |"
    pl = _extract((md, 0))["Patrimônio Líquido"]
    assert (pl.valor, pl.variacao, pl.periodo) == ("505.631", None, None)


def test_secao_de_segmento_nao_vale_como_empresa():
    assert _extract((QUARTER, 0), title="Resultados por segmento de negócio") == {}


def test_desempate_pagina_mais_cedo():
    later = QUARTER.replace("3.327", "999")
    assert _extract((later, 9), (QUARTER, 3))["EBITDA"].valor == "3.327"


def test_periodo_inferido_dos_cabecalhos_quando_a_capa_nao_informa():
    """Balanço datado traz o período mais antigo na primeira coluna ('Set/25 Jun/26 Set/26')."""
    dated = """| R$ mil | Set/25 | Jun/26 | Set/26 | s/Set/25 | s/Jun/26 |
| --- | --- | --- | --- | --- | --- |
| Patrimônio líquido | 7.034.695 | 6.796.380 | 7.712.911 | 9,6 | 13,5 |"""
    summary = """| R$ milhões | 3T26 | 3T25 | Var. A/A % |
| --- | --- | --- | --- |
| Receita líquida | 123,3 | 133,3 | -7,5% |"""
    got = _extract((dated, 5), (summary, 1), period=None)
    assert got["Patrimônio Líquido"].valor == "7.712.911" and got["Receita Total"].periodo == "3T26"


def test_texto_so_entra_quando_nenhuma_tabela_trouxe_a_metrica():
    section = Section("Resultado", 0, Confidence.HIGH, (
        ContentItem(ContentType.TEXT, Confidence.HIGH,
                    text="O lucro líquido totalizou US$ 1,3 bilhão, 54% menor a/a. O EBITDA ajustado foi de R$ 9 bilhões."),
        ContentItem(ContentType.TABLE, Confidence.HIGH, markdown=QUARTER, page=1),
    ))
    got = {i.nome: i for i in IndicatorExtractor.extract((section,), period="3T26")}
    assert got["EBITDA"].valor == "3.327"                                  # tabela vence o texto
    assert (got["Lucro Líquido"].valor, got["Lucro Líquido"].variacao) == ("US$ 1,3 bilhão", "-54%")


def test_fragmento_sem_cabecalho_herda_as_colunas_do_balanco_datado():
    """BB Seguridade p10: o parser parte o balanço; só o 1º pedaço leva 'Set/25 | Jun/26 | Set/26'.
    Sem herdar as colunas, valeria a primeira (a mais antiga, 11.751.825)."""
    head = ("| R$ mil | Set/25 | Jun/26 | Set/26 | s/Set/25 | s/Jun/26 |\n"
            "| --- | --- | --- | --- | --- | --- |\n"
            "| Ativo | 11.770.639 | 13.300.996 | 12.144.911 | 3,2 | (8,7) |")
    fragment = ("|  |  |  |  |  |  |\n| --- | --- | --- | --- | --- | --- |\n"
                "| Patrimônio líquido | 11.751.825 | 9.435.098 | 12.125.251 | 3,2 | 28,5 |")
    found = _extract((head, 10), (fragment, 10))
    assert found["Patrimônio Líquido"].valor == "12.125.251"
    assert found["Patrimônio Líquido"].variacao == "3,2"


def test_fragmento_de_outra_pagina_nao_herda_colunas():
    head = ("| R$ mil | Set/25 | Jun/26 | Set/26 | s/Set/25 | s/Jun/26 |\n"
            "| --- | --- | --- | --- | --- | --- |\n"
            "| Ativo | 11.770.639 | 13.300.996 | 12.144.911 | 3,2 | (8,7) |")
    fragment = ("|  |  |  |  |  |  |\n| --- | --- | --- | --- | --- | --- |\n"
                "| Patrimônio líquido | 11.751.825 | 9.435.098 | 12.125.251 | 3,2 | 28,5 |")
    found = _extract((head, 10), (fragment, 11))
    assert found["Patrimônio Líquido"].valor != "12.125.251"


def test_lucro_gerencial_recorrente_da_holding_e_o_lucro_liquido():
    table = ("| R$ mil | 3T25 | 2T26 | 3T26 | s/3T25 | s/2T26 |\n| --- | --- | --- | --- | --- | --- |\n"
             "| Lucro líquido gerencial recorrente | 2.561.929 | 2.151.702 | 2.432.098 | (5,1) | 13,0 |")
    found = _extract((table, 4))
    assert found["Lucro Líquido"].valor == "2.432.098"
    assert found["Lucro Líquido"].variacao == "-5,1"


def test_lucro_liquido_recorrente_simples_continua_fora():
    table = ("| R$ milhões | 3T26 | 3T25 | Δ |\n| --- | --- | --- | --- |\n"
             "| Lucro Líquido Recorrente | 25 | 46 | -44,8% |")
    assert "Lucro Líquido" not in _extract((table, 3))


def _cemig_section():
    from resumo.summarizer.models import ContentItem
    empty = "|  |  |  |  |\n| --- | --- | --- | --- |\n"
    t1 = ContentItem(ContentType.TEXT, Confidence.HIGH, text="1T26 1T25 VAR. % Destaques Operacionais")
    a = ContentItem(ContentType.TABLE, Confidence.HIGH, page=3,
                    markdown=empty + "| Energia distribuída (MWh) | 13.454.458 | 13.503.030 | -0,4% |")
    t2 = ContentItem(ContentType.TEXT, Confidence.HIGH, text="Destaques Financeiros (R$ milhões)")
    b = ContentItem(ContentType.TABLE, Confidence.HIGH, page=3, unit="R$ milhões",
                    markdown=empty + "| Receita operacional líquida | 10.462,5 | 9.844,2 | 6,3% |\n"
                                     "| EBITDA Ajustado | 1.788,2 | 1.799,1 | -0,6% |\n"
                                     "| Lucro Líquido | 979,0 | 1.038,7 | -5,8% |")
    return Section("Indicadores Financeiros e Operacionais", 3, Confidence.HIGH, (t1, a, t2, b))


def test_cabecalho_deixado_em_texto_antes_da_tabela_e_reconstruido():
    """Cemig 1T26: '1T26 1T25 VAR. %' veio como texto e as tabelas, sem cabeçalho, eram lidas
    pela posição (e perdiam para tabelas de outras páginas)."""
    found = {i.nome: i for i in IndicatorExtractor.extract((_cemig_section(),), period="1T26")}
    assert found["Receita Total"].valor == "10.462,5" and found["Receita Total"].variacao == "6,3%"
    assert found["EBITDA"].valor == "1.788,2" and found["EBITDA"].variacao == "-0,6%"
    assert found["Lucro Líquido"].valor == "979,0"


def test_texto_que_nao_e_fila_de_periodos_nao_vira_cabecalho():
    from resumo.summarizer.table_view import header_from_text
    assert header_from_text("Destaques Financeiros (R$ milhões)", 4) is None
    assert header_from_text("1T26 1T25 VAR. % Destaques", 5) is None      # nº de colunas não bate
    assert header_from_text("1T26 1T25 VAR. % Destaques", 4) == ["", "1T26", "1T25", "VAR. %"]


def _only_text(*texts):
    from resumo.summarizer.models import ContentItem
    return (Section("Destaques", 4, Confidence.HIGH, tuple(
        ContentItem(ContentType.TEXT, Confidence.HIGH, text=t) for t in texts)),)


def test_holding_nao_aceita_do_texto_a_eficiencia_de_uma_investida():
    """Itaúsa: 'Índice de Eficiência de 37,5% no consolidado' é do Itaú Unibanco."""
    sections = _only_text(
        "Índice de Eficiência de 37,5% no consolidado e 35,6% no Brasil.",
        "O lucro líquido foi de R$ 4,9 bilhões no trimestre.")
    comum = {i.nome for i in IndicatorExtractor.extract(sections, period="3T26")}
    holding = {i.nome for i in IndicatorExtractor.extract(sections, period="3T26", holding=True)}
    assert comum == {"Índice de Eficiência", "Lucro Líquido"}
    assert holding == {"Lucro Líquido"}      # o texto ainda fornece o lucro da própria holding
