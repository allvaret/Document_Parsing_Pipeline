"""GeminiProvider: só o que é específico dele (parse da resposta, 429, chave).
Contrato e nome estão em test_llm_provider.py, parametrizados por provedor."""

import pytest

from resumo.LLM import gemini_provider
from resumo.LLM.errors import LLMRateLimitError, LLMResponseError, LLMUnavailableError
from resumo.LLM.gemini_provider import GeminiProvider


class _Resp:
    def __init__(self, status, corpo):
        self.status_code, self._corpo, self.text = status, corpo, str(corpo)
        self.ok = status < 400

    def json(self):
        return self._corpo


def _ok(texto="## Resumo", motivo="STOP"):
    return _Resp(200, {
        "candidates": [{"finishReason": motivo,
                        "content": {"parts": [{"text": "pensando", "thought": True},
                                              {"text": texto}]}}],
        "usageMetadata": {"promptTokenCount": 500, "candidatesTokenCount": 40},
    })


def _cota(delay="1s"):
    return _Resp(429, {"error": {"message": "quota", "details": [{"retryDelay": delay}]}})


@pytest.fixture
def respostas(monkeypatch):
    """Fila de respostas do `requests.post`; registra as esperas do retry."""
    class Fila(list):
        esperas: list

    fila, esperas = Fila(), []
    monkeypatch.setattr(gemini_provider.requests, "post", lambda *a, **k: fila.pop(0))
    monkeypatch.setattr(gemini_provider.time, "sleep", esperas.append)
    fila.esperas = esperas
    return fila


def _provider(**kw):
    p = GeminiProvider(api_key="segredo", model="m", **kw)
    p._info["input_token_limit"] = 1000
    return p


def test_resposta_ignora_raciocinio_e_registra_telemetria(respostas):
    respostas.append(_ok())
    p = _provider()
    assert p.generate("oi") == "## Resumo"
    assert p.last_stats["prompt_tokens"] == 500 and p.last_stats["ctx_usage"] == 0.5


def test_429_espera_o_retry_delay_e_tenta_de_novo(respostas):
    respostas.extend([_cota("7s"), _ok()])
    p = _provider()
    assert p.generate("oi") == "## Resumo"
    assert respostas.esperas == [7.0] and p.last_stats["attempts"] == 2


def test_429_persistente_vira_rate_limit(respostas):
    respostas.extend([_cota(), _cota()])
    with pytest.raises(LLMRateLimitError):
        _provider(retries=1).generate("oi")


def test_resposta_truncada_e_falha(respostas):
    respostas.append(_ok(motivo="MAX_TOKENS"))
    with pytest.raises(LLMResponseError, match="truncada"):
        _provider().generate("oi")


def test_sem_chave_falha_sem_chamar_a_api_e_chave_nao_aparece_no_repr():
    with pytest.raises(LLMUnavailableError):
        GeminiProvider(api_key="").generate("oi")
    assert "segredo" not in repr(_provider())
