from enum import Enum

from resumo.LLM.errors import SummaryRejectedError
from resumo.LLM.provider import LLMProvider
from resumo.LLM.summarizerLocal import serialize_sections, summarizeLLM
from resumo.LLM.verifier import verify_summary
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


def summarize_llm(
    payload: dict, provider: LLMProvider, keypoints=(), period: str | None = None,
) -> str:
    """Resumo narrativo via LLM, verificado contra o documento e os keypoints.
    Lança LLMError se o provedor falhar e SummaryRejectedError se o texto reprovar."""
    text = summarizeLLM(payload, provider, keypoints, period)
    problems = verify_summary(text, keypoints, serialize_sections(payload))
    if problems:
        raise SummaryRejectedError(problems, text)
    return text
