"""Marcador de holding e contribuição por investida (tabelas no formato real do Itaúsa e da
BB Seguridade). As regras de investidas só valem para documento marcado."""

import pytest

from resumo.periods import parse_period
from resumo.summarizer import holding as holding_mod
from resumo.summarizer.assembler import SummaryAssembler
from resumo.summarizer.holding import HoldingDetector, manual_mark
from resumo.summarizer.investees import CONTRIBUTION, find_investees, parse_br
from resumo.summarizer.models import Confidence, ContentItem, ContentType, Section
from resumo.summarizer.validator import InputValidator

ITAUSA = """| R$ milhões | 3T26 | 3T25 | ∆% | 9M26 | 9M25 | ∆% |
| --- | --- | --- | --- | --- | --- | --- |
| Resultado Recorrente das empresas investidas | 5.241 | 4.307 | 21,7% | 14.602 | 12.710 | 14,9% |
| Setor Financeiro | 4.693 | 4.085 | 14,9% | 13.544 | 12.157 | 11,4% |
| Itaú Unibanco2 | 4.693 | 4.085 | 14,9% | 13.544 | 12.157 | 11,4% |
| Setor Não Financeiro | 593 | 267 | 121,7% | 1.188 | 719 | 65,4% |
| Dexco | (10) | (17) | -45,0% | 13 | 18 | -29,6% |
| Alpargatas | 55 | 50 | 9,1% | 162 | 114 | 41,6% |
| Aegea Saneamento3 | 158 | (11) | n.a. | 233 | (32) | n.a. |
| NTS | 213 | 84 | 153,0% | 302 | 213 | 41,6% |
| Variação do valor justo | 45 | (109) | n.a. | 21 | (119) | n.a. |
| Dividendos e/ou JCP | 168 | 193 | -13,1% | 280 | 332 | -15,5% |
| Outras empresas4 | 3 | 1 | 108,6% | (4) | 4 | n.a. |
| Resultado Próprio | (121) | (177) | 31,5% | (545) | (602) | -9,5% |
| Despesas Administrativas | (47) | (44) | 7,9% | (136) | (125) | 8,6% |
| Lucro Líquido Recorrente | 5.062 | 4.057 | 24,8% | 13.859 | 11.918 | 16,3% |"""

# BB Seguridade: subgrupos ("Negócios de ...") entre as empresas, sem sufixo de nota.
BBSE = """| R$ mil | 3T25 | 2T26 | 3T26 | s/3T25 | s/2T26 |
| --- | --- | --- | --- | --- | --- |
| Resultado das participações | 1.500.000 | 1.400.000 | 1.450.000 | (3,0) | 2,3 |
| Negócios de risco e acumulação | 1.100.000 | 1.000.000 | 1.050.000 | (4,5) | 5,0 |
| Brasilseg | 1.014.005 | 968.931 | 922.909 | (9,0) | (4,7) |
| Brasilprev | 476.531 | 460.747 | 524.018 | 10,0 | 13,7 |
| Brasilcap | (12.707) | (4.035) | (2.249) | (82,3) | (44,3) |
| Negócios de distribuição | 400.000 | 400.000 | 400.000 | 0,0 | 0,0 |
| Lucro líquido | 1.272.236 | 1.231.857 | 1.137.555 | (10,6) | (7,7) |"""

# DRE de empresa comum: a linha de equivalência existe, a holding não.
DRE = """| R$ milhões | 3T26 | 3T25 | Δ a/a |
| --- | --- | --- | --- |
| Resultado de equivalência patrimonial | 100 | 90 | 11% |
| Coligada A | 60 | 50 | 20% |
| Coligada B | 40 | 40 | 0% |
| Lucro Líquido | 2.000 | 1.800 | 11% |"""

# Empresa comum: linhas de custo e receita, nenhuma investida.
COMUM = """| R$ milhões | 3T26 | 3T25 | Δ a/a |
| --- | --- | --- | --- |
| Receita líquida | 10.599 | 10.420 | 2% |
| Custos | (6.000) | (5.900) | 2% |
| Despesas Comerciais | (1.000) | (900) | 11% |
| Lucro Líquido | 2.000 | 1.800 | 11% |"""


def _sections(*tables, title="Resultados", texts=()):
    items = tuple(ContentItem(ContentType.TABLE, Confidence.HIGH, markdown=md, page=2,
                              unit="R$ milhões") for md in tables)
    items += tuple(ContentItem(ContentType.TEXT, Confidence.HIGH, text=t) for t in texts)
    return (Section(title, 1, Confidence.HIGH, items),)


def _payload(*tables, title="Resultados", texts=(), period=None):
    content = [{"type": "table", "markdown": md, "confidence": "high", "page": 1,
                "unit": "R$ milhões"} for md in tables]
    content += [{"type": "text", "text": t, "confidence": "high"} for t in texts]
    return {"sections": [{"title": title, "page": 1, "confidence": "high", "content": content}],
            "metadata": {"period": period}}


# --- leitura de número ---------------------------------------------------------------------

@pytest.mark.parametrize("cell,expected", [
    ("5.241", 5241.0), ("(10)", -10.0), ("1.234,5", 1234.5), ("-3", -3.0), ("n.a.", None),
    ("-", None), ("21,7%", None),
])
def test_parse_br(cell, expected):
    assert parse_br(cell) == expected


# --- roster --------------------------------------------------------------------------------

def test_ancora_nomeada_acha_investidas_e_ignora_contas_e_grupos():
    r = find_investees(_sections(ITAUSA), None)
    assert [i.nome for i in r.investees] == [
        "Itaú Unibanco", "Dexco", "Alpargatas", "Aegea Saneamento", "NTS"]
    # nem "Setor ...", nem valor justo/dividendos, nem "Outras empresas", nem a parte própria
    assert {i.origem for i in r.investees} == {"Resultado Recorrente das empresas investidas"}


def test_contribuicao_vem_da_coluna_do_periodo_com_variacao():
    r = find_investees(_sections(ITAUSA), None)
    por_nome = {i.nome: i.indicadores[0] for i in r.investees}
    itau = por_nome["Itaú Unibanco"]
    assert (itau.nome, itau.valor, itau.variacao, itau.periodo) == (
        CONTRIBUTION, "4.693", "14,9%", "3T26")
    assert por_nome["Dexco"].valor == "(10)"
    assert itau.page == 2 and itau.unit == "R$ milhões"


def test_participacao_e_a_fatia_de_cada_investida_no_total_listado():
    r = find_investees(_sections(ITAUSA), None)
    fatias = {i.nome: i.participacao for i in r.investees}
    assert fatias["Itaú Unibanco"] is not None and fatias["Itaú Unibanco"] > 50
    assert fatias["Dexco"] < 0                      # contribuição negativa: fatia negativa
    assert abs(sum(f for f in fatias.values() if f is not None) - 100) < 0.6
    assert any("participação sobre o total" in m for m in r.reasons)


def test_participacao_nao_existe_sem_total_positivo():
    from resumo.summarizer.investees import RosterResult, _fill_shares
    from resumo.summarizer.models import Indicator, Investee
    ind = lambda v: [Indicator(nome=CONTRIBUTION, valor=v, variacao=None, periodo=None,
                               source_section=0, page=1, unit=None)]
    r = RosterResult(investees=[Investee("A", "x", ind("(5)")), Investee("B", "x", ind("5"))])
    _fill_shares(r)
    assert [i.participacao for i in r.investees] == [None, None]


def test_periodo_acumulado_le_o_trimestre_como_o_extrator():
    r = find_investees(_sections(ITAUSA), parse_period("9M26"))
    assert {i.nome: i.indicadores[0].valor for i in r.investees}["Alpargatas"] == "55"


def test_formato_da_bb_seguridade_ignora_subgrupos_e_acha_as_empresas():
    r = find_investees(_sections(BBSE), parse_period("3T26"))
    assert [i.nome for i in r.investees] == ["Brasilseg", "Brasilprev", "Brasilcap"]
    assert r.investees[0].indicadores[0].valor == "922.909"


def test_linhas_de_resultado_nao_viram_investidas():
    assert find_investees(_sections(COMUM), None).investees == []


def test_tabela_sem_periodos_no_cabecalho_nao_quebra():
    sem_periodo = ITAUSA.replace("| R$ milhões | 3T26 | 3T25 | ∆% | 9M26 | 9M25 | ∆% |",
                                 "| R$ milhões | Atual | Anterior | ∆% | Acum. | Acum. ant. | ∆% |")
    r = find_investees(_sections(sem_periodo), None)
    assert r.investees[0].nome == "Itaú Unibanco"
    assert r.investees[0].indicadores[0].valor == "4.693"


def test_empresa_comum_nao_tem_investidas():
    r = find_investees(_sections(COMUM), None)
    assert r.investees == [] and not r.anchored


# --- marcador ------------------------------------------------------------------------------

def test_busca_marca_holding_com_estrutura_mais_texto():
    textos = ("Como holding de participações, nossas empresas investidas crescem. " * 12,)
    info = HoldingDetector.detect(
        *_detect_args(_sections(ITAUSA, texts=textos)))
    assert info.marcada and info.origem == "busca" and info.pontos >= 5
    assert any("estrutura" in m for m in info.motivos)


def test_busca_nao_marca_so_com_a_palavra_holding():
    textos = ("Itaú Unibanco Holding S.A. holding holding holding holding. " * 5,)
    info = HoldingDetector.detect(*_detect_args(_sections(COMUM, texts=textos)))
    assert not info.marcada
    assert any("sem tabela de investidas" in m for m in info.motivos)


def test_busca_nao_marca_empresa_comum():
    assert not HoldingDetector.detect(*_detect_args(_sections(COMUM))).marcada


def test_linha_de_equivalencia_do_dre_nao_marca_holding():
    info = HoldingDetector.detect(*_detect_args(_sections(DRE)))
    assert not info.marcada and info.pontos == 3


def test_titulo_sobre_equivalencia_sem_tabela_de_investidas_nao_marca():
    textos = ("holding " * 12 + "equivalência patrimonial " * 4,)
    info = HoldingDetector.detect(*_detect_args(
        _sections(COMUM, title="Equivalência Patrimonial", texts=textos)))
    assert not info.marcada
    assert any("sem tabela de investidas" in m for m in info.motivos)


def _detect_args(sections):
    return sections, find_investees(sections, None)


def test_manual_vence_a_busca_nos_dois_sentidos():
    comum = _detect_args(_sections(COMUM))
    assert HoldingDetector.detect(*comum, manual=True).marcada
    itausa = _detect_args(_sections(ITAUSA, texts=("holding " * 12,)))
    veto = HoldingDetector.detect(*itausa, manual=False)
    assert not veto.marcada and veto.origem == "manual"


def test_arquivo_curado_marca_pelo_prefixo_do_ticker(tmp_path, monkeypatch):
    f = tmp_path / "holdings.json"
    f.write_text('{"_comentario": "x", "ITSA": "Itaúsa"}', encoding="utf-8")
    monkeypatch.setenv("HOLDINGS_PATH", str(f))
    holding_mod.reload_manual()
    try:
        assert manual_mark("ITSA4") is True and manual_mark("itsa3") is True
        assert manual_mark("PETR4") is None and manual_mark(None) is None
        assert manual_mark("ITSA4", flag=False) is False       # flag explícita vence o arquivo
    finally:
        monkeypatch.delenv("HOLDINGS_PATH")
        holding_mod.reload_manual()


# --- integração no assembler ---------------------------------------------------------------

def test_regras_de_investidas_so_valem_para_holding():
    comum = SummaryAssembler.assemble(_payload(ITAUSA), holding=False)
    assert comum.investidas == [] and not comum.holding.marcada

    marcada = SummaryAssembler.assemble(_payload(ITAUSA), holding=True)
    assert marcada.holding.origem == "manual"
    assert [i.nome for i in marcada.investidas][:2] == ["Itaú Unibanco", "Dexco"]


def test_marcada_sem_tabela_de_investidas_registra_o_motivo():
    s = SummaryAssembler.assemble(_payload(COMUM), holding=True)
    assert s.investidas == []
    assert "marcada, mas nenhuma investida achada nas tabelas" in s.holding.motivos


def test_to_dict_serializa_holding_e_investidas():
    d = SummaryAssembler.assemble(_payload(BBSE, period="3T26"), holding=True).to_dict()
    assert d["holding"]["marcada"] is True
    assert d["investidas"][0] == {
        "nome": "Brasilseg", "origem": "Resultado das participações",
        "indicadores": [{"nome": CONTRIBUTION, "valor": "922.909", "variacao": "-9,0",
                         "periodo": "3T26"}], "participacao": 63.9}


def test_contrato_da_api_aceita_o_novo_formato():
    from site_backend.schemas import HeuristicSummary
    d = SummaryAssembler.assemble(_payload(BBSE), holding=True).to_dict()
    assert HeuristicSummary.model_validate(d).model_dump() == d
    InputValidator.validate(_payload(BBSE))     # payload do teste é válido


# Nota de fluxo de caixa sob a linha de equivalência (Petrobras): não são empresas.
FLUXO = """| R$ milhões | 3T26 | 3T25 | Δ a/a |
| --- | --- | --- | --- |
| Resultado de participações em investidas por equivalência patrimonial | 100 | 90 | 11% |
| Depreciação, depleção e amortização | 500 | 480 | 4% |
| Perdas, líquidas, de crédito esperadas | 20 | 10 | 100% |
| Baixa de poços | 30 | 20 | 50% |"""


def test_contas_contabeis_nao_viram_investidas():
    assert find_investees(_sections(FLUXO), None).investees == []
