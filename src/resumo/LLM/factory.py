"""
Fábrica de provedores de LLM: o único lugar que sabe quais existem.

CLI (`batch.run`, `resumo.main`) chama `make_provider(nome, modelo)`; o resto do
código só conhece o contrato `LLMProvider`. Novo provedor = nova entrada aqui.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from resumo.LLM.provider import LLMProvider

PROVIDERS = ("ollama", "gemini")


def _env(nome: str, dotenv: Path = Path(".env")) -> Optional[str]:
    """Variável do ambiente; se ausente, lê só essa chave do `.env` da pasta atual.
    Não altera `os.environ` (nada vaza para outras partes do processo)."""
    valor = os.environ.get(nome)
    if valor or not dotenv.is_file():
        return valor
    for linha in dotenv.read_text(encoding="utf-8").splitlines():
        chave, sep, resto = linha.partition("=")
        if sep and chave.strip() == nome:
            return resto.strip().strip("'\"") or None
    return None


def make_provider(nome: str, model: Optional[str] = None) -> LLMProvider:
    """Constrói o provedor pelo nome. `model=None` usa o padrão do provedor."""
    if nome == "ollama":
        from resumo.LLM.client import DEFAULT_MODEL
        from resumo.LLM.ollama_provider import OllamaProvider
        return OllamaProvider(model or DEFAULT_MODEL)
    if nome == "gemini":
        from resumo.LLM.gemini_provider import DEFAULT_MODEL, GeminiProvider
        return GeminiProvider(api_key=_env("GEMINI_API_KEY") or "",
                              model=model or _env("GEMINI_MODEL") or DEFAULT_MODEL)
    raise ValueError(f"Provedor desconhecido: {nome!r}. Opções: {', '.join(PROVIDERS)}")
