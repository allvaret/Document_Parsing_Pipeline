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


def test_reprova_secao_faltando():
    achados = verify_summary("## Resultado do período\nok", KEYPOINTS, DOCUMENTO)
    assert len(achados) == 3


@pytest.mark.parametrize("vazamento", ["Passo 2", "Documento:", "INDICADORES EXTRAÍDOS"])
def test_reprova_prompt_vazado(vazamento):
    assert any("prompt" in p for p in problemas(vazamento))
