# iwinner3/migration/phase0_load_qdrant.py

"""
FASE 0 - ETAPA C: Carga dos dados enriquecidos no Qdrant.
Lê os arquivos *_enriched.jsonl e carrega no Qdrant em modo embarcado.

REUTILIZA os embeddings existentes (text-embedding-ada-002, 1536d).
Custo de reprocessamento = ZERO.
"""

import json
import sys
import time
import uuid
from pathlib import Path
from datetime import datetime

from loguru import logger
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn
from rich.table import Table

from qdrant_client import QdrantClient
from qdrant_client.models import (
    VectorParams,
    Distance,
    PointStruct,
    PayloadSchemaType,
    OptimizersConfigDiff,
)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import (
    MIGRATION_EXPORT_DIR,
    QDRANT_DATA_DIR,
    QDRANT_COLLECTION_NAME,
    EMBEDDING_DIMENSIONS,
    MIGRATION_BATCH_SIZE,
    ensure_directories,
)

console = Console()


def create_qdrant_collection(client: QdrantClient, collection_name: str) -> None:
    """
    Cria a coleção no Qdrant com configurações otimizadas.
    Se já existir, pergunta se deve recriar.
    """
    collections = [c.name for c in client.get_collections().collections]
    
    if collection_name in collections:
        console.print(f"[yellow]Coleção '{collection_name}' já existe no Qdrant.[/yellow]")
        response = input("Deseja RECRIAR a coleção? (Todos os dados serão perdidos) [s/N]: ").strip().lower()
        if response == 's':
            client.delete_collection(collection_name)
            console.print(f"[red]Coleção '{collection_name}' deletada.[/red]")
        else:
            console.print("[green]Mantendo coleção existente. Novos documentos serão adicionados.[/green]")
            return
    
    client.create_collection(
        collection_name=collection_name,
        vectors_config=VectorParams(
            size=EMBEDDING_DIMENSIONS,
            distance=Distance.COSINE,
            on_disk=True,  # Otimização para grandes volumes
        ),
        optimizers_config=OptimizersConfigDiff(
            indexing_threshold=20000,  # Indexa após 20k pontos
        ),
    )
    
    # Cria índices de payload para buscas filtradas eficientes
    payload_indices = {
        "materia_normalized": PayloadSchemaType.KEYWORD,
        "concurso": PayloadSchemaType.KEYWORD,
        "content_type": PayloadSchemaType.KEYWORD,
        "content_hash": PayloadSchemaType.KEYWORD,
        "quality_score": PayloadSchemaType.FLOAT,
        "text_length": PayloadSchemaType.INTEGER,
    }
    
    for field_name, schema_type in payload_indices.items():
        client.create_payload_index(
            collection_name=collection_name,
            field_name=field_name,
            field_schema=schema_type,
        )
    
    console.print(f"[green]Coleção '{collection_name}' criada com {len(payload_indices)} índices de payload.[/green]\n")


def load_enriched_files(client: QdrantClient, collection_name: str) -> dict:
    """
    Carrega todos os arquivos *_enriched.jsonl no Qdrant.
    """
    enriched_files = list(MIGRATION_EXPORT_DIR.glob("*_enriched.jsonl"))
    
    if not enriched_files:
        console.print("[bold red]Nenhum arquivo enriquecido encontrado![/bold red]")
        console.print("[yellow]Execute primeiro: python migration/phase0_enrich_metadata.py[/yellow]")
        sys.exit(1)
    
    console.print(f"[green]Arquivos enriquecidos encontrados:[/green] {len(enriched_files)}\n")
    
    stats = {
        "total_loaded": 0,
        "total_errors": 0,
        "total_batches": 0,
        "files": [],
    }
    
    point_id_counter = 0  # Qdrant aceita int como ID
    
    for enriched_file in enriched_files:
        file_stats = {"file": enriched_file.name, "loaded": 0, "errors": 0}
        
        # Conta linhas
        with open(enriched_file, "r", encoding="utf-8") as f:
            total_lines = sum(1 for _ in f)
        
        console.print(f"[bold]Carregando:[/bold] {enriched_file.name} ({total_lines:,} documentos)")
        
        batch = []
        
        with open(enriched_file, "r", encoding="utf-8") as f:
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                BarColumn(),
                TaskProgressColumn(),
                console=console,
            ) as progress:
                task = progress.add_task("Carregando no Qdrant", total=total_lines)
                
                for line in f:
                    try:
                        doc = json.loads(line.strip())
                    except json.JSONDecodeError:
                        file_stats["errors"] += 1
                        progress.advance(task)
                        continue
                    
                    embedding = doc.get("embedding")
                    if not embedding or len(embedding) != EMBEDDING_DIMENSIONS:
                        file_stats["errors"] += 1
                        progress.advance(task)
                        continue
                    
                    # Monta o payload (tudo exceto o embedding)
                    metadata = doc.get("metadata", {})
                    payload = {
                        "text": doc.get("text", ""),
                        **metadata,
                    }
                    
                    # Remove campos que não precisam estar no payload
                    payload.pop("embedding_valid", None)
                    payload.pop("embedding_dimensions", None)
                    
                    # Cria o ponto para o Qdrant
                    point = PointStruct(
                        id=point_id_counter,
                        vector=embedding,
                        payload=payload,
                    )
                    batch.append(point)
                    point_id_counter += 1
                    
                    # Upsert em batches
                    if len(batch) >= MIGRATION_BATCH_SIZE:
                        try:
                            client.upsert(
                                collection_name=collection_name,
                                points=batch,
                            )
                            file_stats["loaded"] += len(batch)
                            stats["total_batches"] += 1
                        except Exception as e:
                            logger.error(f"Erro no upsert batch: {e}")
                            file_stats["errors"] += len(batch)
                        batch = []
                    
                    progress.advance(task)
        
        # Último batch
        if batch:
            try:
                client.upsert(
                    collection_name=collection_name,
                    points=batch,
                )
                file_stats["loaded"] += len(batch)
                stats["total_batches"] += 1
            except Exception as e:
                logger.error(f"Erro no upsert batch final: {e}")
                file_stats["errors"] += len(batch)
        
        stats["total_loaded"] += file_stats["loaded"]
        stats["total_errors"] += file_stats["errors"]
        stats["files"].append(file_stats)
        
        console.print(
            f"  → Carregados: {file_stats['loaded']:,} | "
            f"Erros: {file_stats['errors']:,}\n"
        )
    
    return stats


def run_load() -> dict:
    """
    Executa a carga completa no Qdrant.
    """
    ensure_directories()
    
    console.print("\n[bold blue]═══════════════════════════════════════════════[/bold blue]")
    console.print("[bold blue]  FASE 0 - ETAPA C: Carga no Qdrant[/bold blue]")
    console.print("[bold blue]═══════════════════════════════════════════════[/bold blue]\n")
    
    # Inicializa Qdrant em modo embarcado (local)
    console.print(f"[green]Inicializando Qdrant em:[/green] {QDRANT_DATA_DIR}")
    client = QdrantClient(path=str(QDRANT_DATA_DIR))
    
    # Cria/verifica coleção
    create_qdrant_collection(client, QDRANT_COLLECTION_NAME)
    
    # Carrega dados
    start_time = time.time()
    stats = load_enriched_files(client, QDRANT_COLLECTION_NAME)
    elapsed = time.time() - start_time
    
    # Verifica resultado no Qdrant
    collection_info = client.get_collection(QDRANT_COLLECTION_NAME)
    
    # Relatório Final
    console.print("\n[bold green]═══════════════════════════════════════════════[/bold green]")
    console.print("[bold green]  CARGA NO QDRANT CONCLUÍDA[/bold green]")
    console.print("[bold green]═══════════════════════════════════════════════[/bold green]\n")
    
    console.print(f"[bold]Documentos carregados:[/bold] {stats['total_loaded']:,}")
    console.print(f"[bold]Erros:[/bold] {stats['total_errors']:,}")
    console.print(f"[bold]Batches processados:[/bold] {stats['total_batches']:,}")
    console.print(f"[bold]Tempo:[/bold] {elapsed:.1f}s")
    console.print(f"\n[bold]Verificação no Qdrant:[/bold]")
    console.print(f"  Coleção: {QDRANT_COLLECTION_NAME}")
    console.print(f"  Pontos totais: {collection_info.points_count:,}")
    console.print(f"  Vetores dimensão: {collection_info.config.params.vectors.size}")
    console.print(f"  Distância: {collection_info.config.params.vectors.distance}")
    console.print(f"  Status: {collection_info.status}\n")
    
    # Salva relatório
    report = {
        "load_date": datetime.now().isoformat(),
        "qdrant_path": str(QDRANT_DATA_DIR),
        "collection": QDRANT_COLLECTION_NAME,
        "points_in_qdrant": collection_info.points_count,
        "elapsed_seconds": elapsed,
        **stats,
    }
    
    report_path = MIGRATION_EXPORT_DIR / "load_report.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    
    console.print(f"[bold]Relatório salvo em:[/bold] {report_path}\n")
    
    return report


if __name__ == "__main__":
    run_load()
