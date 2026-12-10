"""Nenhuma linha se perde entre as regiões e a extração de tabelas."""

import pymupdf

from resumo.extractor.group_text_line import group_atoms_into_lines
from resumo.extractor.parsers import decomp_pdf
from resumo.extractor.section.build_section import DocumentSection, qualify_blocks
from resumo.extractor.section.detect_region_text import TableRegion, detect_regions
from resumo.extractor.section.optimized_table import enrich_line_regions

ROWS = [("R$ milhoes", "3T26", "3T25"), ("Receita", "1.111", "2.222"), ("EBITDA", "3.333", "4.444")]


def _pdf(path, tables: int) -> str:
    """Parágrafo, `tables` tabelas com bordas coladas umas nas outras e um fecho."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 60), "Texto antes das tabelas do relatorio")
    y = 80
    for t in range(tables):
        for r, row in enumerate(ROWS):
            for c, cell in enumerate(row):
                x = 50 + 150 * c
                page.draw_rect(pymupdf.Rect(x, y, x + 150, y + 16))
                page.insert_text((x + 4, y + 12), f"{cell}{t}" if r else cell, fontsize=9)
            y += 16
        y += 14
    page.insert_text((50, y + 10), "Texto depois das tabelas do relatorio")
    doc.save(path)
    return str(path)


def _content(path: str) -> str:
    lines = group_atoms_into_lines(decomp_pdf.extract_text_atoms(path))
    regions = enrich_line_regions(detect_regions(lines, []), path)
    return "\n".join(
        r.markdown if r.region_type == "table" else " ".join(ln.text for ln in r.lines)
        for r in regions
    )


def test_todas_as_tabelas_da_pagina_sao_extraidas_e_o_texto_fica(tmp_path):
    content = _content(_pdf(tmp_path / "a.pdf", tables=2))
    for expected in ("Texto antes", "1.1110", "1.1111", "4.4441", "Texto depois"):
        assert expected in content


def test_regiao_sem_tabela_detectada_vira_texto(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    for i in range(6):   # colunas alinhadas sem borda: região "uncertain", sem bbox
        for x, cell in ((50, "Linha"), (250, f"{i}.234"), (350, f"{i}.345"), (450, f"{i}.456")):
            page.insert_text((x, 100 + 14 * i), cell, fontsize=9)
    path = str(tmp_path / "b.pdf")
    doc.save(path)
    content = _content(path)
    assert all(f"{i}.456" in content for i in range(6))


def test_tabela_leva_unidade_e_pagina_ao_payload():
    table = TableRegion("table", 3, 0, 1, "| Receita | 10.599 |", "high", [], unit="R$ milhões")
    block = qualify_blocks(DocumentSection(title="Destaques", page=2, blocks=[table]))[0]
    assert (block["unit"], block["page"]) == ("R$ milhões", 3)


def test_tabela_com_numeros_em_formato_br_nao_e_descartada():
    """'10.599' não casava como valor financeiro: a tabela 'low' sumia do payload."""
    table = TableRegion("table", 0, 0, 1, "| Receita | 10.599 | 10.420 |", "low", [])
    assert qualify_blocks(DocumentSection("Destaques", 0, [table]))[0]["confidence"] == "high"
