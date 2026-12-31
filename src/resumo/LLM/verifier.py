"""
Verificação determinística do resumo narrativo, antes de gravar.

Reprova (nunca corrige) quando:
  - um valor ou percentual citado não existe nem nos keypoints nem no documento;
  - o valor atribuído a uma métrica difere do keypoint dela (só em "Resultado do
    período": nas outras seções o mesmo rótulo costuma ser de segmento ou outra linha);
  - falta uma das quatro seções, ou um trecho do prompt vazou para a resposta.

É estrita de propósito: arredondar ou converter unidade reprova. Não confere unidade,
direção ("alta"/"queda") nem número real usado em outro contexto: isso é da revisão.
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import TYPE_CHECKING, Iterable

from resumo.summarizer.text_metrics import TEXT_METRICS

if TYPE_CHECKING:                      # `resumo.result` importa este pacote
    from resumo.result import KeypointRecord

SECTIONS = ("Resultado do período", "Pontos de atenção", "Destaques positivos",
            "Contexto de mercado")
KEYPOINTS_MARKER = "INDICADORES EXTRAÍDOS"
_LEAKS = ("passo 1", "passo 2", "documento:", KEYPOINTS_MARKER.lower(), "você é um analista")

# Número solto: não pode estar colado em letra ("3T26", "P-79").
_NUMBER = re.compile(r"(?<![\w.,-])[-−]?(\d+(?:[.,]\d+)*)(?![\d])")
_CURRENCY_BEFORE = re.compile(r"(?:R\$|US\$)\s*[-−(]?\s*$", re.IGNORECASE)
_UNIT_AFTER = re.compile(r"\s*(?:%|p\.?p\.?(?!\w)|(?:mil|milh\w+|bilh\w+|trilh\w+)\b)", re.IGNORECASE)
_PERCENT_AFTER = re.compile(r"\s*(?:%|p\.?p\.?(?!\w))", re.IGNORECASE)
_SENTENCE_END = re.compile(r"\.\s+[A-ZÀ-Ú]|;|\n")


def _canonical(number: str) -> str:
    """'2.432.098' -> '2432098'; '10,0' -> '10'; '32.6' (gráfico) -> '32,6'."""
    if "," not in number and re.fullmatch(r"\d+\.\d{1,2}", number):
        number = number.replace(".", ",")
    number = number.replace(".", "")
    if "," in number:
        number = number.rstrip("0").rstrip(",")
    return number


def _numbers(text: str) -> set[str]:
    # o documento vem em JSON: "\n2.432" não pode virar "n2.432" e ser ignorado
    text = text.replace("\\n", " ").replace("\\t", " ")
    return {_canonical(m.group(1)) for m in _NUMBER.finditer(text)}


def _is_financial(text: str, match: re.Match) -> bool:
    """Valor ou percentual. Ano, contagem e numeração de lista ficam de fora."""
    raw = match.group(1)
    return bool("," in raw or re.search(r"\.\d{3}", raw)
                or _UNIT_AFTER.match(text, match.end())
                or _CURRENCY_BEFORE.search(text, 0, match.start()))


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def _result_section(summary: str) -> str:
    """Texto de "Resultado do período". Sem esse título, devolve tudo (confere demais,
    nunca de menos)."""
    titles = [_fold(s) for s in SECTIONS]
    body, inside, found = [], False, False
    for line in summary.splitlines():
        title = _fold(line).strip(" #*:\t")
        if title in titles:
            inside = title == titles[0]
            found = found or inside
        elif inside:
            body.append(line)
    return "\n".join(body) if found else summary


def _wrong_attributions(summary: str, keypoints: dict[str, str]) -> list[str]:
    problems = []
    for metric in TEXT_METRICS:
        expected = keypoints.get(metric.name)
        if expected is None:
            continue
        wanted = _numbers(expected)
        for label in metric.label.finditer(summary):
            sentence = summary[label.end():label.end() + 110]
            end = _SENTENCE_END.search(sentence)
            sentence = sentence[:end.start()] if end else sentence
            for match in _NUMBER.finditer(sentence):
                suffix = _PERCENT_AFTER.match(sentence, match.end())
                if suffix and "p" in suffix.group(0).lower():
                    continue                      # p.p. é variação, nunca o valor
                if bool(suffix) != metric.percent or not _is_financial(sentence, match):
                    continue
                if _canonical(match.group(1)) not in wanted:
                    problems.append(f"{metric.name}: citado {match.group(1)}, keypoint {expected}")
                break      # só o primeiro valor depois do rótulo é o da métrica
    return problems


def verify_summary(
    summary: str, keypoints: Iterable["KeypointRecord"], document: str,
) -> list[str]:
    """Problemas encontrados; lista vazia = aprovado."""
    keypoints = tuple(keypoints)
    known = _numbers(document)
    for k in keypoints:
        known |= _numbers(json.dumps([k.value_text, k.variation_text], ensure_ascii=False))

    unknown = dict.fromkeys(
        m.group(1) for m in _NUMBER.finditer(summary)
        if _is_financial(summary, m) and _canonical(m.group(1)) not in known)
    problems = [f"número fora do documento: {n}" for n in unknown]
    problems += _wrong_attributions(_result_section(summary), {k.metric: k.value_text for k in keypoints})

    folded = _fold(summary)
    problems += [f"seção ausente: {s}" for s in SECTIONS if _fold(s) not in folded]
    problems += [f"trecho do prompt na resposta: {t!r}" for t in _LEAKS if _fold(t) in folded]
    return problems
