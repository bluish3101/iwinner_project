# projeto_winner/core/knowledge/knowledge_ingestion.py
r"""
Knowledge Ingestion — orquestrador principal.

Ações suportadas:
  - ingest(pdf_path)  → processa PDF e indexa no Qdrant
  - update(pdf_path)  → remove pontos antigos e reindexa
  - delete(md_name)   → remove matéria do Qdrant
  - status()          → retorna lista de matérias ingeridas
"""

import logging
import os
from pathlib import Path
from typing import Optional, Callable, Dict, List

from dotenv import load_dotenv
from qdrant_client import QdrantClient

from core.knowledge.pdf_processor import process_pdf, compute_file_hash, RAW_PDF_DIR
from core.knowledge.qdrant_indexer import chunk_markdown, index_documents, delete_by_source
from core.knowledge.ingestion_registry import (
    init_registry,
    get_action,
    upsert_record,
    mark_deleted,
    list_all_records,
    get_record,
)

load_dotenv()
logger = logging.getLogger(__name__)

QDRANT_HOST       = os.getenv("QDRANT_HOST", "127.0.0.1")
QDRANT_PORT       = int(os.getenv("QDRANT_PORT", "6333"))
QDRANT_COLLECTION = os.getenv("QDRANT_COLLECTION_NAME", "knowledge_base")
OPENAI_API_KEY    = os.getenv("OPENAI_API_KEY", "")


class KnowledgeIngestion:
    """Orquestrador de ingestão de conhecimento."""

    def __init__(self):
        init_registry()
        self._client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT)
        logger.info(f"[Ingestion] Conectado ao Qdrant: {QDRANT_HOST}:{QDRANT_PORT} | coleção: {QDRANT_COLLECTION}")

    # --------------------------------------------------------
    # INGESTAR (novo PDF)
    # --------------------------------------------------------
    def ingest(
        self,
        pdf_path: Path,
        progress_callback: Optional[Callable[[str, float], None]] = None,
    ) -> Dict:
        """
        Processa um novo PDF e indexa no Qdrant.

        Lógica:
          - SKIP   → hash idêntico (arquivo não mudou)
          - NEW    → primeira ingestão
          - UPDATE → arquivo mudou (remove antigo, reindexa)
        """
        def _p(etapa: str, pct: float):
            logger.info(f"[Ingestion] {etapa} ({pct:.0%})")
            if progress_callback:
                progress_callback(etapa, pct)

        if not pdf_path.exists():
            return {"success": False, "message": f"Arquivo não encontrado: {pdf_path}"}

        # Hash do PDF para detectar mudanças
        _p("Calculando hash do arquivo...", 0.02)
        file_hash = compute_file_hash(pdf_path)
        source_file = pdf_path.stem + ".md"
        action = get_action(source_file, file_hash)

        if action == "skip":
            msg = f"Sem mudanças detectadas em '{pdf_path.name}'. Ingestão ignorada."
            logger.info(f"[Ingestion] SKIP: {msg}")
            _p(msg, 1.0)
            return {"success": True, "action": "skip", "message": msg}

        # Se UPDATE → remove pontos antigos primeiro
        if action == "update":
            _p(f"Atualizando '{source_file}': removendo pontos antigos...", 0.05)
            removed = delete_by_source(self._client, QDRANT_COLLECTION, source_file)
            logger.info(f"[Ingestion] UPDATE: {removed} pontos removidos para '{source_file}'")

        # ETAPAS 1-8: PDF → .md
        _p("Iniciando processamento do PDF...", 0.08)
        md_path, _ = process_pdf(
            pdf_path=pdf_path,
            openai_api_key=OPENAI_API_KEY,
            progress_callback=lambda etapa, pct: _p(etapa, 0.08 + pct * 0.60),
        )

        if md_path is None:
            return {"success": False, "message": f"Falha ao processar '{pdf_path.name}'"}

        # Chunking
        _p("Chunking do arquivo Markdown...", 0.70)
        documents = chunk_markdown(md_path)

        if not documents:
            return {"success": False, "message": f"Nenhum chunk gerado para '{md_path.name}'"}

        # Indexação no Qdrant
        _p("Indexando no Qdrant...", 0.75)
        point_count = index_documents(
            client=self._client,
            collection=QDRANT_COLLECTION,
            documents=documents,
            file_hash=file_hash,
            openai_api_key=OPENAI_API_KEY,
            progress_callback=lambda etapa, pct: _p(etapa, 0.75 + pct * 0.22),
        )

        # Registra no SQLite
        _p("Registrando no banco de controle...", 0.98)
        upsert_record(
            source_file=source_file,
            file_hash=file_hash,
            point_count=point_count,
            status="active",
        )

        _p("✅ Ingestão concluída!", 1.0)
        return {
            "success":     True,
            "action":      action,
            "source_file": source_file,
            "point_count": point_count,
            "message":     f"'{source_file}' ingerido com sucesso ({point_count} chunks).",
        }

    # --------------------------------------------------------
    # DELETAR matéria
    # --------------------------------------------------------
    def delete(
        self,
        source_file: str,
        progress_callback: Optional[Callable[[str, float], None]] = None,
    ) -> Dict:
        """Remove todos os pontos de uma matéria do Qdrant."""
        def _p(etapa, pct):
            if progress_callback:
                progress_callback(etapa, pct)

        record = get_record(source_file)
        if not record:
            return {"success": False, "message": f"'{source_file}' não encontrado no registro."}

        _p(f"Removendo '{source_file}' do Qdrant...", 0.3)
        removed = delete_by_source(self._client, QDRANT_COLLECTION, source_file)
        mark_deleted(source_file)

        _p("✅ Matéria removida!", 1.0)
        return {
            "success":      True,
            "source_file":  source_file,
            "points_removed": removed,
            "message":      f"'{source_file}' removido ({removed} pontos deletados).",
        }

    # --------------------------------------------------------
    # STATUS
    # --------------------------------------------------------
    def status(self) -> List[Dict]:
        """Retorna todos os registros de ingestão."""
        return list_all_records()

    def get_raw_pdfs(self) -> List[Path]:
        """Lista PDFs disponíveis em data/raw_pdfs/ para ingestão."""
        RAW_PDF_DIR.mkdir(parents=True, exist_ok=True)
        return sorted(RAW_PDF_DIR.rglob("*.pdf"))

