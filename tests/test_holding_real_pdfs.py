"""O marcador de holding (busca, sem marcação manual) em TODOS os PDFs de `assets/`.

Gabarito: Itaúsa e BB Seguridade são holdings; Petrobras, Vale, Klabin, Cemig, Pomo, bancos e
BR Partners não são. Falso positivo é o erro caro (investida inventada num relatório comum).

Limite conhecido, medido: o 1T26 da BB Seguridade soma só 4 pontos (limiar 5) e não é marcado
pela busca; é para isso que existe a marcação manual (`data/holdings.json`).
"""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pytest

from resumo.summarizer.assembler import SummaryAssembler

ROOT = Path(__file__).resolve().parents[1]
PDFS = sorted(p for p in (ROOT / "assets").rglob("*.pdf") if p.is_file())

HOLDING_MARKERS = ("itausa", "bb-seguridade")
FALSE_NEGATIVES_KNOWN = {"bb-seguridade-2026-03-31-CrHpbBDJ.pdf"}

pytestmark = pytest.mark.integration


def _payload(path: Path) -> dict:
    from resumo.extractor.parser_pipeline import parse_document
    from resumo.extractor.section.json_pipeline import serialize
    return serialize(parse_document(str(path)), path)


@pytest.fixture(scope="module")
def summaries():
    if not PDFS:
        pytest.skip("nenhum PDF em assets/")
    with ProcessPoolExecutor(4) as pool:
        payloads = list(pool.map(_payload, PDFS))
    return {p.name: SummaryAssembler.assemble(pl) for p, pl in zip(PDFS, payloads)}


def test_so_holding_e_marcada_pela_busca(summaries):
    erros = []
    for name, s in summaries.items():
        esperada = any(m in name.lower() for m in HOLDING_MARKERS)
        if s.holding.marcada and not esperada:
            erros.append(f"FALSO POSITIVO {name}: {s.holding.motivos}")
        if not s.holding.marcada and esperada and name not in FALSE_NEGATIVES_KNOWN:
            erros.append(f"FALSO NEGATIVO {name}: {s.holding.motivos}")
    assert not erros, "\n".join(erros)


def test_itausa_traz_as_investidas_com_contribuicao(summaries):
    for name, s in summaries.items():
        if "itausa" not in name.lower():
            continue
        nomes = {i.nome for i in s.investidas}
        assert {"Itaú Unibanco", "Dexco", "Alpargatas", "Motiva", "NTS"} <= nomes, name
        itau = next(i for i in s.investidas if i.nome == "Itaú Unibanco")
        assert itau.indicadores and itau.indicadores[0].valor, name


def test_bb_seguridade_traz_as_empresas_do_grupo(summaries):
    for name, s in summaries.items():
        if "bb-seguridade" in name.lower() and s.holding.marcada:
            assert {"Brasilseg", "Brasilprev", "Brasilcap"} <= {i.nome for i in s.investidas}, name


def test_documento_nao_holding_nao_ganha_investidas(summaries):
    for name, s in summaries.items():
        if not s.holding.marcada:
            assert s.investidas == [], name
