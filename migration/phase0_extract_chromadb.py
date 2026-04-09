# projeto_winner/migration/phase0_extract_chromadb.py

r"""
FASE 0 - ETAPA A: Extracao completa do ChromaDB.

Estrutura esperada do ChromaDB antigo:
  C:\Users\nilos\Documents\iwinner2.0-v3\data\chroma_db\
  +-- chroma.sqlite3
  +-- 2c79d6a9-92dc-4e59-9cd2-51a1ea37e732\
      +-- *.bin (4 arquivos)
      +-- *.pickle (1 arquivo)

IMPORTANTE: Este script NAO modifica o ChromaDB original.
"""

import json
import sys
import time
import numpy as np
from pathlib import Path
from datetime import datetime
from typing import Optional

from loguru import logger
from rich.console import Console
from rich.progress import (
    Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn
)
from rich.table import Table
from rich.panel import Panel

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import (
    V2_CHROMA_DB_PATH,
    V2_EMBEDDING_CACHE_PATH,
    V2_DATA_DIR,
    MIGRATION_EXPORT_DIR,
    MIGRATION_BATCH_SIZE,
    ensure_directories,
    validate_v2_paths,
)

console = Console()


def is_valid_text(text) -> bool:
    """Verifica se o texto eh valido (nao None, nao vazio)."""
    if text is None:
        return False
    if isinstance(text, str):
        return len(text.strip()) > 0
    return False


def is_valid_embedding(embedding) -> bool:
    """
    Verifica se o embedding eh valido.
    ChromaDB pode retornar numpy.ndarray ou lista Python.
    NAO usar 'if embedding' diretamente com numpy arrays.
    """
    if embedding is None:
        return False
    if isinstance(embedding, np.ndarray):
        return embedding.size > 0
    if isinstance(embedding, list):
        return len(embedding) > 0
    return False


def embedding_to_list(embedding) -> list:
    """
    Converte embedding para lista Python pura.
    Necessario para serializacao JSON (numpy arrays nao sao serializaveis).
    """
    if isinstance(embedding, np.ndarray):
        return embedding.tolist()
    if isinstance(embedding, list):
        return embedding
    return []


def run_preflight_checks() -> bool:
    """
    Verificacao pre-voo: confirma que todos os arquivos necessarios existem.
    """
    console.print("[bold]Executando verificacao pre-voo dos caminhos...[/bold]\n")

    checks = validate_v2_paths()

    table = Table(title="Verificacao de Caminhos do Projeto v2")
    table.add_column("Item", style="cyan")
    table.add_column("Caminho", style="dim")
    table.add_column("Existe?", justify="center")
    table.add_column("Obrigatorio?", justify="center")

    all_required_ok = True

    for name, info in checks.items():
        exists_icon = "[green]OK[/green]" if info["exists"] else "[red]FALTA[/red]"
        required_icon = "[red]SIM[/red]" if info["required"] else "[dim]nao[/dim]"

        if info["required"] and not info["exists"]:
            all_required_ok = False

        table.add_row(name, str(info["path"]), exists_icon, required_icon)

    console.print(table)

    chroma_details = checks.get("v2_chroma_db", {}).get("details", {})
    if chroma_details:
        console.print("\n[bold]Detalhes do ChromaDB:[/bold]")
        console.print(f"  Diretorios UUID: {chroma_details.get('uuid_directories', [])}")
        console.print(f"  Arquivos .bin: {chroma_details.get('bin_files_count', 0)}")
        console.print(f"  Arquivos .pickle: {chroma_details.get('pickle_files_count', 0)}")
        total_bytes = chroma_details.get("total_size_bytes", 0)
        total_gb = total_bytes / (1024 ** 3)
        console.print(f"  Tamanho total: {total_gb:.2f} GB")

    if checks["v2_embedding_cache"]["exists"]:
        cache_size = V2_EMBEDDING_CACHE_PATH.stat().st_size / (1024 ** 3)
        console.print(f"\n[bold]Embedding Cache:[/bold]")
        console.print(f"  Arquivo: {V2_EMBEDDING_CACHE_PATH}")
        console.print(f"  Tamanho: {cache_size:.2f} GB")

    console.print()

    if not all_required_ok:
        console.print(Panel(
            "[bold red]FALHA NA VERIFICACAO PRE-VOO[/bold red]\n\n"
            "Um ou mais caminhos obrigatorios nao foram encontrados.\n"
            "Verifique o arquivo .env (IWINNER_V2_PATH)",
            title="Pre-voo Falhou",
            style="red",
        ))
        return False

    console.print(Panel(
        "[bold green]Todos os caminhos obrigatorios verificados![/bold green]\n"
        "A extracao pode prosseguir com seguranca.",
        title="Pre-voo OK",
        style="green",
    ))
    return True


def discover_chromadb_collections(chroma_path: Path) -> list:
    """Descobre todas as colecoes existentes no ChromaDB."""
    try:
        import chromadb

        console.print(f"[dim]Conectando ao ChromaDB em: {chroma_path}[/dim]")
        client = chromadb.PersistentClient(path=str(chroma_path))
        collections = client.list_collections()

        collection_info = []
        for col in collections:
            count = col.count()

            sample_metadata_keys = set()
            try:
                sample = col.get(limit=5, include=["metadatas"])
                if sample["metadatas"]:
                    for meta in sample["metadatas"]:
                        if meta:
                            sample_metadata_keys.update(meta.keys())
            except Exception:
                pass

            collection_info.append({
                "name": col.name,
                "count": count,
                "metadata_keys": sorted(list(sample_metadata_keys)),
            })
            logger.info(
                f"Colecao: '{col.name}' | "
                f"Docs: {count} | "
                f"Metadados: {sample_metadata_keys}"
            )

        return collection_info

    except Exception as e:
        logger.error(f"Erro ao acessar ChromaDB: {e}")
        console.print(f"\n[bold red]Erro ao acessar ChromaDB:[/bold red] {e}")
        console.print(
            "\n[yellow]Dicas de diagnostico:[/yellow]\n"
            f"  1. Verifique se existe chroma.sqlite3 em: {chroma_path}\n"
            f"  2. Verifique subpastas UUID em: {chroma_path}\n"
            "  3. Feche qualquer aplicacao que possa estar usando o ChromaDB\n"
            "  4. Verifique a versao do chromadb: pip show chromadb\n"
        )
        raise


def extract_collection(
    chroma_path: Path,
    collection_name: str,
    output_dir: Path,
    batch_size: int = MIGRATION_BATCH_SIZE,
) -> dict:
    """
    Extrai todos os documentos de uma colecao do ChromaDB.
    
    IMPORTANTE: O ChromaDB retorna embeddings como numpy.ndarray.
    Nao se pode usar 'if embedding' diretamente com numpy arrays,
    pois isso gera o erro:
      'The truth value of an array with more than one element is ambiguous'
    
    Solucao: usar funcoes auxiliares is_valid_embedding() e embedding_to_list().
    """
    import chromadb

    client = chromadb.PersistentClient(path=str(chroma_path))
    collection = client.get_collection(name=collection_name)
    total_docs = collection.count()

    if total_docs == 0:
        logger.warning(f"Colecao '{collection_name}' esta vazia. Pulando.")
        return {
            "collection": collection_name,
            "total": 0, "extracted": 0,
            "errors": 0, "skipped_no_text": 0, "skipped_no_embedding": 0,
            "embedding_dimensions": None, "metadata_keys_found": [],
        }

    output_file = output_dir / f"{collection_name}.jsonl"
    stats_file = output_dir / f"{collection_name}_stats.json"

    stats = {
        "collection": collection_name,
        "total": total_docs,
        "extracted": 0,
        "errors": 0,
        "skipped_no_text": 0,
        "skipped_no_embedding": 0,
        "embedding_dimensions": None,
        "metadata_keys_found": set(),
        "started_at": datetime.now().isoformat(),
        "finished_at": None,
    }

    logger.info(
        f"Extraindo '{collection_name}': {total_docs} docs -> {output_file}"
    )

    with open(output_file, "w", encoding="utf-8") as f:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
            console=console,
        ) as progress:
            task = progress.add_task(
                f"Extraindo '{collection_name}'", total=total_docs
            )

            offset = 0
            while offset < total_docs:
                try:
                    batch = collection.get(
                        include=["documents", "embeddings", "metadatas"],
                        limit=batch_size,
                        offset=offset,
                    )

                    batch_ids = batch["ids"]
                    if not batch_ids:
                        break

                    # Os campos podem ser None (colecao sem embeddings)
                    # ou listas/arrays de tamanho igual a batch_ids
                    batch_documents = batch.get("documents") or []
                    batch_embeddings = batch.get("embeddings")
                    batch_metadatas = batch.get("metadatas") or []

                    # ChromaDB retorna embeddings como numpy array 2D ou None
                    # Se for numpy array, cada batch_embeddings[i] eh um array 1D
                    # Se for None, nao ha embeddings na colecao

                    # Verifica se temos embeddings no batch
                    has_embeddings = batch_embeddings is not None
                    if has_embeddings and isinstance(batch_embeddings, np.ndarray):
                        has_embeddings = batch_embeddings.size > 0
                    elif has_embeddings and isinstance(batch_embeddings, list):
                        has_embeddings = len(batch_embeddings) > 0

                    for i, doc_id in enumerate(batch_ids):
                        # --- Texto ---
                        text = None
                        if i < len(batch_documents):
                            text = batch_documents[i]

                        if not is_valid_text(text):
                            stats["skipped_no_text"] += 1
                            progress.advance(task)
                            continue

                        # --- Embedding ---
                        embedding = None
                        if has_embeddings:
                            try:
                                raw_embedding = batch_embeddings[i]
                                if is_valid_embedding(raw_embedding):
                                    embedding = embedding_to_list(raw_embedding)
                            except (IndexError, TypeError):
                                pass

                        if embedding is None:
                            stats["skipped_no_embedding"] += 1
                            progress.advance(task)
                            continue

                        # Captura dimensao (apenas uma vez)
                        if stats["embedding_dimensions"] is None:
                            stats["embedding_dimensions"] = len(embedding)

                        # --- Metadados ---
                        metadata = {}
                        if i < len(batch_metadatas):
                            raw_meta = batch_metadatas[i]
                            if raw_meta is not None:
                                metadata = dict(raw_meta)
                        stats["metadata_keys_found"].update(metadata.keys())

                        # --- Monta documento para exportacao ---
                        export_doc = {
                            "id": doc_id,
                            "text": text,
                            "embedding": embedding,
                            "metadata": metadata,
                            "source_collection": collection_name,
                            "extraction_timestamp": datetime.now().isoformat(),
                        }

                        f.write(
                            json.dumps(export_doc, ensure_ascii=False) + "\n"
                        )
                        stats["extracted"] += 1
                        progress.advance(task)

                    offset += batch_size

                except KeyboardInterrupt:
                    console.print(
                        "\n[bold yellow]Interrupcao pelo usuario (Ctrl+C).[/bold yellow]"
                    )
                    console.print(
                        f"[yellow]Documentos extraidos ate agora: "
                        f"{stats['extracted']:,}[/yellow]"
                    )
                    stats["finished_at"] = datetime.now().isoformat()
                    stats["metadata_keys_found"] = sorted(
                        list(stats["metadata_keys_found"])
                    )
                    with open(stats_file, "w", encoding="utf-8") as sf:
                        json.dump(stats, sf, indent=2, ensure_ascii=False)
                    raise

                except Exception as e:
                    logger.error(f"Erro no batch offset={offset}: {e}")
                    stats["errors"] += 1
                    offset += batch_size

    stats["finished_at"] = datetime.now().isoformat()
    stats["metadata_keys_found"] = sorted(list(stats["metadata_keys_found"]))

    with open(stats_file, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2, ensure_ascii=False)

    return stats


def run_extraction() -> list:
    """Executa a extracao completa de TODAS as colecoes do ChromaDB."""
    ensure_directories()

    console.print(
        "\n[bold blue]=====================================================[/bold blue]"
    )
    console.print(
        "[bold blue]  FASE 0 - ETAPA A: Extracao do ChromaDB[/bold blue]"
    )
    console.print(
        "[bold blue]=====================================================[/bold blue]\n"
    )

    if not run_preflight_checks():
        sys.exit(1)

    console.print(f"[green]Fonte:[/green] {V2_CHROMA_DB_PATH}")
    console.print(f"[green]Destino:[/green] {MIGRATION_EXPORT_DIR}\n")

    console.print("[bold]Descobrindo colecoes no ChromaDB...[/bold]\n")
    collections = discover_chromadb_collections(V2_CHROMA_DB_PATH)

    if not collections:
        console.print(
            "[bold red]Nenhuma colecao encontrada no ChromaDB![/bold red]"
        )
        sys.exit(1)

    # Tabela de colecoes
    table = Table(title="Colecoes Encontradas no ChromaDB")
    table.add_column("Colecao", style="cyan")
    table.add_column("Documentos", style="green", justify="right")
    table.add_column("Chaves de Metadados", style="dim")

    total_global = 0
    for col in collections:
        table.add_row(
            col["name"],
            f"{col['count']:,}",
            ", ".join(col["metadata_keys"][:5]) + (
                "..." if len(col["metadata_keys"]) > 5 else ""
            ),
        )
        total_global += col["count"]

    table.add_row("[bold]TOTAL[/bold]", f"[bold]{total_global:,}[/bold]", "")
    console.print(table)
    console.print()

    # Extrai cada colecao
    all_stats = []
    start_time = time.time()

    for col_info in collections:
        if col_info["count"] == 0:
            console.print(
                f"[dim]Pulando colecao vazia: '{col_info['name']}'[/dim]"
            )
            all_stats.append({
                "collection": col_info["name"],
                "total": 0, "extracted": 0, "errors": 0,
                "skipped_no_text": 0, "skipped_no_embedding": 0,
                "embedding_dimensions": None, "metadata_keys_found": [],
            })
            continue

        stats = extract_collection(
            chroma_path=V2_CHROMA_DB_PATH,
            collection_name=col_info["name"],
            output_dir=MIGRATION_EXPORT_DIR,
        )
        all_stats.append(stats)

    elapsed = time.time() - start_time

    # Relatorio final
    console.print(
        "\n[bold green]=====================================================[/bold green]"
    )
    console.print(
        "[bold green]  EXTRACAO CONCLUIDA[/bold green]"
    )
    console.print(
        "[bold green]=====================================================[/bold green]\n"
    )

    report_table = Table(title="Relatorio de Extracao")
    report_table.add_column("Colecao", style="cyan")
    report_table.add_column("Total", justify="right")
    report_table.add_column("Extraidos", style="green", justify="right")
    report_table.add_column("Sem Texto", style="yellow", justify="right")
    report_table.add_column("Sem Embed", style="yellow", justify="right")
    report_table.add_column("Erros", style="red", justify="right")
    report_table.add_column("Dim.", justify="right")
    report_table.add_column("Metadados", style="dim")

    total_extracted = 0
    for s in all_stats:
        meta_keys = s.get("metadata_keys_found", [])
        if isinstance(meta_keys, set):
            meta_keys = sorted(list(meta_keys))
        report_table.add_row(
            s["collection"],
            f"{s['total']:,}",
            f"{s['extracted']:,}",
            f"{s['skipped_no_text']:,}",
            f"{s['skipped_no_embedding']:,}",
            f"{s['errors']:,}",
            str(s.get("embedding_dimensions", "N/A")),
            ", ".join(meta_keys[:3]),
        )
        total_extracted += s["extracted"]

    console.print(report_table)
    console.print(f"\n[bold]Total extraido:[/bold] {total_extracted:,} documentos")
    console.print(f"[bold]Tempo total:[/bold] {elapsed:.1f}s")
    console.print(f"[bold]Exportado para:[/bold] {MIGRATION_EXPORT_DIR}")

    if V2_EMBEDDING_CACHE_PATH.exists():
        cache_size_gb = V2_EMBEDDING_CACHE_PATH.stat().st_size / (1024**3)
        console.print(
            f"\n[bold yellow]Nota sobre embedding_cache.sqlite "
            f"({cache_size_gb:.1f}GB):[/bold yellow]"
        )
        console.print(
            "  Os embeddings ja foram extraidos diretamente do ChromaDB.\n"
            "  O cache NAO precisa ser processado separadamente."
        )

    console.print()

    # Salva relatorio geral
    general_report = {
        "extraction_date": datetime.now().isoformat(),
        "source_chromadb": str(V2_CHROMA_DB_PATH),
        "destination": str(MIGRATION_EXPORT_DIR),
        "total_extracted": total_extracted,
        "elapsed_seconds": elapsed,
        "collections": all_stats,
    }

    report_path = MIGRATION_EXPORT_DIR / "extraction_report.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(general_report, f, indent=2, ensure_ascii=False)

    console.print(f"[bold]Relatorio salvo em:[/bold] {report_path}\n")

    return all_stats


if __name__ == "__main__":
    run_extraction()
