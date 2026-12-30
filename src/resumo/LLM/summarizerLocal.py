from __future__ import annotations

import json
from typing import TYPE_CHECKING, Iterable

from resumo.LLM.prompts import build_summary_prompt
from resumo.LLM.provider import LLMProvider

if TYPE_CHECKING:                      # `resumo.result` importa este pacote
    from resumo.result import KeypointRecord


def _indicator_line(k: "KeypointRecord") -> str:
    period = f" ({k.period})" if k.period else ""
    variation = f" | variação {k.variation_text}" if k.variation_text else ""
    return f"- {k.metric}{period}: {k.value_text}{variation}"


def serialize_sections(payload: dict) -> str:
    # Compacto: o modelo não precisa de indentação, e espaço também é token
    # (~13% a menos de caracteres no PDF de exemplo).
    return json.dumps(payload["sections"], ensure_ascii=False, separators=(",", ":"))


def summarizeLLM(
    payload: dict,
    provider: LLMProvider,
    keypoints: Iterable["KeypointRecord"] = (),
    period: str | None = None,
) -> str:
    """Gera o resumo narrativo a partir das seções e dos keypoints.
    Lança LLMError em caso de falha (ver resumo.LLM.client)."""
    indicators = "\n".join(_indicator_line(k) for k in keypoints)
    return provider.generate(build_summary_prompt(serialize_sections(payload), indicators, period))
