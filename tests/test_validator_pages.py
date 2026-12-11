from resumo.summarizer.validator import InputValidator


def test_paginas_passam_a_base_1():
    """O parser conta páginas desde 0; o banco e o site mostram desde 1."""
    doc = InputValidator.validate({"sections": [{
        "title": "Destaques", "page": 0, "confidence": "high",
        "content": [{"type": "table", "markdown": "| a | b |", "page": 4, "unit": "R$ milhões"},
                    {"type": "text", "text": "texto"}],
    }]})
    section = doc.sections[0]
    assert section.page == 1
    assert (section.table_items[0].page, section.table_items[0].unit) == (5, "R$ milhões")
