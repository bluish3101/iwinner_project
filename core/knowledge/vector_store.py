# projeto_winner/core/knowledge/vector_store.py
r"""
Wrapper para o Qdrant Server com inicializacao em thread daemon.
ESTRATEGIA:
Conexao ao Qdrant Server (127.0.0.1:6333) e instantanea — sem
os ~16 minutos do modo local. A thread daemon e mantida por
compatibilidade com o padrao de inicializacao async do NiceGUI.
"""
import threading
from typing import Optional
from dataclasses import dataclass, field
from loguru import logger


@dataclass
class SearchResult:
    """Resultado de uma busca semantica."""
    point_id: int
    score: float
    text: str
    materia: str
    content_type: str
    quality_score: float
    source: str = ""
    metadata: dict = field(default_factory=dict)

    @property
    def confidence_level(self) -> str:
        if self.score >= 0.75:
            return "high"
        elif self.score >= 0.50:
            return "medium"
        else:
            return "low"


class VectorStore:
    r"""
    Wrapper para o Qdrant Server.
    Conexao instantanea via HTTP (host/port).
    Thread daemon mantida por compatibilidade com on_startup async.

    Uso:
        store = VectorStore()
        store.start_background_init(host, port, collection_name)
        if store.is_ready:
            results = await store.search(...)
    """

    def __init__(self):
        self._client = None
        self._initialized = False
        self._loading = False
        self._error: Optional[str] = None
        self._lock = threading.Lock()
        self._collection_name: str = ""
        self._host: str = ""
        self._port: int = 6333

    # ============================================================
    # INICIALIZACAO EM THREAD DAEMON
    # ============================================================
    def start_background_init(
        self, host: str, port: int, collection_name: str
    ) -> None:
        """
        Dispara a inicializacao do Qdrant em thread daemon.
        Retorna IMEDIATAMENTE — conexao ao servidor e instantanea.
        """
        self._host = host
        self._port = port
        self._collection_name = collection_name
        self._loading = True
        self._initialized = False
        self._error = None

        thread = threading.Thread(
            target=self._init_thread,
            name="qdrant-init",
            daemon=True,
        )
        thread.start()
        logger.info("Thread de inicializacao do Qdrant disparada.")

    def _init_thread(self) -> None:
        """Roda em thread daemon — conecta ao QdrantClient Server."""
        try:
            logger.info(
                f"Qdrant: conectando ao servidor "
                f"http://{self._host}:{self._port} ..."
            )
            from qdrant_client import QdrantClient

            # ✅ MUDANÇA PRINCIPAL: host/port em vez de path=
            client = QdrantClient(host=self._host, port=self._port)
            info = client.get_collection(self._collection_name)

            with self._lock:
                self._client = client
                self._initialized = True
                self._loading = False

            logger.info(
                f"Qdrant pronto: "
                f"{info.points_count:,} documentos"
            )
        except Exception as e:
            with self._lock:
                self._error = str(e)
                self._loading = False
                self._initialized = False
            logger.error(f"Falha ao inicializar Qdrant: {e}")

    # ============================================================
    # INICIALIZACAO ASYNC (compatibilidade com on_startup)
    # ============================================================
    async def initialize(
        self, host: str, port: int, collection_name: str
    ) -> bool:
        """
        Compatibilidade com on_startup async.
        Dispara a thread daemon e retorna True imediatamente.
        """
        self.start_background_init(host, port, collection_name)
        return True

    async def close(self) -> None:
        """Fecha o cliente Qdrant."""
        with self._lock:
            if self._client:
                try:
                    self._client.close()
                except Exception:
                    pass
                self._client = None
                self._initialized = False
        logger.info("VectorStore fechado.")

    # ============================================================
    # STATUS
    # ============================================================
    @property
    def is_ready(self) -> bool:
        return self._initialized and self._client is not None

    @property
    def is_loading(self) -> bool:
        return self._loading

    @property
    def error(self) -> Optional[str]:
        return self._error

    def get_status_text(self) -> tuple[str, str]:
        if self.is_ready:
            return "RAG Pronto", "green"
        elif self.is_loading:
            return "Conectando ao servidor...", "yellow"
        elif self._error:
            return "Erro RAG", "red"
        else:
            return "RAG Offline", "red"

    # ============================================================
    # BUSCA SEMANTICA (em thread, nao bloqueia UI)
    # ============================================================
    async def search(
        self,
        query_vector: list[float],
        limit: int = 5,
        materia: Optional[str] = None,
        content_type: Optional[str] = None,
        min_quality: float = 0.0,
        score_threshold: float = 0.0,
    ) -> list[SearchResult]:
        """Busca semantica — roda em thread para nao bloquear UI."""
        if not self.is_ready:
            logger.warning("VectorStore nao esta pronto.")
            return []
        import asyncio
        try:
            results = await asyncio.to_thread(
                self._search_sync,
                query_vector, limit, materia,
                content_type, min_quality, score_threshold,
            )
            return results
        except Exception as e:
            logger.error(f"Erro na busca: {e}")
            return []

    def _search_sync(
        self,
        query_vector: list[float],
        limit: int,
        materia: Optional[str],
        content_type: Optional[str],
        min_quality: float,
        score_threshold: float,
    ) -> list[SearchResult]:
        """Busca sincrona (roda em thread)."""
        from qdrant_client.models import (
            Filter, FieldCondition, MatchValue, Range,
        )
        conditions = []
        if materia:
            conditions.append(FieldCondition(
                key="materia_normalized",
                match=MatchValue(value=materia),
            ))
        if content_type:
            conditions.append(FieldCondition(
                key="content_type",
                match=MatchValue(value=content_type),
            ))
        if min_quality > 0.0:
            conditions.append(FieldCondition(
                key="quality_score",
                range=Range(gte=min_quality),
            ))

        query_filter = Filter(must=conditions) if conditions else None

        with self._lock:
            client = self._client
            hits = client.search(
                collection_name=self._collection_name,
                query_vector=query_vector,
                query_filter=query_filter,
                limit=limit,
                score_threshold=score_threshold if score_threshold > 0 else None,
            )

        return [
            SearchResult(
                point_id=hit.id,
                score=hit.score,
                text=hit.payload.get("text", ""),
                materia=hit.payload.get("materia_normalized", "Outros"),
                content_type=hit.payload.get("content_type", "teoria"),
                quality_score=hit.payload.get("quality_score", 0.0),
                source=hit.payload.get("materia_original", ""),
                metadata=hit.payload,
            )
            for hit in hits
        ]

    # ============================================================
    # INFORMACOES DA COLECAO
    # ============================================================
    async def get_collection_info(self) -> Optional[dict]:
        if not self.is_ready:
            return None
        import asyncio
        try:
            info = await asyncio.to_thread(
                self._client.get_collection,
                self._collection_name,
            )
            return {
                "points_count": info.points_count,
                "status": str(info.status),
                "collection_name": self._collection_name,
            }
        except Exception as e:
            logger.error(f"Erro ao obter info: {e}")
            return None

    async def get_subjects_count(self) -> dict[str, int]:
        if not self.is_ready:
            return {}
        import asyncio
        try:
            return await asyncio.to_thread(self._count_by_subject_sync)
        except Exception as e:
            logger.error(f"Erro ao contar materias: {e}")
            return {}

    def _count_by_subject_sync(self) -> dict[str, int]:
        from qdrant_client.models import Filter, FieldCondition, MatchValue
        from core.knowledge.subject_normalizer import ALL_SUBJECTS
        counts = {}
        with self._lock:
            client = self._client
            for subject in ALL_SUBJECTS:
                result = client.count(
                    collection_name=self._collection_name,
                    count_filter=Filter(must=[
                        FieldCondition(
                            key="materia_normalized",
                            match=MatchValue(value=subject),
                        )
                    ]),
                    exact=False,
                )
                counts[subject] = result.count
        return counts

    async def scroll_by_subject(
        self,
        materia: str,
        content_type: str = "teoria",
        limit: int = 10,
        min_quality: float = 0.5,
    ) -> list[SearchResult]:
        if not self.is_ready:
            return []
        import asyncio
        try:
            return await asyncio.to_thread(
                self._scroll_by_subject_sync,
                materia, content_type, limit, min_quality,
            )
        except Exception as e:
            logger.error(f"Erro em scroll_by_subject: {e}")
            return []

    def _scroll_by_subject_sync(
        self,
        materia: str,
        content_type: str,
        limit: int,
        min_quality: float,
    ) -> list[SearchResult]:
        from qdrant_client.models import (
            Filter, FieldCondition, MatchValue, Range,
        )
        with self._lock:
            client = self._client
            records, _ = client.scroll(
                collection_name=self._collection_name,
                scroll_filter=Filter(must=[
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
                ]),
                limit=limit,
                with_payload=True,
                with_vectors=False,
            )
        return [
            SearchResult(
                point_id=r.id,
                score=1.0,
                text=r.payload.get("text", ""),
                materia=r.payload.get("materia_normalized", "Outros"),
                content_type=r.payload.get("content_type", "teoria"),
                quality_score=r.payload.get("quality_score", 0.0),
                source=r.payload.get("materia_original", ""),
                metadata=r.payload,
            )
            for r in records
        ]
