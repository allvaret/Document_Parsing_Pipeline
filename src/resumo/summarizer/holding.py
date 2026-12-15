"""Marcador de holding: decide se as regras de investidas valem para o documento.

Três origens, em ordem de precedência (a primeira que decide, vence):

1. Parâmetro explícito (`manual=True/False`): quem chama sabe. `False` veta a busca.
2. Arquivo curado `data/holdings.json` (prefixo de 4 letras do ticker; `HOLDINGS_PATH` troca).
3. Busca: soma de sinais no próprio documento. Só marca com a tabela de investidas
   (obrigatória) mais pontos suficientes. A palavra "holding" sozinha não marca (todo
   "Itaú Unibanco Holding" a repete), nem o título "Equivalência Patrimonial" (Cemig), nem a
   linha de DRE "Resultado de equivalência patrimonial" (Petrobras, Vale, Klabin).

Falso positivo custa mais que falso negativo (investida inventada num relatório comum), por
isso o limiar é alto e todo motivo fica registrado em `HoldingInfo.motivos`.
"""

from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Optional

from .investees import RosterResult
from .models import HoldingInfo, Section

THRESHOLD = 5

_TITLE = re.compile(
    r"empresas investidas|\binvestidas\b|equival[êe]ncia patrimonial|"
    r"participa[çc][õo]es societ[áa]rias|controladas e coligadas", re.IGNORECASE)
_HOLDING = re.compile(r"\bholding\b", re.IGNORECASE)
_INVESTIDAS = re.compile(r"\binvestidas?\b", re.IGNORECASE)
_EQUIVALENCIA = re.compile(r"equival[êe]ncia patrimonial", re.IGNORECASE)


@lru_cache(maxsize=1)
def _manual_roots() -> frozenset[str]:
    path = Path(os.environ.get("HOLDINGS_PATH") or Path(__file__).parents[1] / "data" / "holdings.json")
    if not path.is_file():
        return frozenset()
    data = json.loads(path.read_text(encoding="utf-8"))
    return frozenset(k.upper() for k in data if not k.startswith("_"))


def reload_manual() -> None:
    """Para testes e para quem edita o arquivo em tempo de execução."""
    _manual_roots.cache_clear()


def manual_mark(ticker: Optional[str], flag: Optional[bool] = None) -> Optional[bool]:
    """Marcação manual: o parâmetro explícito, senão o arquivo curado. None = sem marcação."""
    if flag is not None:
        return flag
    if ticker and ticker.strip()[:4].upper() in _manual_roots():
        return True
    return None


class HoldingDetector:
    @staticmethod
    def detect(
        sections: tuple[Section, ...],
        roster: RosterResult,
        manual: Optional[bool] = None,
    ) -> HoldingInfo:
        if manual is not None:
            return HoldingInfo(
                marcada=manual, origem="manual",
                motivos=["marcada como holding (ticker ou flag)" if manual
                         else "marcada como NÃO holding (flag explícita)"])

        points, reasons = 0, []
        if roster.anchored:
            points += 3
            reasons.append(f"+3 estrutura: {roster.reasons[0]}")
        titles = [s.title for s in sections if _TITLE.search(s.title)]
        if titles:
            points += 2
            reasons.append(f"+2 título de seção sobre investidas: '{titles[0]}'")

        corpus = " ".join(part for s in sections for part in (s.title, *s.texts))
        holding_n = len(_HOLDING.findall(corpus))
        if holding_n >= 10:
            points += 2
            reasons.append(f"+2 'holding' citada {holding_n}x")
        elif holding_n >= 3:
            points += 1
            reasons.append(f"+1 'holding' citada {holding_n}x")
        investidas_n = len(_INVESTIDAS.findall(corpus))
        if investidas_n >= 5:
            points += 1
            reasons.append(f"+1 'investida(s)' citada {investidas_n}x")
        equivalencia_n = len(_EQUIVALENCIA.findall(corpus))
        if equivalencia_n >= 3:
            points += 1
            reasons.append(f"+1 'equivalência patrimonial' citada {equivalencia_n}x")

        marked = roster.anchored and points >= THRESHOLD
        if not marked:
            reasons.append(f"não marcada: {points} ponto(s), "
                           f"{'com' if roster.anchored else 'sem'} tabela de investidas "
                           f"(limiar {THRESHOLD})")
        return HoldingInfo(marcada=marked, origem="busca", pontos=points, motivos=reasons)
