"""Serialização das seções enviadas ao LLM (o texto do prompt, não a resposta)."""

import json

import pytest

from resumo.LLM.errors import SummaryRejectedError
from resumo.LLM.summarize_pipeline import summarize_llm
from resumo.LLM.summarizerLocal import summarizeLLM
from resumo.result import KeypointRecord

SECOES = [{"title": "DRE Gerencial", "page": 9, "confidence": "high",
           "content": {"text": "Receita líquida", "tables": [["3T25", "1.234,5"]]}}]


class Captura:
    name = "fake:captura"

    def __init__(self, texto="resumo"):
        self.prompt = None
        self.texto = texto

    def generate(self, prompt: str) -> str:
        self.prompt = prompt
        return self.texto


def test_secoes_vao_em_json_compacto_sem_perder_conteudo():
    provider = Captura()

    assert summarizeLLM({"sections": SECOES}, provider) == "resumo"

    compacto = json.dumps(SECOES, ensure_ascii=False, separators=(",", ":"))
    assert compacto in provider.prompt                       # mesmo conteúdo, sem espaço
    assert json.dumps(SECOES, ensure_ascii=False, indent=2) not in provider.prompt
    assert "1.234,5" in provider.prompt and "\\u" not in compacto   # acentos e números intactos


def test_keypoints_e_periodo_vao_no_prompt():
    provider = Captura()

    summarizeLLM({"sections": SECOES}, provider,
                 [KeypointRecord("Lucro Líquido", "2.432.098", "-5,1", "9M26")], "3T26")

    assert "- Lucro Líquido (9M26): 2.432.098 | variação -5,1" in provider.prompt
    assert "referente a 3T26" in provider.prompt


def test_resumo_reprovado_nao_vira_summary():
    with pytest.raises(SummaryRejectedError) as erro:
        summarize_llm({"sections": []}, Captura("Lucro de 123,4."))

    assert erro.value.text == "Lucro de 123,4."
    assert "número fora do documento: 123,4" in erro.value.problems
