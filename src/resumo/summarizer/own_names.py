"""Nomes da própria empresa do relatório, a partir do registro de tickers.

Serve ao `scope`: numa legenda "Tabela 47 – Brasildental | Demonstração do resultado" o sujeito
só é uma investida se NÃO for a empresa do relatório ("Tabela 61 – BB Seguridade | Balanço
patrimonial" é a própria holding). O nome extraído da capa do PDF errou nos PDFs reais, então
a identidade vem do registro (nome comum, razão social e aliases), pelo ticker já identificado.

Sem ticker, sem registro ou ticker desconhecido devolve vazio, e o sinal de legenda fica
desligado (as demais regras de escopo continuam valendo).
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

_DEFAULT = Path(__file__).resolve().parents[1] / "data" / "ticker_registry.json"
_SUFFIX = re.compile(r"\b(?:s\.?\s?a\.?|ltda\.?|cia\.?|companhia)\b")


def normalize(text: str) -> str:
    """Sem acento, caixa baixa, sem pontuação nem S.A./Cia: base da comparação de nomes."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    text = _SUFFIX.sub(" ", text)
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


@lru_cache(maxsize=1)
def _registry() -> tuple[dict, ...]:
    path = Path(os.getenv("TICKER_REGISTRY_PATH", _DEFAULT))
    if not path.is_file():
        return ()
    return tuple(json.loads(path.read_text(encoding="utf-8")))


def own_names(ticker: str | None) -> frozenset[str]:
    """Nomes normalizados da empresa (todos os tickers da mesma raiz de 4 letras)."""
    if not ticker or len(ticker.strip()) < 4:
        return frozenset()
    root = ticker.strip()[:4].upper()
    names: set[str] = set()
    for entry in _registry():
        if entry.get("ticker", "")[:4].upper() == root:
            for raw in (entry.get("name"), entry.get("razao_social"), *entry.get("aliases", [])):
                if raw and normalize(raw):
                    names.add(normalize(raw))
    return frozenset(names)


def is_own(subject: str, own: frozenset[str]) -> bool:
    """O sujeito é a própria empresa? Igual a um nome, ou forma abreviada dele ("bb seguridade"
    de "bb seguridade participacoes"). O nome mais um sufixo NÃO é: "Cemig D" e "Cemig GT"
    são subsidiárias."""
    subject = normalize(subject)
    return bool(subject) and any(
        subject == name or name.startswith(subject + " ") for name in own)
