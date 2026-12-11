"""Invariantes dos keypoints em TODOS os PDFs de `assets/` (várias empresas e formatos).

O golden set mede acerto em poucos relatórios; aqui não há gabarito, só regras que qualquer
keypoint correto cumpre, em qualquer formato:
  - métrica percentual (ROE, margens, Basileia...) tem valor em %, nunca em p.p.;
  - métrica monetária tem valor numérico, nunca % nem múltiplo ("1,2x");
  - a variação nunca repete o valor;
  - o extrator não quebra.

Violação NÃO é erro de teste isolado: o teste imprime a lista e só falha se o total passar de
MAX_VIOLATIONS (a catraca só desce, junto com as correções do extrator).
"""

import re
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pytest

from resumo.summarizer.assembler import SummaryAssembler

ROOT = Path(__file__).resolve().parents[1]
PDFS = sorted(p for p in (ROOT / "assets").rglob("*.pdf") if p.is_file())

# Zerado na fase C do extrator; qualquer violação nova é regressão.
MAX_VIOLATIONS = 0

PERCENT_METRICS = {"Margem Líquida", "ROE", "ROAE", "Índice de Basileia",
                   "Índice de Eficiência", "Índice de Remuneração"}
_PERCENT = re.compile(r"^[-−+]?\d[\d.,]*\s*%$")
_MONEY = re.compile(r"^(?:R\$|US\$)?\s*\(?[-−]?\d[\d.,]*\)?(?:\s*(?:mil|milhões|milhão|bilhões|bilhão))?$")

pytestmark = pytest.mark.integration


def _payload(path: Path) -> dict:
    from resumo.extractor.parser_pipeline import parse_document
    from resumo.extractor.section.json_pipeline import serialize
    return serialize(parse_document(str(path)), path)


def violations_of(name: str, indicators) -> list[str]:
    found = []
    for ind in indicators:
        value, variation = (ind.valor or "").strip(), (ind.variacao or "").strip()
        if ind.nome in PERCENT_METRICS:
            if not _PERCENT.match(value):
                found.append(f"{name}: {ind.nome} deveria ter valor em %, veio {value!r}")
        elif not _MONEY.match(value):
            found.append(f"{name}: {ind.nome} deveria ter valor numérico, veio {value!r}")
        if variation and variation == value:
            found.append(f"{name}: {ind.nome} repete o valor na variação ({value!r})")
    return found


@pytest.fixture(scope="module")
def payloads() -> dict[str, dict]:
    if not PDFS:
        pytest.skip("nenhum PDF em assets/")
    with ProcessPoolExecutor(4) as pool:
        return dict(zip((p.name for p in PDFS), pool.map(_payload, PDFS)))


def test_invariantes_em_todos_os_pdfs(payloads, capsys):
    found: list[str] = []
    total = 0
    for name, payload in payloads.items():
        indicators = SummaryAssembler.assemble(payload).indicadores
        total += len(indicators)
        found += violations_of(name, indicators)
    with capsys.disabled():
        print(f"\n{len(payloads)} PDFs, {total} keypoints, {len(found)} violações")
        print("\n".join(found))
    assert len(found) <= MAX_VIOLATIONS


@pytest.mark.parametrize("value", ["2,4 p.p.", "-5,0 pp", "1,2x", "R$ 393 mil x"])
def test_violacao_e_detectada(value):
    from resumo.summarizer.models import Indicator
    assert violations_of("t", [Indicator("ROE", value)])
    assert violations_of("t", [Indicator("EBITDA", "12%")])
