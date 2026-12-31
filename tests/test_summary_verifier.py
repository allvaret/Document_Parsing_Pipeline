import pytest

from resumo.LLM.verifier import verify_summary
from resumo.result import KeypointRecord

KEYPOINTS = (
    KeypointRecord("Lucro Líquido", "2.432.098", "-5,1"),
    KeypointRecord("ROE", "15,9%"),
)
DOCUMENTO = "| Lucro | 2.432.098 | 5,1 p.p. | 2.562.800 | (5,1) | margem 32.6% | receita de R$ 10,0 bilhões |"


def resumo(corpo: str) -> str:
    return (f"## Resultado do período\n{corpo}\n## Pontos de atenção\nNão mencionado\n"
            "## Destaques positivos\nNão mencionado\n## Contexto de mercado\nNão mencionado")


def problemas(corpo: str) -> list[str]:
    return verify_summary(resumo(corpo), KEYPOINTS, DOCUMENTO)


def problemas_do_texto(texto: str) -> list[str]:
    return verify_summary(texto, KEYPOINTS, DOCUMENTO)


@pytest.mark.parametrize("corpo", [
    "No 3T26 o lucro líquido foi de 2.432.098, queda de 5,1% frente a 2.562.800 no 3T25.",
    "A margem chegou a 32,6% e a receita a R$ 10 bilhões em 2026.",
    "O ROE subiu 5,1 p.p. e chegou a 15,9%.",
    "O lucro líquido caiu 5,1%, para 2.432.098.",
])
def test_aceita_numeros_do_documento_e_dos_keypoints(corpo):
    assert problemas(corpo) == []


@pytest.mark.parametrize("corpo, numero", [
    ("A receita cresceu 12,3%.", "12,3"),
    ("O resultado somou R$ 2,4 bilhões.", "2,4"),      # arredondamento: estrito de propósito
    ("Foram R$ 7 milhões em despesas.", "7"),
])
def test_reprova_numero_que_nao_existe(corpo, numero):
    [achado] = problemas(corpo)
    assert numero in achado


@pytest.mark.parametrize("corpo, metrica", [
    ("O lucro líquido foi de 2.562.800 no trimestre.", "Lucro Líquido"),   # é o do 3T25
    ("O ROE atingiu 32,6%.", "ROE"),                                       # é a margem
])
def test_reprova_numero_real_atribuido_a_metrica_errada(corpo, metrica):
    assert any(metrica in p for p in problemas(corpo))


# Casos do piloto com o Gemini (31/12/2026): o rótulo era de segmento ou de outra linha.
@pytest.mark.parametrize("frase", [
    "Na Gasmig, o EBITDA recuou 3,6% e a receita bruta foi de R$ 579,3 milhões.",
    "O EBITDA ajustado da Cemig D atingiu R$ 1.167,3 milhões.",
    "O OPEX e o EBITDA realizados superaram o regulatório em R$ 622 milhões.",
    "O EBITDA ajustado da comercialização cresceu R$ 55,8 milhões.",
    "O lucro líquido caiu 81% e o custo caixa foi de R$ 3.345/t.",
])
def test_atribuicao_nao_e_conferida_fora_do_resultado(frase):
    keypoints = (KeypointRecord("EBITDA", "1.992,8"), KeypointRecord("Lucro Líquido", "393"))
    texto = (f"## Resultado do período\nok\n## Pontos de atenção\n{frase}\n"
             f"## Destaques positivos\n{frase}\n## Contexto de mercado\nok")
    assert verify_summary(texto, keypoints, frase) == []


def test_numero_inexistente_reprova_em_qualquer_secao():
    texto = resumo("ok").replace("Não mencionado", "Alta de 77,7%.", 1)
    assert any("77,7" in p for p in problemas_do_texto(texto))


@pytest.mark.parametrize("titulo", ["**Resultado do período**", "### Resultado do Período:"])
def test_atribuicao_acha_o_resultado_com_outros_formatos_de_titulo(titulo):
    texto = resumo("O ROE atingiu 32,6%.").replace("## Resultado do período", titulo)
    assert any("ROE" in p for p in problemas_do_texto(texto))


def test_reprova_secao_faltando():
    achados = verify_summary("## Resultado do período\nok", KEYPOINTS, DOCUMENTO)
    assert len(achados) == 3


@pytest.mark.parametrize("vazamento", ["Passo 2", "Documento:", "INDICADORES EXTRAÍDOS"])
def test_reprova_prompt_vazado(vazamento):
    assert any("prompt" in p for p in problemas(vazamento))
