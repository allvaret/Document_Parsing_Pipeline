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

from .models import ContentType, Section


class Scope(str, Enum):
    CONSOLIDATED = "consolidado"
    SEGMENT = "segmento"
    INVESTEE = "investida"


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


# Cabeçalho de anexo/capítulo sobre as investidas ("6.1. Desempenho financeiro das investidas").
# Ancorado no começo do texto: a frase solta no meio de um parágrafo não vale.
_INVESTEES_HEADING = re.compile(
    r"^[\d.\s]*(?:desempenho|resultados?|demonstra[çc][õo]es)(?: financeir[oa]s?)? "
    r"(?:das|de) (?:empresas )?(?:investidas|controladas e coligadas)\b", re.IGNORECASE)


def _title_verdict(section: Section) -> ScopeVerdict | None:
    if _SEGMENT_TITLE.search(section.title):
        return ScopeVerdict(Scope.SEGMENT, f"título de segmento: {section.title!r}")
    if _INVESTEES_HEADING.search(section.title):
        return ScopeVerdict(Scope.INVESTEE, f"título de investidas: {section.title!r}")
    return None


def classify(section: Section) -> ScopeVerdict:
    """Escopo da seção inteira, pelo título (o sinal que vale para tudo nela)."""
    return _title_verdict(section) or _CONSOLIDATED


def classify_content(section: Section) -> list[ScopeVerdict]:
    """Escopo de cada item de `section.content`, na mesma ordem.

    Percorre o conteúdo em ordem: um cabeçalho de investidas no texto passa a valer para o
    que vem depois dele na mesma seção (o parser nem sempre abre seção nova para o anexo: a
    Itaúsa traz as investidas dentro de "Anexos").
    """
    base = _title_verdict(section)
    running: ScopeVerdict | None = None
    verdicts: list[ScopeVerdict] = []
    for item in section.content:
        if item.type == ContentType.TEXT and item.text:
            match = _INVESTEES_HEADING.search(item.text.lstrip())
            if match:
                running = ScopeVerdict(
                    Scope.INVESTEE, f"cabeçalho de investidas: {match.group(0).strip()!r}")
        verdicts.append(base or running or _CONSOLIDATED)
    return verdicts


def classify_tables(section: Section) -> list[ScopeVerdict]:
    """Escopo de cada tabela, na ordem de `section.table_items`."""
    return [v for item, v in zip(section.content, classify_content(section))
            if item.type == ContentType.TABLE and item.markdown]


def consolidated_texts(section: Section) -> list[str]:
    """Os textos da seção que valem para a empresa (mesma ordem de `section.texts`)."""
    return [item.text for item, v in zip(section.content, classify_content(section))
            if item.type == ContentType.TEXT and item.text and v.consolidated]
