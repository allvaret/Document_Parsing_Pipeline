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

from .models import ContentItem, ContentType, Section
from .own_names import is_own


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


# Legenda "Tabela 47 – Brasildental | Demonstração do resultado": o sujeito é de quem é a tabela.
# Só vale com uma palavra de demonstração depois da barra, para "Tabela 5 – Balanço | R$ mil"
# não virar "sujeito = Balanço".
_CAPTION = re.compile(
    r"(?:tabela|quadro)\s+\d+\s*[–—-]\s*(?P<subject>[^|\n]{2,60}?)\s*\|\s*"
    r"(?:demonstra|balan[çc]o|[íi]ndices?|resultado|composi[çc]|abertura|ativos|passivos|"
    r"despesas|receitas|detalhamento|lucro|fluxo|indicadores)", re.IGNORECASE)
_ANY_CAPTION = re.compile(r"(?:tabela|quadro)\s+\d+\s*[–—-]", re.IGNORECASE)

# Legenda "TABELA 8 – RESULTADOS DO RTC": resultado DE alguém. Só conta depois de o documento ter
# aberto uma seção de segmento ("Resultados por segmento de negócio"), e não para o resultado do
# período, do exercício ou o consolidado.
_RESULT_OF = re.compile(
    r"(?:tabela|quadro)\s+\d+\s*[–—-]\s*resultados?\s+d[aeo]s?\s+(?P<of>[^|\n]{2,80})",
    re.IGNORECASE)
_NOT_AN_ENTITY = re.compile(r"consolidad|per[íi]odo|exerc[íi]cio|trimestre|semestre|ano\b",
                            re.IGNORECASE)


@dataclass(frozen=True)
class _State:
    """O que vale ao entrar numa seção: a última legenda e se já houve seção de segmento."""
    captioned: ScopeVerdict | None = None
    segmented: bool = False


def _title_verdict(section: Section) -> ScopeVerdict | None:
    if _SEGMENT_TITLE.search(section.title):
        return ScopeVerdict(Scope.SEGMENT, f"título de segmento: {section.title!r}")
    if _INVESTEES_HEADING.search(section.title):
        return ScopeVerdict(Scope.INVESTEE, f"título de investidas: {section.title!r}")
    return None


def classify(section: Section) -> ScopeVerdict:
    """Escopo da seção inteira, pelo título (o sinal que vale para tudo nela)."""
    return _title_verdict(section) or _CONSOLIDATED


def _caption_verdict(text: str, own: frozenset[str], segmented: bool) -> ScopeVerdict | None:
    """Veredito da ÚLTIMA legenda do texto (é a da tabela que vem a seguir). None = o texto
    não tem legenda; consolidado = tem legenda, e ela não nomeia outra entidade."""
    last = None
    for match in _ANY_CAPTION.finditer(text):
        last = match.start()
    if last is None:
        return None
    named = _CAPTION.match(text, last)
    if own and named and not is_own(named.group("subject"), own):
        return ScopeVerdict(
            Scope.INVESTEE, f"legenda de outra entidade: {named.group('subject').strip()!r}")
    result_of = _RESULT_OF.match(text, last)
    if segmented and result_of and not _NOT_AN_ENTITY.search(result_of.group("of")):
        return ScopeVerdict(
            Scope.SEGMENT, f"legenda de resultado de segmento: {result_of.group('of').strip()!r}")
    return _CONSOLIDATED


def _walk(
    section: Section, own: frozenset[str], state: _State
) -> tuple[list[ScopeVerdict], _State]:
    base = _title_verdict(section)
    in_segment = base is not None and base.scope is Scope.SEGMENT
    running: ScopeVerdict | None = None     # cabeçalho de investidas: vale até o fim da seção
    captioned = state.captioned             # última legenda: vale até a próxima
    verdicts: list[ScopeVerdict] = []
    for item in section.content:
        if item.type == ContentType.TEXT and item.text:
            match = _INVESTEES_HEADING.search(item.text.lstrip())
            if match:
                running = ScopeVerdict(
                    Scope.INVESTEE, f"cabeçalho de investidas: {match.group(0).strip()!r}")
            captioned = _caption_verdict(
                item.text, own, state.segmented or in_segment) or captioned
        verdicts.append(base or running or captioned or _CONSOLIDATED)
    # Só a legenda de investida atravessa a seção (o texto sobre a tabela vem depois dela);
    # a de segmento vale na seção em que apareceu: a seguinte pode voltar ao consolidado.
    carried = captioned if captioned is not None and captioned.scope is Scope.INVESTEE else None
    return verdicts, _State(carried, state.segmented or in_segment)


def classify_content(section: Section, own: frozenset[str] = frozenset()) -> list[ScopeVerdict]:
    """Escopo de cada item de `section.content` (mesma ordem), para uma seção isolada.

    `own`: nomes da própria empresa (`own_names`). Vazio desliga o sinal de legenda de
    entidade, porque sem saber quem é a empresa não dá para dizer que o sujeito é outra.
    Um cabeçalho de investidas no texto vale para o que vem depois dele na mesma seção (o
    parser nem sempre abre seção nova para o anexo: a Itaúsa traz as investidas em "Anexos").
    """
    return _walk(section, own, _State())[0]


def classify_sections(
    sections: tuple[Section, ...], own: frozenset[str] = frozenset(),
) -> list[list[ScopeVerdict]]:
    """Escopo de cada item de cada seção. Uma legenda vale até a próxima, e a seguinte pode
    estar em outra seção (o texto da BB Corretora vem depois da sua tabela); e só depois de uma
    seção de segmento as legendas "Resultados do X" passam a ser de segmento."""
    state = _State()
    out: list[list[ScopeVerdict]] = []
    for section in sections:
        verdicts, state = _walk(section, own, state)
        out.append(verdicts)
    return out


def table_verdicts(section: Section, verdicts: list[ScopeVerdict]) -> list[ScopeVerdict]:
    """Os vereditos das tabelas da seção, na ordem de `section.table_items`."""
    return [v for item, v in zip(section.content, verdicts)
            if item.type == ContentType.TABLE and item.markdown]


def consolidated_texts(section: Section, verdicts: list[ScopeVerdict]) -> list[ContentItem]:
    """Os itens de texto da seção que valem para a empresa (com a página, quando o parser deu)."""
    return [item for item, v in zip(section.content, verdicts)
            if item.type == ContentType.TEXT and item.text and v.consolidated]


def classify_tables(section: Section, own: frozenset[str] = frozenset()) -> list[ScopeVerdict]:
    """Atalho para uma seção isolada: o escopo de cada tabela."""
    return table_verdicts(section, classify_content(section, own))
