# projeto_winner/core/knowledge/ingestion_registry.py
r"""
Registro de ingestão — controla quais arquivos já foram ingeridos,
seus hashes e timestamps, usando SQLite.

Tabela: ingestion_registry
  - source_file   TEXT PRIMARY KEY  (nome do .md, ex: "Ortografia.md")
  - file_hash     TEXT              (SHA-256 do PDF original)
  - ingested_at   TEXT              (ISO 8601)
  - point_count   INTEGER           (nº de chunks no Qdrant)
  - status        TEXT              (active | deleted)
"""

import sqlite3
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Dict, List

logger = logging.getLogger(__name__)

REGISTRY_DB = Path("data/sqlite/ingestion_registry.db")


def _get_conn() -> sqlite3.Connection:
    REGISTRY_DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(REGISTRY_DB))
    conn.row_factory = sqlite3.Row
    return conn


def init_registry():
    """Cria a tabela se não existir."""
    with _get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS ingestion_registry (
                source_file  TEXT PRIMARY KEY,
                file_hash    TEXT NOT NULL,
                ingested_at  TEXT NOT NULL,
                point_count  INTEGER DEFAULT 0,
                status       TEXT DEFAULT 'active'
            )
        """)
        conn.commit()
    logger.info("[Registry] Tabela ingestion_registry verificada/criada.")


def get_record(source_file: str) -> Optional[Dict]:
    """Retorna o registro de um arquivo ou None se não existe."""
    with _get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM ingestion_registry WHERE source_file = ?",
            (source_file,)
        ).fetchone()
    return dict(row) if row else None


def upsert_record(
    source_file: str,
    file_hash: str,
    point_count: int,
    status: str = "active",
):
    """Insere ou atualiza o registro de um arquivo."""
    ingested_at = datetime.now(timezone.utc).isoformat()
    with _get_conn() as conn:
        conn.execute("""
            INSERT INTO ingestion_registry (source_file, file_hash, ingested_at, point_count, status)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(source_file) DO UPDATE SET
                file_hash   = excluded.file_hash,
                ingested_at = excluded.ingested_at,
                point_count = excluded.point_count,
                status      = excluded.status
        """, (source_file, file_hash, ingested_at, point_count, status))
        conn.commit()
    logger.info(f"[Registry] Upsert: {source_file} | hash={file_hash[:8]}... | pontos={point_count} | status={status}")


def mark_deleted(source_file: str):
    """Marca um arquivo como deletado no registro."""
    with _get_conn() as conn:
        conn.execute(
            "UPDATE ingestion_registry SET status = 'deleted' WHERE source_file = ?",
            (source_file,)
        )
        conn.commit()
    logger.info(f"[Registry] Marcado como deletado: {source_file}")


def list_all_records() -> List[Dict]:
    """Lista todos os registros."""
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM ingestion_registry ORDER BY ingested_at DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def get_action(source_file: str, new_hash: str) -> str:
    """
    Determina a ação necessária para um arquivo:
      'new'      → nunca foi ingerido
      'update'   → hash diferente (arquivo mudou)
      'skip'     → hash igual (sem mudança)
    """
    record = get_record(source_file)
    if record is None:
        return "new"
    if record["file_hash"] != new_hash:
        return "update"
    return "skip"
