"""Taxa de acerto do IndicatorExtractor contra o golden set (modo heurístico).

`fixtures/golden_keypoints.json` guarda os valores esperados, extraídos do PDF
independentemente do pipeline. Métrica errada NÃO falha o teste: ele imprime a
tabela e só falha se a taxa cair abaixo de GOLDEN_MIN_ACCURACY.

Só o VALOR entra na taxa; a variação e a página (base 1) são informativas, com piso próprio. Métricas `ambiguous` e
métricas extraídas que não estão no golden ("extra") ficam fora da taxa.

Escopo: `forbidden` lista o que NÃO pode sair para o documento (métrica de investida ou de
segmento lida como da empresa). Sem `values`, a métrica inteira é proibida; com `values`,
só aqueles valores.

`known_failure` (em keypoint ou forbidden) é um xfail estrito: o erro conhecido não conta
na taxa nem falha a suíte, mas aparece no relatório; quando o extrator passa a acertar, o
teste FALHA até a marca ser removida (a catraca só sobe). Todo valor esperado vem do PDF
(página e linha em `source_quote`), nunca da saída do extrator.
"""

import json
import re
import tempfile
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


@pytest.fixture(scope="module")
def results():
    """Processa cada PDF do golden uma vez e entrega (presentes, resultados)."""
    present = {name: entry for name, entry in GOLDEN.items() if (ASSETS / name).is_file()}
    if not present:
        pytest.skip("nenhum PDF do golden set em assets/")
    if not _spacy_model_ok():
        pytest.skip("modelo pt_core_news_md ausente")

    from resumo.pipeline import process_document

    # Mapa mínimo: o teste não depende do ticker_map.json da máquina.
    tmp = tempfile.TemporaryDirectory()
    path = Path(tmp.name) / "ticker_map.json"
    path.write_text(
        json.dumps({entry["ticker"][:4]: entry["ticker"][:4] for entry in GOLDEN.values()}),
        encoding="utf-8",
    )
    patch = pytest.MonkeyPatch()
    patch.setenv("TICKER_MAP_PATH", str(path))
    build_section.load_ticker_map.cache_clear()
    try:
        out = {
            name: process_document(ASSETS / name, SummaryMode.HEURISTIC, ticker=entry["ticker"])[0]
            for name, entry in present.items()
        }
    finally:
        patch.undo()
        build_section.load_ticker_map.cache_clear()
        tmp.cleanup()
    return present, out


def test_golden_bem_formado():
    """Sem PDF: toda entrada cita a fonte, e `forbidden` diz o porquê."""
    for name, entry in GOLDEN.items():
        assert entry["keypoints"], name
        for kp in entry["keypoints"]:
            assert kp["page"] >= 1 and kp["source_quote"], (name, kp["metric"])
        for rule in entry.get("forbidden", []):
            assert rule["metric"] and rule["reason"] and rule["source"], (name, rule)


def test_taxa_de_acerto(results, capsys):
    present, out = results
    lines: list[str] = []
    total = hits = var_total = var_hits = page_hits = 0
    known = 0
    fixed: list[str] = []

    for name, entry in present.items():
        result = out[name]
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
            elif expected.get("known_failure"):
                known += 1
                status = "conhecido"
                if ok:
                    fixed.append(f"{name}: {expected['metric']}")
            else:
                total += 1
                hits += ok
                status = "ok" if ok else "ERRO"
                if expected["variation_text"]:
                    var_total += 1
                    var_hits += _normalize(variation) == _normalize(expected["variation_text"])
                page_hits += bool(keypoint) and keypoint.page == expected["page"]

            lines.append(
                f"  {status:<9} {expected['metric']:<22} "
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
    lines.append(f"erros conhecidos de valor: {known} (fora da taxa)")
    with capsys.disabled():
        print("\n".join(lines))

    assert not fixed, f"extrator passou a acertar; remova known_failure de: {fixed}"
    # Com PDF faltando o denominador muda e a taxa não é comparável.
    if len(present) < len(GOLDEN):
        pytest.skip(f"só {len(present)}/{len(GOLDEN)} PDFs: limite não aplicado")
    assert accuracy >= GOLDEN_MIN_ACCURACY - 1e-9
    assert page_hits / total >= GOLDEN_MIN_PAGES - 1e-9


def test_escopo_proibido(results, capsys):
    """Métrica de investida/segmento não pode sair como da empresa."""
    present, out = results
    lines: list[str] = []
    violations: list[str] = []
    fixed: list[str] = []

    for name, entry in present.items():
        got = {k.metric: k for k in out[name].keypoints}
        for rule in entry.get("forbidden", []):
            keypoint = got.get(rule["metric"])
            wrong = {_normalize(v) for v in rule.get("values", [])}
            violated = keypoint is not None and (
                not wrong or _normalize(keypoint.value_text) in wrong)
            label = f"{name}: {rule['metric']} ({rule['reason']})"
            if rule.get("known_failure"):
                if violated:
                    lines.append(f"  conhecido {label} | saiu {keypoint.value_text}")
                else:
                    fixed.append(label)
            elif violated:
                violations.append(f"{label} | saiu {keypoint.value_text}")

    with capsys.disabled():
        print("\nescopo proibido, erros conhecidos:\n" + "\n".join(lines))
    assert not violations, "métrica fora de escopo:\n" + "\n".join(violations)
    assert not fixed, f"escopo corrigido; remova known_failure de:\n" + "\n".join(fixed)


def test_pagina_dos_erros_conhecidos(results):
    """Um erro conhecido de valor não desculpa a página: ela vem do PDF e tem de bater.
    (BB Lucro: o texto corrido da Tabela 1 está na p.4 e o item de texto agora guarda isso.)"""
    present, out = results
    wrong = []
    for name, entry in present.items():
        got = {k.metric: k for k in out[name].keypoints}
        for expected in entry["keypoints"]:
            keypoint = got.get(expected["metric"])
            if expected.get("known_failure") and keypoint and keypoint.page != expected["page"]:
                wrong.append(f"{name}: {expected['metric']} p{keypoint.page} (esperado p{expected['page']})")
    assert not wrong, "\n".join(wrong)
