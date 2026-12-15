from enum import Enum

from resumo.LLM.provider import LLMProvider
from resumo.LLM.summarizerLocal import summarizeLLM
from resumo.summarizer.assembler import SummaryAssembler
from resumo.summarizer.models import ExecutiveSummary


class SummaryMode(str, Enum):
    """Modo de resumo. Sempre escolhido explicitamente por quem chama."""
    HEURISTIC = "heuristic"
    LLM = "llm"


def summarize_heuristic(
    payload: dict, ticker: str | None = None, holding: bool | None = None,
) -> ExecutiveSummary:
    """Resumo heurístico: determinístico, sem dependência externa.
    É a fonte dos keypoints numéricos em qualquer modo. `ticker`/`holding` só alimentam o
    marcador de holding (manual vence a busca)."""
    return SummaryAssembler.assemble(payload, ticker=ticker, holding=holding)


def summarize_llm(payload: dict, provider: LLMProvider) -> str:
    """Resumo narrativo via LLM. Lança LLMError em caso de falha."""
    return summarizeLLM(payload, provider)
