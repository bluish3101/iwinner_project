# projeto_winner/app/config.py
"""
Configurações centralizadas do Projeto Winner.
Todas as constantes, paths e parâmetros ficam aqui.
Nenhum outro módulo deve ter valores hardcoded.
IMPORTANTE: Os paths do projeto antigo (V2_*) são usados APENAS
durante a migração (Fase 0). Após migração bem-sucedida,
podem ser removidos.
"""
import os
from pathlib import Path
from dotenv import load_dotenv
from dataclasses import dataclass
from typing import Optional

load_dotenv()

# ============================================================
# PATHS — PROJETO WINNER (novo)
# ============================================================
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
RAW_PDFS_DIR = DATA_DIR / "raw_pdfs"
PROCESSED_PDFS_DIR = DATA_DIR / "processed_pdfs"
TEXTO_BRUTO_DIR = DATA_DIR / "texto_bruto"
MIGRATION_EXPORT_DIR = DATA_DIR / "migration_export"
SQLITE_DIR = DATA_DIR / "sqlite"
SQLITE_DB_PATH = SQLITE_DIR / "projeto_winner.db"

# ============================================================
# PATHS — PROJETO ANTIGO (v2) — SOMENTE PARA MIGRAÇÃO
# ============================================================
V2_PROJECT_ROOT = Path(
    os.getenv("IWINNER_V2_PATH", r"C:\Users\nilos\Documents\iwinner2.0-v3")
)
V2_DATA_DIR = V2_PROJECT_ROOT / "data"
V2_CHROMA_DB_PATH = V2_DATA_DIR / "chroma_db"
V2_EMBEDDING_CACHE_PATH = V2_DATA_DIR / "embedding_cache.sqlite"
V2_WINNER_DATA_DIR = V2_DATA_DIR / "winner_data"
V2_TEXTO_BRUTO_DIR = V2_DATA_DIR / "texto_bruto"
V2_PROCESSED_PDFS_DIR = V2_DATA_DIR / "processed_pdfs"

# ============================================================
# EMBEDDING
# ============================================================
EMBEDDING_MODEL = "text-embedding-ada-002"
EMBEDDING_DIMENSIONS = 1536

# ============================================================
# QDRANT — SERVIDOR (substituiu o modo local/path)
# ============================================================
QDRANT_HOST = "127.0.0.1"
QDRANT_PORT = 6333
QDRANT_COLLECTION_NAME = "knowledge_base"
QDRANT_DISTANCE_METRIC = "Cosine"

# ============================================================
# RAG THRESHOLDS
# ============================================================
RAG_CONFIDENCE_HIGH = 0.75
RAG_CONFIDENCE_MEDIUM = 0.50

# ============================================================
# LLM PROVIDERS
# ============================================================
@dataclass
class LLMProviderConfig:
    provider: str
    model: str
    api_key_env: str
    role: str
    temperature: float = 0.7
    max_tokens: int = 4096

    @property
    def api_key(self) -> Optional[str]:
        return os.getenv(self.api_key_env)

LLM_PROVIDERS = {
    "primary": LLMProviderConfig(
        provider="openai",
        model="gpt-4o",
        api_key_env="OPENAI_API_KEY",
        role="primary",
        temperature=0.7,
    ),
    "fallback": LLMProviderConfig(
        provider="anthropic",
        model="claude-sonnet-4-20250514",
        api_key_env="ANTHROPIC_API_KEY",
        role="fallback",
        temperature=0.7,
    ),
    "economy": LLMProviderConfig(
        provider="google",
        model="gemini-2.0-flash",
        api_key_env="GOOGLE_API_KEY",
        role="economy",
        temperature=0.7,
    ),
    "topic_generator": LLMProviderConfig(
        provider="anthropic",
        model="claude-sonnet-4-20250514",
        api_key_env="ANTHROPIC_API_KEY",
        role="topic_generator",
        temperature=0.8,
    ),
    "essay_corrector_1": LLMProviderConfig(
        provider="openai",
        model="gpt-4o",
        api_key_env="OPENAI_API_KEY",
        role="essay_corrector_primary",
        temperature=0.3,
    ),
    "essay_corrector_2": LLMProviderConfig(
        provider="google",
        model="gemini-2.0-pro",
        api_key_env="GOOGLE_API_KEY",
        role="essay_corrector_language",
        temperature=0.3,
    ),
    "essay_consolidator": LLMProviderConfig(
        provider="anthropic",
        model="claude-sonnet-4-20250514",
        api_key_env="ANTHROPIC_API_KEY",
        role="essay_consolidator",
        temperature=0.2,
    ),
}

# ============================================================
# MIGRATION
# ============================================================
MIGRATION_BATCH_SIZE = 100
MIGRATION_LOG_INTERVAL = 500

def ensure_directories():
    """Cria todos os diretórios necessários se não existirem."""
    dirs = [
        DATA_DIR, RAW_PDFS_DIR, PROCESSED_PDFS_DIR, TEXTO_BRUTO_DIR,
        MIGRATION_EXPORT_DIR, SQLITE_DIR,
        # QDRANT_DATA_DIR removido — servidor externo gerencia seu próprio storage
    ]
    for d in dirs:
        d.mkdir(parents=True, exist_ok=True)

def validate_v2_paths() -> dict:
    """
    Valida se os paths do projeto antigo existem e estão acessíveis.
    Retorna um dicionário com o status de cada path.
    Usado antes de iniciar a migração.
    """
    checks = {
        "v2_project_root": {
            "path": V2_PROJECT_ROOT,
            "exists": V2_PROJECT_ROOT.exists(),
            "required": True,
        },
        "v2_data_dir": {
            "path": V2_DATA_DIR,
            "exists": V2_DATA_DIR.exists(),
            "required": True,
        },
        "v2_chroma_db": {
            "path": V2_CHROMA_DB_PATH,
            "exists": V2_CHROMA_DB_PATH.exists(),
            "required": True,
            "details": {},
        },
        "v2_chroma_sqlite": {
            "path": V2_CHROMA_DB_PATH / "chroma.sqlite3",
            "exists": (V2_CHROMA_DB_PATH / "chroma.sqlite3").exists(),
            "required": True,
        },
        "v2_embedding_cache": {
            "path": V2_EMBEDDING_CACHE_PATH,
            "exists": V2_EMBEDDING_CACHE_PATH.exists(),
            "required": False,
        },
        "v2_winner_data": {
            "path": V2_WINNER_DATA_DIR,
            "exists": V2_WINNER_DATA_DIR.exists(),
            "required": False,
        },
        "v2_texto_bruto": {
            "path": V2_TEXTO_BRUTO_DIR,
            "exists": V2_TEXTO_BRUTO_DIR.exists(),
            "required": False,
        },
    }

    if V2_CHROMA_DB_PATH.exists():
        uuid_dirs = [
            d for d in V2_CHROMA_DB_PATH.iterdir()
            if d.is_dir() and d.name != "__pycache__"
        ]
        bin_files = []
        pickle_files = []
        for uuid_dir in uuid_dirs:
            bin_files.extend(list(uuid_dir.glob("*.bin")))
            pickle_files.extend(list(uuid_dir.glob("*.pickle")))
        checks["v2_chroma_db"]["details"] = {
            "uuid_directories": [d.name for d in uuid_dirs],
            "bin_files_count": len(bin_files),
            "pickle_files_count": len(pickle_files),
            "total_size_bytes": sum(
                f.stat().st_size for f in bin_files + pickle_files
            ),
        }

    return checks
