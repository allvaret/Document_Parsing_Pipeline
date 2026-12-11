import pytest

from resumo.summarizer.metric_labels import match_metric


@pytest.mark.parametrize("label,metric", [
    ("EBITDA ajustado", "EBITDA"),
    ("EBITDA Ajustado total", "EBITDA"),
    ("EBITDA (1)", "EBITDA"),
    ("Receita líquida de vendas", "Receita Total"),
    ("Receita de vendas", "Receita Total"),
    ("RECEITA LÍQUIDA", "Receita Total"),
    ("Lucro líquido (Prejuízo) - Acionistas Petrobras", "Lucro Líquido"),
    ("Lucro líquido atribuível", "Lucro Líquido"),
    ("LUCRO LÍQUIDO DO PERÍODO", "Lucro Líquido"),
    ("Lucro Líquido1", "Lucro Líquido"),
    ("Retorno s/ o Patrimônio Líquido (ROE) (3)", "ROE"),
    ("ROE sobre PL médio (%)1,2", "ROE"),
    ("Patrimônio líquido total", "Patrimônio Líquido"),
    ("Lucro operacional", "Resultado Operacional"),
])
def test_reconhece(label, metric):
    assert match_metric(label)[0].name == metric


@pytest.mark.parametrize("label", [
    "Dívida bruta e arrendamentos / UDM EBITDA ajustado (x)",     # índice, não EBITDA
    "Dívida líquida/EBITDA ajustado³",
    "Margem EBITDA ajustada",
    "EBITDA proforma¹",
    "EBITDA Coligadas e JV's",
    "Lucro Líquido Recorrente1",
    "Lucro Líquido Ajustado",
    "Lucro líquido por ação",
    "ROE Recorrente sobre PL médio (%)1,2",
    "Receita com Clientes",
    "Patrimônio Líquido médio",
])
def test_rejeita(label):
    assert match_metric(label) is None


def test_tier_prefere_acionista_e_ajustado():
    assert match_metric("EBITDA ajustado")[1] < match_metric("EBITDA")[1]
    assert match_metric("Lucro líquido atribuível")[1] < match_metric("Lucro líquido")[1]
