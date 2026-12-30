import pytest

from resumo.summarizer.text_metrics import find_in_text


def _get(text, name):
    return {n: (v, var) for n, v, var in find_in_text(text, set())}.get(name)


def test_valor_com_moeda_e_unidade_variacao_com_sinal_pela_palavra():
    got = _get("O lucro líquido totalizou US$ 1,3 bilhão no 3T26, 54% menor a/a.", "Lucro Líquido")
    assert got == ("US$ 1,3 bilhão", "-54%")


def test_milhoes_nao_vira_mil():
    assert _get("A receita líquida somou R$ 400,1 milhões no trimestre.", "Receita Total")[0] == "R$ 400,1 milhões"


def test_porcentagem_depois_do_valor_e_variacao_nunca_valor():
    # sem moeda não há valor monetário: o 54% não pode virar "lucro"
    assert _get("O lucro líquido caiu 54% no período.", "Lucro Líquido") is None


def test_variacao_sem_palavra_de_direcao_fica_vazia():
    assert _get("O EBITDA ajustado foi de R$ 1,8 bilhão, 12% frente ao 2T26.", "EBITDA") == ("R$ 1,8 bilhão", None)


def test_metrica_percentual_usa_o_primeiro_percentual():
    assert _get("O ROE foi de 20,7% no trimestre, alta de 2,4 p.p. na comparação anual.", "ROE") == ("20,7%", "2,4 p.p.")


def test_nao_cruza_frases():
    assert _get("O lucro líquido cresceu. A empresa pagou R$ 2 bilhões em dividendos.", "Lucro Líquido") is None


@pytest.mark.parametrize("text", [
    "A dívida líquida/EBITDA ficou em R$ 2 bilhões",
    "O lucro líquido recorrente foi de R$ 5 bilhões",
])
def test_nao_confunde_metricas_parecidas(text):
    assert find_in_text(text, set()) == []


def test_ignora_o_que_ja_veio_de_tabela():
    assert find_in_text("O lucro líquido foi de R$ 5 bilhões.", {"Lucro Líquido"}) == []


def test_rotulo_de_grafico_nao_vira_valor():
    # BR Partners 3T26, p13: "21,6%" é rótulo de barra do 9M25; o valor está na frase
    texto = ("Margem Líquida Lucro Líquido ROE  (%) 21,6% O ROE ficou em um patamar de 15,9% "
             "no ano, ainda atribuindo um valor adicionado ( alpha) de 1,1 p.p. em relação a "
             "Selic média do período.")
    assert _get(texto, "ROE") == ("15,9%", None)


@pytest.mark.parametrize("texto", [
    # BR Partners 2T26, p13: o p.p. é o alpha sobre a Selic, não variação do ROE
    "O ROE continuou num patamar elevado de 18,2%, 21,7% atribuindo um valor adicionado "
    "( alpha) de 3,4 p.p. em relação a Selic média do período.",
    "O ROE foi de 18,2%, 3,4 p.p. acima do CDI.",
])
def test_pp_contra_taxa_de_referencia_nao_e_variacao(texto):
    assert _get(texto, "ROE") == ("18,2%", None)
