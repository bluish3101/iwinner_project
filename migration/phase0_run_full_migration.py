# projeto_winner/migration/phase0_run_full_migration.py

r"""
FASE 0 - MIGRACAO COMPLETA
Executa todas as etapas em sequencia:
  A. Verificacao pre-voo + Extracao do ChromaDB
  B. Enriquecimento de metadados
  C. Carga no Qdrant
  D. Validacao

PATHS DO PROJETO ANTIGO (definidos em app/config.py):
  ChromaDB: C:\Users\nilos\Documents\iwinner2.0-v3\data\chroma_db\
  Embedding Cache: C:\Users\nilos\Documents\iwinner2.0-v3\data\embedding_cache.sqlite
  Winner Data: C:\Users\nilos\Documents\iwinner2.0-v3\data\winner_data\

Pode ser executado com:
  python migration/phase0_run_full_migration.py

Ou etapa por etapa:
  python migration/phase0_extract_chromadb.py
  python migration/phase0_enrich_metadata.py
  python migration/phase0_load_qdrant.py
  python migration/phase0_validate.py
"""

import sys
import time
from pathlib import Path
from datetime import datetime

from rich.console import Console
from rich.panel import Panel

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import (
    V2_CHROMA_DB_PATH,
    V2_EMBEDDING_CACHE_PATH,
    V2_WINNER_DATA_DIR,
    QDRANT_DATA_DIR,
    MIGRATION_EXPORT_DIR,
)

console = Console()


def main():
    console.print(Panel(
        "[bold]Projeto Winner - Migracao Completa (Fase 0)[/bold]\n\n"
        "Este script executara as 4 etapas da migracao:\n"
        "  A. Verificacao pre-voo + Extracao do ChromaDB\n"
        "  B. Enriquecimento de metadados (normalizacao, deduplicacao)\n"
        "  C. Carga no Qdrant (embeddings reutilizados, custo zero)\n"
        "  D. Validacao (testes de integridade)\n\n"
        f"[bold cyan]Fontes dos dados:[/bold cyan]\n"
        f"  ChromaDB:        {V2_CHROMA_DB_PATH}\n"
        f"  Embedding Cache: {V2_EMBEDDING_CACHE_PATH}\n"
        f"  Winner Data:     {V2_WINNER_DATA_DIR}\n\n"
        f"[bold cyan]Destino:[/bold cyan]\n"
        f"  Qdrant:          {QDRANT_DATA_DIR}\n"
        f"  Exportacao:      {MIGRATION_EXPORT_DIR}\n\n"
        "Os dados originais NAO serao modificados ou deletados.\n"
        "Esta eh uma operacao somente-leitura sobre o ChromaDB.",
        title="Migracao ChromaDB -> Qdrant",
        style="bold blue",
    ))

    response = input(
        "\nDeseja iniciar a migracao completa? [s/N]: "
    ).strip().lower()
    if response != 's':
        console.print("[yellow]Migracao cancelada pelo usuario.[/yellow]")
        return

    total_start = time.time()

    # --- ETAPA A: Extracao ---
    console.print("\n\n")
    from migration.phase0_extract_chromadb import run_extraction
    extraction_stats = run_extraction()

    # Verifica se extraiu algo
    total_extracted = sum(s["extracted"] for s in extraction_stats)
    if total_extracted == 0:
        console.print(Panel(
            "[bold red]Nenhum documento foi extraido![/bold red]\n\n"
            "Possiveis causas:\n"
            "  1. ChromaDB vazio ou corrompido\n"
            "  2. Path incorreto no .env\n"
            "  3. Versao incompativel do chromadb\n\n"
            "Migracao interrompida.",
            title="Extracao Vazia",
            style="red",
        ))
        return

    # --- ETAPA B: Enriquecimento ---
    console.print("\n\n")
    from migration.phase0_enrich_metadata import run_enrichment
    enrichment_stats = run_enrichment()

    # --- ETAPA C: Carga no Qdrant ---
    console.print("\n\n")
    from migration.phase0_load_qdrant import run_load
    load_stats = run_load()

    # --- ETAPA D: Validacao ---
    console.print("\n\n")
    from migration.phase0_validate import run_validation
    run_validation()

    # --- RESUMO FINAL ---
    total_elapsed = time.time() - total_start
    minutes = total_elapsed / 60

    console.print("\n")
    console.print(Panel(
        f"[bold green]MIGRACAO COMPLETA![/bold green]\n\n"
        f"Tempo total: {total_elapsed:.1f}s ({minutes:.1f} minutos)\n\n"
        f"Documentos extraidos do ChromaDB: {total_extracted:,}\n"
        f"Documentos carregados no Qdrant:  {load_stats.get('total_loaded', 'N/A'):,}\n\n"
        f"[bold]Proximos passos:[/bold]\n"
        f"  1. Verifique os relatorios em: {MIGRATION_EXPORT_DIR}\n"
        f"  2. Se validacao OK -> Prossiga para Fase 1\n"
        f"  3. Dados originais preservados em: {V2_CHROMA_DB_PATH}\n\n"
        f"Os dados de estudo foram preservados com sucesso!",
        title="Migracao Concluida - Projeto Winner",
        style="bold green",
    ))


if __name__ == "__main__":
    main()
