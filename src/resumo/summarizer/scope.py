"""Escopo de uma seção: o dado é da empresa (consolidado) ou de um segmento/investida?

O extrator só deve ler métrica consolidada. "Lucro operacional" numa seção de segmento ou
a "Receita" da tabela de uma investida não são os da empresa. Cada sinal de escopo mora
aqui, um por regra, com o motivo registrado; formato novo de documento = sinal novo, sem
mexer no extrator.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from .models import Section


class Scope(str, Enum):
    CONSOLIDATED = "consolidado"
    SEGMENT = "segmento"


@dataclass(frozen=True)
class ScopeVerdict:
    scope: Scope
    reason: str | None = None       # por que não é o consolidado (vazio quando é)

    @property
    def consolidated(self) -> bool:
        return self.scope is Scope.CONSOLIDATED


_CONSOLIDATED = ScopeVerdict(Scope.CONSOLIDATED)

# Seção de resultado POR segmento: "Lucro operacional" ali é o do segmento, não o consolidado.
_SEGMENT_TITLE = re.compile(r"\bsegmentos?\b|por neg[óo]cios?\b|por [áa]rea", re.IGNORECASE)


def classify(section: Section) -> ScopeVerdict:
    """Escopo da seção, pelo primeiro sinal que a recusa."""
    if _SEGMENT_TITLE.search(section.title):
        return ScopeVerdict(Scope.SEGMENT, f"título de segmento: {section.title!r}")
    return _CONSOLIDATED
