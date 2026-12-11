"""Taxa de acerto do IndicatorExtractor contra o golden set (modo heurístico).

`fixtures/golden_keypoints.json` guarda os valores esperados, extraídos do PDF
independentemente do pipeline. Métrica errada NÃO falha o teste: ele imprime a
tabela e só falha se a taxa cair abaixo de GOLDEN_MIN_ACCURACY.

Só o VALOR entra na taxa; a variação e a página (base 1) são informativas, com piso próprio. Métricas `ambiguous` e
métricas extraídas que não estão no golden ("extra") ficam fora.
"""

import json
import re
from pathlib import Path

import pytest

from resumo.extractor.section import build_section
from resumo.LLM.summarize_pipeline import SummaryMode

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
GOLDEN = json.loads(
    (Path(__file__).parent / "fixtures" / "golden_keypoints.json").read_text(encoding="utf-8")
)

# Taxa medida na criação do golden set. Só sobe, junto com as correções do extrator.
GOLDEN_MIN_ACCURACY = 22 / 22
GOLDEN_MIN_PAGES = 1.0

pytestmark = pytest.mark.integration


def _normalize(text: str | None) -> str:
    """Sem espaços, sem separador de milhar, sem '+' inicial, um só sinal de menos."""
    if not text:
        return ""
    text = re.sub(r"\s+", "", text).replace("−", "-").replace("–", "-")
    text = re.sub(r"(?<=\d)\.(?=\d{3}(?!\d))", "", text)
    return text.lstrip("+").casefold()


def _spacy_model_ok() -> bool:
    try:
        import spacy
        spacy.load("pt_core_news_md")
        return True
    except (ImportError, OSError):
        return False


@pytest.fixture
def ticker_map(tmp_path, monkeypatch):
    """Mapa mínimo: o teste não depende do ticker_map.json da máquina."""
    path = tmp_path / "ticker_map.json"
    path.write_text(
        json.dumps({entry["ticker"][:4]: entry["ticker"][:4] for entry in GOLDEN.values()}),
        encoding="utf-8",
    )
    monkeypatch.setenv("TICKER_MAP_PATH", str(path))
    build_section.load_ticker_map.cache_clear()
    yield
    build_section.load_ticker_map.cache_clear()


def test_taxa_de_acerto(ticker_map, capsys):
    present = {name: entry for name, entry in GOLDEN.items() if (ASSETS / name).is_file()}
    if not present:
        pytest.skip("nenhum PDF do golden set em assets/")
    if not _spacy_model_ok():
        pytest.skip("modelo pt_core_news_md ausente")

    from resumo.pipeline import process_document

    lines: list[str] = []
    total = hits = var_total = var_hits = page_hits = 0

    for name, entry in present.items():
        result, _ = process_document(
            ASSETS / name, SummaryMode.HEURISTIC, ticker=entry["ticker"]
        )
        got = {k.metric: k for k in result.keypoints}
        lines.append(
            f"\n{entry['ticker']}  {name}\n"
            f"  tipo: esperado {entry['report_type_expected']}, "
            f"obtido {result.report.report_type.value}\n"
            f"  período: esperado {entry['period']}, obtido {result.report.period}"
        )
        for expected in entry["keypoints"]:
            keypoint = got.pop(expected["metric"], None)
            value = keypoint.value_text if keypoint else None
            variation = keypoint.variation_text if keypoint else None
            ok = _normalize(value) == _normalize(expected["value_text"])

            if expected.get("ambiguous"):
                status = "ambígua"
            else:
                total += 1
                hits += ok
                status = "ok" if ok else "ERRO"
                if expected["variation_text"]:
                    var_total += 1
                    var_hits += _normalize(variation) == _normalize(expected["variation_text"])
                page_hits += bool(keypoint) and keypoint.page == expected["page"]

            lines.append(
                f"  {status:<8} {expected['metric']:<22} "
                f"esperado {expected['value_text']} ({expected['variation_text']}) | "
                f"obtido {value} ({variation})"
            )
        for metric, keypoint in got.items():
            lines.append(
                f"  extra    {metric:<22} obtido {keypoint.value_text} "
                f"({keypoint.variation_text})"
            )

    assert total, "golden set sem nenhuma métrica não ambígua"
    accuracy = hits / total
    lines.append(f"\nvalor:    {hits}/{total} = {accuracy:.1%}")
    lines.append(f"variação: {var_hits}/{var_total} (informativa)")
    lines.append(f"página:   {page_hits}/{total} (base 1)")
    with capsys.disabled():
        print("\n".join(lines))

    # Com PDF faltando o denominador muda e a taxa não é comparável.
    if len(present) < len(GOLDEN):
        pytest.skip(f"só {len(present)}/{len(GOLDEN)} PDFs: limite não aplicado")
    assert accuracy >= GOLDEN_MIN_ACCURACY - 1e-9
    assert page_hits / total >= GOLDEN_MIN_PAGES - 1e-9
