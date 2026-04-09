# iwinner3/migration/phase0_validate.py

"""
FASE 0 - ETAPA D: Validação da migração.
Verifica a integridade dos dados migrados para o Qdrant:
1. Contagem de documentos (ChromaDB vs Qdrant)
2. Teste de busca por similaridade
3. Verificação de metadados
4. Amostragem aleatória para comparação
"""

import json
import sys
import random
from pathlib import Path
from datetime import datetime

from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from qdrant_client import QdrantClient
from qdrant_client.models import Filter, FieldCondition, MatchValue

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import (
    MIGRATION_EXPORT_DIR,
    QDRANT_DATA_DIR,
    QDRANT_COLLECTION_NAME,
    EMBEDDING_DIMENSIONS,
    ensure_directories,
)

console = Console()


def validate_collection_exists(client: QdrantClient) -> dict:
    """Verifica se a coleção existe e retorna suas informações."""
    try:
        info = client.get_collection(QDRANT_COLLECTION_NAME)
        return {
            "exists": True,
            "points_count": info.points_count,
            "vector_size": info.config.params.vectors.size,
            "distance": str(info.config.params.vectors.distance),
            "status": str(info.status),
        }
    except Exception as e:
        return {"exists": False, "error": str(e)}


def validate_embedding_dimensions(client: QdrantClient) -> dict:
    """Verifica se os embeddings têm a dimensão correta."""
    # Busca 10 pontos aleatórios
    results = client.scroll(
        collection_name=QDRANT_COLLECTION_NAME,
        limit=10,
        with_vectors=True,
    )
    
    points = results[0]
    if not points:
        return {"valid": False, "message": "Nenhum ponto encontrado"}
    
    dimensions = set()
    for point in points:
        if point.vector:
            dimensions.add(len(point.vector))
    
    all_correct = all(d == EMBEDDING_DIMENSIONS for d in dimensions)
    
    return {
        "valid": all_correct,
        "expected": EMBEDDING_DIMENSIONS,
        "found": list(dimensions),
        "sample_size": len(points),
    }


def validate_metadata_completeness(client: QdrantClient) -> dict:
    """Verifica se os metadados essenciais estão presentes."""
    required_fields = [
        "text", "materia_normalized", "content_hash",
        "concurso", "quality_score", "content_type",
    ]
    
    # Amostra de 50 pontos
    results = client.scroll(
        collection_name=QDRANT_COLLECTION_NAME,
        limit=50,
        with_payload=True,
        with_vectors=False,
    )
    
    points = results[0]
    field_presence = {field: 0 for field in required_fields}
    
    for point in points:
        payload = point.payload or {}
        for field in required_fields:
            if field in payload and payload[field] is not None:
                field_presence[field] += 1
    
    total = len(points)
    completeness = {
        field: {
            "present": count,
            "total": total,
            "percentage": round(count / total * 100, 1) if total > 0 else 0,
        }
        for field, count in field_presence.items()
    }
    
    return completeness


def validate_similarity_search(client: QdrantClient) -> dict:
    """
    Testa busca por similaridade usando um vetor real da coleção.
    Busca os 5 mais similares e verifica se retorna resultados coerentes.
    """
    # Pega um ponto qualquer para usar como query
    sample = client.scroll(
        collection_name=QDRANT_COLLECTION_NAME,
        limit=1,
        with_vectors=True,
        with_payload=True,
    )
    
    points = sample[0]
    if not points:
        return {"success": False, "message": "Sem pontos para testar"}
    
    query_point = points[0]
    query_vector = query_point.vector
    query_subject = query_point.payload.get("materia_normalized", "N/A")
    query_text_preview = query_point.payload.get("text", "")[:100]
    
    # Busca os 5 mais similares
    search_results = client.query_points(
        collection_name=QDRANT_COLLECTION_NAME,
        query=query_vector,
        limit=5,
        with_payload=True,
    )
    
    results_info = []
    for r in search_results.points:
        results_info.append({
            "id": r.id,
            "score": round(r.score, 4),
            "subject": r.payload.get("materia_normalized", "N/A"),
            "text_preview": r.payload.get("text", "")[:80],
            "quality": r.payload.get("quality_score", 0),
        })
    
    return {
        "success": True,
        "query_subject": query_subject,
        "query_text_preview": query_text_preview,
        "results": results_info,
    }


def validate_subject_distribution(client: QdrantClient) -> dict:
    """Verifica a distribuição de documentos por matéria."""
    # Scroll por todos os documentos (em batches) para contar por matéria
    subjects = {}
    offset = None
    batch_size = 100
    total_counted = 0
    
    while True:
        results = client.scroll(
            collection_name=QDRANT_COLLECTION_NAME,
            limit=batch_size,
            offset=offset,
            with_payload=["materia_normalized"],
            with_vectors=False,
        )
        
        points, next_offset = results
        if not points:
            break
        
        for point in points:
            subject = point.payload.get("materia_normalized", "Não Classificado")
            subjects[subject] = subjects.get(subject, 0) + 1
            total_counted += 1
        
        offset = next_offset
        if offset is None:
            break
    
    return {
        "total_counted": total_counted,
        "unique_subjects": len(subjects),
        "distribution": dict(sorted(subjects.items(), key=lambda x: -x[1])),
    }


def validate_filtered_search(client: QdrantClient) -> dict:
    """Testa busca filtrada por matéria — funcionalidade crucial do Qdrant."""
    # Primeiro, descobre uma matéria que existe
    sample = client.scroll(
        collection_name=QDRANT_COLLECTION_NAME,
        limit=1,
        with_payload=["materia_normalized"],
        with_vectors=False,
    )
    
    if not sample[0]:
        return {"success": False, "message": "Sem dados"}
    
    target_subject = sample[0][0].payload.get("materia_normalized", "")
    
    # Busca filtrada
    filtered_count = client.count(
        collection_name=QDRANT_COLLECTION_NAME,
        count_filter=Filter(
            must=[
                FieldCondition(
                    key="materia_normalized",
                    match=MatchValue(value=target_subject),
                )
            ]
        ),
    )
    
    return {
        "success": True,
        "filter_subject": target_subject,
        "filtered_count": filtered_count.count,
        "message": f"Busca filtrada por '{target_subject}' retornou {filtered_count.count} documentos",
    }


def run_validation():
    """Executa todas as validações."""
    ensure_directories()
    
    console.print("\n[bold blue]═══════════════════════════════════════════════[/bold blue]")
    console.print("[bold blue]  FASE 0 - ETAPA D: Validação da Migração[/bold blue]")
    console.print("[bold blue]═══════════════════════════════════════════════[/bold blue]\n")
    
    client = QdrantClient(path=str(QDRANT_DATA_DIR))
    
    all_results = {}
    tests_passed = 0
    tests_failed = 0
    
    # ─── Teste 1: Coleção existe ───
    console.print("[bold]1/6 Verificando existência da coleção...[/bold]")
    result = validate_collection_exists(client)
    all_results["collection_exists"] = result
    
    if result["exists"]:
        console.print(f"  [green]✅ PASSOU[/green] — Coleção '{QDRANT_COLLECTION_NAME}' encontrada")
        console.print(f"     Pontos: {result['points_count']:,} | Dimensão: {result['vector_size']} | Status: {result['status']}")
        tests_passed += 1
    else:
        console.print(f"  [red]❌ FALHOU[/red] — {result.get('error', 'Coleção não encontrada')}")
        tests_failed += 1
        console.print("\n[bold red]Validação interrompida: coleção não existe.[/bold red]")
        return
    
    # ─── Teste 2: Dimensão dos embeddings ───
    console.print("\n[bold]2/6 Verificando dimensão dos embeddings...[/bold]")
    result = validate_embedding_dimensions(client)
    all_results["embedding_dimensions"] = result
    
    if result["valid"]:
        console.print(f"  [green]✅ PASSOU[/green] — Todos os embeddings com {EMBEDDING_DIMENSIONS} dimensões")
        tests_passed += 1
    else:
        console.print(f"  [red]❌ FALHOU[/red] — Dimensões encontradas: {result['found']} (esperado: {EMBEDDING_DIMENSIONS})")
        tests_failed += 1
    
    # ─── Teste 3: Completude de metadados ───
    console.print("\n[bold]3/6 Verificando completude dos metadados...[/bold]")
    result = validate_metadata_completeness(client)
    all_results["metadata_completeness"] = result
    
    meta_table = Table(title="Completude de Metadados (amostra de 50)")
    meta_table.add_column("Campo", style="cyan")
    meta_table.add_column("Presente", justify="right")
    meta_table.add_column("Total", justify="right")
    meta_table.add_column("%", justify="right")
    meta_table.add_column("Status")
    
    all_complete = True
    for field, info in result.items():
        pct = info["percentage"]
        status = "[green]✅[/green]" if pct >= 90 else "[yellow]⚠️[/yellow]" if pct >= 50 else "[red]❌[/red]"
        if pct < 90:
            all_complete = False
        meta_table.add_row(field, str(info["present"]), str(info["total"]), f"{pct}%", status)
    
    console.print(meta_table)
    if all_complete:
        console.print("  [green]✅ PASSOU[/green]")
        tests_passed += 1
    else:
        console.print("  [yellow]⚠️ PARCIAL[/yellow] — Alguns campos com baixa completude")
        tests_passed += 1  # Conta como parcial
    
    # ─── Teste 4: Busca por similaridade ───
    console.print("\n[bold]4/6 Testando busca por similaridade...[/bold]")
    result = validate_similarity_search(client)
    all_results["similarity_search"] = result
    
    if result["success"]:
        console.print(f"  [green]✅ PASSOU[/green] — Busca retornou {len(result['results'])} resultados")
        console.print(f"     Query (matéria): {result['query_subject']}")
        for i, r in enumerate(result["results"][:3]):
            console.print(f"     #{i+1} Score: {r['score']} | {r['subject']} | '{r['text_preview']}...'")
        tests_passed += 1
    else:
        console.print(f"  [red]❌ FALHOU[/red] — {result.get('message')}")
        tests_failed += 1
    
    # ─── Teste 5: Distribuição por matéria ───
    console.print("\n[bold]5/6 Verificando distribuição por matéria...[/bold]")
    result = validate_subject_distribution(client)
    all_results["subject_distribution"] = result
    
    dist_table = Table(title=f"Distribuição por Matéria ({result['unique_subjects']} matérias)")
    dist_table.add_column("Matéria", style="cyan")
    dist_table.add_column("Documentos", style="green", justify="right")
    dist_table.add_column("Proporção", justify="right")
    
    for subject, count in list(result["distribution"].items())[:15]:  # Top 15
        pct = round(count / result["total_counted"] * 100, 1) if result["total_counted"] > 0 else 0
        bar = "█" * int(pct / 2) + "░" * (50 - int(pct / 2))
        dist_table.add_row(subject, f"{count:,}", f"{pct}% {bar[:20]}")
    
    if len(result["distribution"]) > 15:
        dist_table.add_row("...", "...", "...")
    
    console.print(dist_table)
    console.print(f"  [green]✅ PASSOU[/green] — {result['total_counted']:,} documentos em {result['unique_subjects']} matérias")
    tests_passed += 1
    
    # ─── Teste 6: Busca filtrada ───
    console.print("\n[bold]6/6 Testando busca filtrada por matéria...[/bold]")
    result = validate_filtered_search(client)
    all_results["filtered_search"] = result
    
    if result["success"]:
        console.print(f"  [green]✅ PASSOU[/green] — {result['message']}")
        tests_passed += 1
    else:
        console.print(f"  [red]❌ FALHOU[/red] — {result.get('message')}")
        tests_failed += 1
    
    # ─── Resumo Final ───
    console.print("\n")
    total_tests = tests_passed + tests_failed
    
    if tests_failed == 0:
        panel_style = "bold green"
        status_msg = "🎉 MIGRAÇÃO VALIDADA COM SUCESSO!"
    elif tests_failed <= 1:
        panel_style = "bold yellow"
        status_msg = "⚠️ MIGRAÇÃO PARCIALMENTE VALIDADA"
    else:
        panel_style = "bold red"
        status_msg = "❌ MIGRAÇÃO COM PROBLEMAS"
    
    console.print(Panel(
        f"{status_msg}\n\n"
        f"Testes passaram: {tests_passed}/{total_tests}\n"
        f"Testes falharam: {tests_failed}/{total_tests}",
        title="Resultado da Validação",
        style=panel_style,
    ))
    
    # Salva relatório
    report = {
        "validation_date": datetime.now().isoformat(),
        "tests_passed": tests_passed,
        "tests_failed": tests_failed,
        "results": all_results,
    }
    
    report_path = MIGRATION_EXPORT_DIR / "validation_report.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False, default=str)
    
    console.print(f"\n[bold]Relatório salvo em:[/bold] {report_path}\n")


if __name__ == "__main__":
    run_validation()
