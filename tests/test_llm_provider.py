"""Contrato do LLMProvider: qualquer objeto com `name`, `generate` e `is_available` serve.
Os provedores reais entram parametrizados: o mesmo teste vale para qualquer origem."""

import pytest

from resumo.LLM.factory import PROVIDERS, make_provider
from resumo.LLM.provider import LLMProvider


class _Conforme:
    name = "teste:modelo"

    def generate(self, prompt: str) -> str:
        return "ok"

    def is_available(self) -> bool:
        return True


class _SemGenerate:
    name = "teste:modelo"


class _SemName:
    def generate(self, prompt: str) -> str:
        return "ok"


def test_objeto_com_name_e_generate_e_provedor():
    assert isinstance(_Conforme(), LLMProvider)


def test_sem_generate_nao_e_provedor():
    assert not isinstance(_SemGenerate(), LLMProvider)


def test_sem_name_nao_e_provedor():
    assert not isinstance(_SemName(), LLMProvider)


@pytest.mark.parametrize("nome", PROVIDERS)
def test_provedores_reais_cumprem_o_contrato_e_tem_prefixo(nome, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "chave-de-teste")
    provider = make_provider(nome, "m")
    assert isinstance(provider, LLMProvider)
    assert provider.name == f"{nome}:m"


def test_provedor_desconhecido_falha():
    with pytest.raises(ValueError):
        make_provider("openai")
