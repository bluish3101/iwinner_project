# projeto_winner/core/knowledge/rag_engine.py

r"""
RAG Engine — Retrieval-Augmented Generation.

Orquestra a busca no Qdrant + decisao de confianca.

Fluxo:
  1. Recebe query em texto
  2. Gera embedding via OpenAI
  3. Busca no Qdrant (via VectorStore async)
  4. Aplica thresholds de confianca
  5. Retorna RagResult com contexto e nivel de confianca

Thresholds:
  score >= 0.75  -> HIGH   (responde com base no RAG, cita fonte)
  score >= 0.50  -> MEDIUM (responde com ressalva de confianca media)
  score <  0.50  -> LOW    (aciona LLM diretamente, sem RAG)
"""

import asyncio
from dataclasses import dataclass, field
from typing import Optional

from loguru import logger

from core.knowledge.vector_store import VectorStore, SearchResult


@dataclass
class RagResult:
    """Resultado completo de uma consulta RAG."""

    # Configuracao da busca
    query: str
    materia: Optional[str]

    # Resultados da busca
    results: list[SearchResult] = field(default_factory=list)

    # Metricas
    top_score: float = 0.0
    avg_score: float = 0.0
    total_found: int = 0

    # Decisao de confianca
    confidence_level: str = "low"   # high / medium / low
    use_rag: bool = False            # True se deve usar contexto RAG
    use_llm_direct: bool = True      # True se deve ir direto para LLM

    # Contexto formatado para enviar ao LLM
    context_text: str = ""
    sources: list[str] = field(default_factory=list)

    @property
    def has_results(self) -> bool:
        return len(self.results) > 0

    def get_context_for_llm(self, max_chars: int = 4000) -> str:
        """
        Formata o contexto RAG para inserir no prompt do LLM.
        Limita o tamanho para nao estourar context window.
        """
        if not self.results:
            return ""

        parts = ["=== CONTEXTO DA BASE DE CONHECIMENTO ===\n"]
        total_chars = 0

        for i, result in enumerate(self.results, 1):
            chunk = (
                f"[Trecho {i} | Materia: {result.materia} | "
                f"Tipo: {result.content_type} | "
                f"Relevancia: {result.score:.2f}]\n"
                f"{result.text}\n"
                f"{'---' * 20}\n"
            )
            if total_chars + len(chunk) > max_chars:
                break
            parts.append(chunk)
            total_chars += len(chunk)

        parts.append("=== FIM DO CONTEXTO ===\n")
        return "".join(parts)


class RagEngine:
    """
    Motor RAG do Projeto Winner.

    Gerencia embeddings e busca semantica com decisao de confianca.
    """

    # Thresholds de confianca
    HIGH_CONFIDENCE = 0.75
    MEDIUM_CONFIDENCE = 0.50

    def __init__(self, vector_store: VectorStore):
        self._store = vector_store
        self._openai_client = None

    def _get_openai_client(self):
        """Lazy init do cliente OpenAI."""
        if self._openai_client is None:
            import os
            from openai import OpenAI
            api_key = os.getenv("OPENAI_API_KEY")
            if not api_key:
                raise ValueError(
                    "OPENAI_API_KEY nao encontrada no .env"
                )
            self._openai_client = OpenAI(api_key=api_key)
        return self._openai_client

    async def query(
        self,
        text: str,
        materia: Optional[str] = None,
        content_type: Optional[str] = None,
        min_quality: float = 0.4,
        limit: int = 5,
    ) -> RagResult:
        """
        Executa query RAG completa.

        Args:
            text:         Texto da pergunta/query
            materia:      Filtrar por materia (opcional)
            content_type: Filtrar por tipo de conteudo (opcional)
            min_quality:  Score minimo de qualidade dos chunks
            limit:        Maximo de resultados

        Returns:
            RagResult com contexto e decisao de confianca
        """
        result = RagResult(query=text, materia=materia)

        if not self._store.is_ready:
            logger.warning(
                "RagEngine: VectorStore nao esta pronto. "
                "Usando LLM direto."
            )
            result.use_llm_direct = True
            result.use_rag = False
            result.confidence_level = "low"
            return result

        try:
            # 1. Gera embedding da query em thread separada
            embedding = await self._embed_text(text)
            if not embedding:
                result.use_llm_direct = True
                return result

            # 2. Busca no Qdrant
            search_results = await self._store.search(
                query_vector=embedding,
                limit=limit,
                materia=materia,
                content_type=content_type,
                min_quality=min_quality,
                score_threshold=self.MEDIUM_CONFIDENCE,
            )

            result.results = search_results
            result.total_found = len(search_results)

            # 3. Calcula metricas de score
            if search_results:
                result.top_score = search_results[0].score
                result.avg_score = sum(
                    r.score for r in search_results
                ) / len(search_results)
            else:
                result.top_score = 0.0
                result.avg_score = 0.0

            # 4. Decide nivel de confianca
            result = self._apply_confidence_thresholds(result)

            # 5. Formata contexto
            if result.use_rag:
                result.context_text = result.get_context_for_llm()
                result.sources = list({
                    r.materia for r in search_results
                })

            logger.debug(
                f"RAG query: '{text[:50]}' | "
                f"top_score={result.top_score:.3f} | "
                f"confidence={result.confidence_level} | "
                f"use_rag={result.use_rag}"
            )

        except Exception as e:
            logger.error(f"Erro no RagEngine.query: {e}")
            result.use_llm_direct = True
            result.confidence_level = "low"

        return result

    def _apply_confidence_thresholds(self, result: RagResult) -> RagResult:
        """Aplica os thresholds de confianca e decide estrategia."""
        if result.top_score >= self.HIGH_CONFIDENCE:
            result.confidence_level = "high"
            result.use_rag = True
            result.use_llm_direct = False

        elif result.top_score >= self.MEDIUM_CONFIDENCE:
            result.confidence_level = "medium"
            result.use_rag = True
            result.use_llm_direct = True   # LLM + contexto RAG

        else:
            result.confidence_level = "low"
            result.use_rag = False
            result.use_llm_direct = True   # LLM direto, sem RAG

        return result

    async def _embed_text(
        self, text: str
    ) -> Optional[list[float]]:
        """
        Gera embedding do texto via OpenAI.
        Roda em thread separada para nao bloquear event loop.
        """
        loop = asyncio.get_event_loop()
        try:
            embedding = await loop.run_in_executor(
                None,
                lambda: self._embed_sync(text),
            )
            return embedding
        except Exception as e:
            logger.error(f"Erro ao gerar embedding: {e}")
            return None

    def _embed_sync(self, text: str) -> list[float]:
        """Gera embedding sincrono (roda em thread)."""
        client = self._get_openai_client()
        response = client.embeddings.create(
            input=text,
            model="text-embedding-ada-002",
        )
        return response.data[0].embedding

    async def get_chunks_for_subject(
        self,
        materia: str,
        content_type: str = "teoria",
        limit: int = 10,
        min_quality: float = 0.5,
    ) -> list[SearchResult]:
        """
        Busca chunks de uma materia especifica sem query semantica.
        Usado para gerar questoes: pega trechos da materia diretamente.
        """
        if not self._store.is_ready:
            return []

        loop = asyncio.get_event_loop()
        try:
            results = await loop.run_in_executor(
                None,
                lambda: self._scroll_by_subject(
                    materia=materia,
                    content_type=content_type,
                    limit=limit,
                    min_quality=min_quality,
                ),
            )
            return results
        except Exception as e:
            logger.error(f"Erro em get_chunks_for_subject: {e}")
            return []

    def _scroll_by_subject_sync(
        self,
        materia: str,
        content_type: str,
        limit: int,
        min_quality: float,
    ) -> list[SearchResult]:
        """Scroll por materia sem vetor de busca (roda em thread)."""
        from qdrant_client.models import (
            Filter, FieldCondition, MatchValue, Range,
        )

        records, _ = self._store._client.scroll(
            collection_name=self._store._collection_name,
            scroll_filter=Filter(
                must=[
                    FieldCondition(
                        key="materia_normalized",
                        match=MatchValue(value=materia),
                    ),
                    FieldCondition(
                        key="content_type",
                        match=MatchValue(value=content_type),
                    ),
                    FieldCondition(
                        key="quality_score",
                        range=Range(gte=min_quality),
                    ),
                ]
            ),
            limit=limit,
            with_payload=True,
            with_vectors=False,
        )

        return [
            SearchResult(
                point_id=r.id,
                score=1.0,   # scroll nao tem score semantico
                text=r.payload.get("text", ""),
                materia=r.payload.get("materia_normalized", "Outros"),
                content_type=r.payload.get("content_type", "teoria"),
                quality_score=r.payload.get("quality_score", 0.0),
                source=r.payload.get("materia_original", ""),
                metadata=r.payload,
            )
            for r in records
        ]
