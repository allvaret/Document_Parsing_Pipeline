"""
Contrato dos provedores de LLM.

O pipeline conhece apenas esta interface; qual modelo ou serviço está
por trás (Ollama local, Gemini, um fake nos testes) é detalhe de quem
constrói o provedor (ver `resumo.LLM.factory`). Trocar de provedor não
exige mexer em `pipeline.py` nem no batch.

Regras:
- Falha vira exceção tipada (`resumo.LLM.errors`). Nunca devolver texto de
  erro como se fosse resposta.
- Telemetria é opcional: um provedor pode expor `last_stats: dict`, reescrito a
  cada `generate` (também quando falha). Chaves comuns, que o batch lê sem saber
  o provedor: `prompt_chars`, `attempts`, `retry_errors` (erro de cada tentativa
  repetida), `ctx_usage` (fração da janela usada pelo prompt) e `total_s`.
  Contagens de tokens têm o nome de cada API (ex.: `prompt_eval_count` no
  Ollama, `prompt_tokens` no Gemini).
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class LLMProvider(Protocol):
    """Qualquer objeto com `name`, `generate` e `is_available` é um provedor
    (tipagem estrutural).

    `name` identifica provedor e modelo no formato `"<provedor>:<modelo>"`
    (ex.: `"ollama:qwen2.5:3b"`, `"gemini:<modelo>"`). É o valor gravado em
    `SummaryRecord.model` e entra na chave de unicidade do summary, então deve
    ser estável.
    """

    @property
    def name(self) -> str: ...

    def generate(self, prompt: str) -> str:
        """Gera o texto a partir do prompt. Lança `LLMError` em qualquer falha."""
        ...

    def is_available(self) -> bool:
        """Checagem leve (sem gerar texto) para o batch falhar cedo, antes de
        parsear PDFs. Não lança: devolve False."""
        ...
