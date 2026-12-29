"""
SummaryAssembler — Orquestrador do pipeline de resumo executivo.
"""

from __future__ import annotations

from .holding import HoldingDetector, manual_mark
from .indicator_extractor import IndicatorExtractor
from .own_names import own_names
from .investees import find_investees
from .metadata_extractor import MetadataExtractor
from .models import ExecutiveSummary
from .observation_builder import ObservationBuilder
from .section_ranker import SectionRanker
from .topic_classifier import TopicClassifier
from .validator import InputValidator


class SummaryAssembler:
    """
    Orquestra todos os módulos do pipeline para gerar o resumo executivo.

    Uso:
        summary = SummaryAssembler.assemble(raw_json)
        output_dict = summary.to_dict()
    """

    @staticmethod
    def assemble(
        raw_input: dict,
        top_n: int | None = None,
        ticker: str | None = None,
        holding: bool | None = None,
    ) -> ExecutiveSummary:
        """
        Executa o pipeline completo de geração do resumo executivo.

        Args:
            raw_input: Dicionário com 'sections' e opcionalmente 'metadata'.
            top_n: Número de seções relevantes a incluir (default: config.TOP_N_SECTIONS).
            ticker: ticker já identificado; consulta o arquivo de holdings curadas.
            holding: marcação explícita (True/False) que vence o arquivo e a busca.

        Returns:
            ExecutiveSummary com todos os dados processados.
        """
        # 1. Validar input
        doc = InputValidator.validate(raw_input)

        # 2. Extrair metadados
        header = MetadataExtractor.extract(doc)

        # 3. Classificar tópicos
        topics = TopicClassifier.classify(doc.sections)

        # 4. Ranquear seções
        rank_kwargs = {}
        if top_n is not None:
            rank_kwargs["top_n"] = top_n
        ranked_sections = SectionRanker.rank(doc.sections, topics, **rank_kwargs)

        # 5. Holding: só o documento marcado ganha a lista de investidas. Vem antes dos
        # indicadores porque a marca muda o que o texto livre pode fornecer.
        target = IndicatorExtractor.target_period(doc.sections, doc.metadata.period)
        roster = find_investees(doc.sections, target)
        holding_info = HoldingDetector.detect(
            doc.sections, roster, manual=manual_mark(ticker, holding))
        investees = roster.investees if holding_info.marcada else []
        if holding_info.marcada and not investees:
            holding_info.motivos.append("marcada, mas nenhuma investida achada nas tabelas")

        # 6. Extrair indicadores (com scores para deduplicação)
        section_scores = {
            rs.section_index: rs.relevance_score for rs in ranked_sections
        }
        indicators = IndicatorExtractor.extract(
            doc.sections, section_scores, period=doc.metadata.period,
            own_names=own_names(ticker), holding=holding_info.marcada)

        # 7. Construir observações
        observations = ObservationBuilder.build(doc.sections, topics, indicators)

        # 8. Montar resultado
        return ExecutiveSummary(
            header=header,
            principais_assuntos=topics,
            secoes_relevantes=ranked_sections,
            indicadores=indicators,
            observacoes=observations,
            holding=holding_info,
            investidas=investees,
        )

    @staticmethod
    def assemble_to_dict(
        raw_input: dict,
        top_n: int | None = None,
    ) -> dict:
        """
        Atalho: executa o pipeline e retorna diretamente como dict.

        Args:
            raw_input: Dicionário com 'sections' e opcionalmente 'metadata'.
            top_n: Número de seções relevantes a incluir.

        Returns:
            Dicionário JSON-compatível com o resumo executivo.
        """
        summary = SummaryAssembler.assemble(raw_input, top_n=top_n)
        return summary.to_dict()
