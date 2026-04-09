# projeto_winner/core/knowledge/qdrant_indexer.py
r"""
Qdrant Indexer — chunka arquivos .md e indexa no Qdrant.

Responsabilidades:
  - Chunking híbrido: MarkdownHeader + RecursiveCharacter
  - Normalização de matéria via subject_normalizer
  - Gravação no Qdrant com payload completo
  - Deleção por source_file (para UPDATE e DELETE)
"""

import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Dict, Optional

from langchain_text_splitters import (
    MarkdownHeaderTextSplitter,
    RecursiveCharacterTextSplitter,
)
from langchain_core.documents import Document
from openai import OpenAI
from qdrant_client import QdrantClient
from qdrant_client.http.models import (
    Filter,
    FieldCondition,
    MatchValue,
    PointStruct,
)

from core.knowledge.subject_normalizer import normalize_subject

logger = logging.getLogger(__name__)

CHUNK_SIZE    = 1000
CHUNK_OVERLAP = 200
BATCH_SIZE    = 500
EMBEDDING_MODEL = "text-embedding-ada-002"
EMBEDDING_DIM   = 1536


# ============================================================
# CHUNKING
# ============================================================

def chunk_markdown(file_path: Path) -> List[Document]:
    """
    Chunking híbrido:
      1. Divide por cabeçalhos Markdown (#, ##, ###)
      2. Divide recursivamente blocos grandes
    """
    content = file_path.read_text(encoding="utf-8")

    headers_to_split = [
        ("#",   "header1"),
        ("##",  "header2"),
        ("###", "header3"),
    ]
    md_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=headers_to_split,
        strip_headers=False,
    )
    md_splits = md_splitter.split_text(content)

    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        length_function=len,
    )

    final_docs = []
    for doc in md_splits:
        splits = text_splitter.split_documents([doc])
        for split in splits:
            split.metadata["source"] = file_path.name
        final_docs.extend(splits)

    logger.info(f"[Indexer] '{file_path.name}' → {len(final_docs)} chunks")
    return final_docs


# ============================================================
# EMBEDDINGS
# ============================================================

def embed_texts(texts: List[str], api_key: str) -> List[List[float]]:
    """Gera embeddings via OpenAI text-embedding-ada-002."""
    client = OpenAI(api_key=api_key)
    # OpenAI aceita até 2048 inputs por chamada; usamos lotes de 500
    all_embeddings = []
    for i in range(0, len(texts), BATCH_SIZE):
        batch = texts[i: i + BATCH_SIZE]
        response = client.embeddings.create(
            model=EMBEDDING_MODEL,
            input=batch,
        )
        all_embeddings.extend([e.embedding for e in response.data])
    return all_embeddings


# ============================================================
# OPERAÇÕES QDRANT
# ============================================================

def delete_by_source(client: QdrantClient, collection: str, source_file: str) -> int:
    """
    Remove todos os pontos de um arquivo do Qdrant.
    Retorna o número de pontos removidos.
    """
    # Conta antes
    count_before = client.count(
        collection_name=collection,
        count_filter=Filter(
            must=[FieldCondition(
                key="source_file",
                match=MatchValue(value=source_file),
            )]
        )
    ).count

    if count_before == 0:
        logger.info(f"[Indexer] Nenhum ponto encontrado para '{source_file}'")
        return 0

    client.delete(
        collection_name=collection,
        points_selector=Filter(
            must=[FieldCondition(
                key="source_file",
                match=MatchValue(value=source_file),
            )]
        ),
    )
    logger.info(f"[Indexer] {count_before} pontos removidos para '{source_file}'")
    return count_before


def index_documents(
    client: QdrantClient,
    collection: str,
    documents: List[Document],
    file_hash: str,
    openai_api_key: str,
    progress_callback=None,
) -> int:
    """
    Indexa os chunks no Qdrant.
    Retorna o número de pontos inseridos.
    """
    if not documents:
        return 0

    total = len(documents)
    texts = [doc.page_content for doc in documents]

    # Gera embeddings em lotes
    logger.info(f"[Indexer] Gerando embeddings para {total} chunks...")
    embeddings = embed_texts(texts, openai_api_key)

    # Monta PointStructs
    points = []
    ingested_at = datetime.now(timezone.utc).isoformat()

    for i, (doc, vector) in enumerate(zip(documents, embeddings)):
        meta = doc.metadata
        source_file = meta.get("source", "desconhecido")
        materia_normalized = normalize_subject(source_file)

        payload = {
            "text":               doc.page_content,
            "materia_original":   source_file,
            "materia_normalized": materia_normalized,
            "source_file":        source_file,
            "file_hash":          file_hash,
            "chunk_index":        i,
            "total_chunks":       total,
            "ingested_at":        ingested_at,
            "header1":            meta.get("header1", ""),
            "header2":            meta.get("header2", ""),
            "header3":            meta.get("header3", ""),
        }

        points.append(PointStruct(
            id=str(uuid.uuid4()),
            vector=vector,
            payload=payload,
        ))

    # Grava em lotes
    inserted = 0
    total_batches = (len(points) + BATCH_SIZE - 1) // BATCH_SIZE

    for b, i in enumerate(range(0, len(points), BATCH_SIZE), 1):
        batch = points[i: i + BATCH_SIZE]
        client.upsert(collection_name=collection, points=batch)
        inserted += len(batch)
        pct = inserted / total
        logger.info(f"[Indexer] Lote {b}/{total_batches} inserido ({inserted}/{total} pontos)")
        if progress_callback:
            progress_callback(f"Indexando lote {b}/{total_batches}...", pct)

    # Limpa cache do normalizer após ingestão
    normalize_subject.cache_clear()
    logger.info(f"[Indexer] cache_clear() executado. Total indexado: {inserted} pontos")
    return inserted
