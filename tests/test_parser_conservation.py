"""Quanto do conteúdo do PDF sobrevive ao parser, em todos os PDFs de `assets/`.

Mede os números (a matéria-prima das métricas): quantos dos que o PyMuPDF lê no PDF
aparecem nas seções (`parse_document`) e no payload que alimenta os resumos. Não depende
de golden set, então vale para qualquer relatório novo colocado na pasta.

Parte do que fica de fora é legítimo (rodapé, cabeçalho repetido, avisos legais): a medida
serve para comparar versões do parser, não para chegar a 100%.
"""

import re
from collections import Counter
from pathlib import Path

import pytest

ASSETS = Path(__file__).resolve().parents[1] / "assets"
_NUMBER = re.compile(r"\d[\d.,]*\d|\d")

# Média medida. Só sobe, junto com as correções do parser.
MIN_MEAN_SECTIONS = 0.98

pytestmark = pytest.mark.integration


def _numbers(texts) -> Counter:
    return Counter(n for t in texts for n in _NUMBER.findall(t))


def _kept(source: Counter, out: Counter) -> float:
    return sum((source & out).values()) / max(sum(source.values()), 1)


def test_conservacao_dos_numeros(capsys):
    pdfs = sorted(ASSETS.glob("*.pdf"))
    if not pdfs:
        pytest.skip("nenhum PDF em assets/")
    try:
        import spacy
        spacy.load("pt_core_news_md")
    except (ImportError, OSError):
        pytest.skip("modelo pt_core_news_md ausente")

    import pymupdf

    from resumo.extractor.parser_pipeline import parse_document
    from resumo.extractor.section.build_section import build_sections_payload

    lines, in_sections, in_payload = [], [], []
    for pdf in pdfs:
        with pymupdf.open(pdf) as doc:
            source = _numbers(page.get_text() for page in doc)
        sections = parse_document(str(pdf))
        parsed = _numbers(
            [s.title for s in sections]
            + [b if isinstance(b, str) else b.markdown for s in sections for b in s.blocks]
        )
        filtered = build_sections_payload(sections)
        payload = _numbers(
            [s["title"] for s in filtered]
            + [b.get("text") or b.get("markdown") for s in filtered for b in s["content"]]
        )
        in_sections.append(_kept(source, parsed))
        in_payload.append(_kept(source, payload))
        lines.append(f"  seções {in_sections[-1]:4.0%}  payload {in_payload[-1]:4.0%}  {pdf.name}")

    mean_sections = sum(in_sections) / len(pdfs)
    mean_payload = sum(in_payload) / len(pdfs)
    lines.append(f"média ({len(pdfs)} PDFs): seções {mean_sections:.1%}, payload {mean_payload:.1%}")
    with capsys.disabled():
        print("\n" + "\n".join(lines))

    assert mean_sections >= MIN_MEAN_SECTIONS
