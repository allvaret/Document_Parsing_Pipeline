"""Rótulos de linha que identificam cada métrica.

Os padrões são ANCORADOS: o rótulo inteiro tem de ser a métrica (com os qualificadores
permitidos). Antes bastava `re.search`, e "Dívida bruta / UDM EBITDA ajustado (x)" virava
EBITDA e "Lucro Líquido Recorrente" virava Lucro Líquido.

`tier` menor = rótulo preferido quando a mesma tabela ou relatório traz variantes
(lucro atribuído aos acionistas antes do consolidado; EBITDA ajustado antes do EBITDA).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from .table_view import clean_label


@dataclass(frozen=True)
class MetricSpec:
    name: str
    percent: bool                       # valor é um percentual (a variação é em p.p.)
    patterns: tuple[tuple[int, re.Pattern], ...]    # (tier, padrão sobre o rótulo normalizado)


def _spec(name: str, *patterns: tuple[int, str], percent: bool = False) -> MetricSpec:
    return MetricSpec(name, percent, tuple((t, re.compile(p)) for t, p in patterns))


_LUCRO = r"lucro (?:\(prejuizo\) )?liquido(?: \(prejuizo\))?"
_PERIODO = r"(?: do (?:periodo|exercicio|trimestre))?"

METRICS: tuple[MetricSpec, ...] = (
    _spec("Receita Total",
          (0, r"^receitas? (?:total|totais)(?: consolidad[ao])?$"),
          (0, r"^total de receitas?$"),
          (0, r"^receita (?:operacional )?liquida(?: de vendas)?(?: total| consolidada)?$"),
          (0, r"^receita de vendas(?: liquida)?$")),
    _spec("Lucro Líquido",
          (0, rf"^{_LUCRO}{_PERIODO} (?:atribuivel|atribuido)(?: aos? [\w ]+)?$"),
          (0, rf"^{_LUCRO}{_PERIODO} - acionistas[\w ]*$"),
          (1, rf"^{_LUCRO}{_PERIODO}(?: consolidado)?$"),
          # holding que reporta pelo resultado gerencial (BB Seguridade): é o lucro oficial dela
          (1, rf"^{_LUCRO} gerencial(?: recorrente)?$")),
    _spec("EBITDA",
          (0, r"^ebitda ajustad[oa](?: total| consolidado)?$"),
          (1, r"^ebitda(?: total| consolidado)?$")),
    _spec("Margem Líquida", (0, r"^margem liquida$"), (1, r"^margem liquida ajustada$"),
          percent=True),
    _spec("ROAE", (0, r"^roae(?: anualizado)?$"), percent=True),
    _spec("ROE",
          (0, r"^roe(?: sobre pl medio| anualizado| medio)?$"),
          (0, r"^retorno (?:sobre|s/) (?:o )?patrimonio liquido(?: medio)?(?: \(roe\))?$"),
          percent=True),
    _spec("Patrimônio Líquido", (0, r"^patrimonio liquido(?: total| consolidado)?$")),
    _spec("Índice de Basileia", (0, r"^indice de basileia(?: total| consolidado)?$"),
          percent=True),
    _spec("Índice de Eficiência", (0, r"^indice de eficiencia$"), percent=True),
    _spec("Índice de Remuneração", (0, r"^indice de remuneracao$"), percent=True),
    _spec("Resultado Operacional",
          (0, r"^(?:resultado|lucro) operacional$"),
          (0, r"^lucro \(prejuizo\) operacional$"),
          (0, r"^resultado oper\.? antes (?:das? )?desp(?:esas?|\.)? fin(?:anceiras?|\.)?\.?$")),
)

BY_NAME = {m.name: m for m in METRICS}


def normalize_label(label: str) -> str:
    """Rótulo sem rodapé, acento, caixa nem espaço repetido."""
    text = unicodedata.normalize("NFKD", clean_label(label))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text).casefold().strip(" :-")


def match_metric(label: str) -> tuple[MetricSpec, int] | None:
    """(métrica, tier) se o rótulo INTEIRO é uma métrica conhecida."""
    text = normalize_label(label)
    for spec in METRICS:
        for tier, pattern in spec.patterns:
            if pattern.match(text):
                return spec, tier
    return None
