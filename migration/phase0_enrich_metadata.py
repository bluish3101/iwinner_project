# iwinner3/migration/phase0_enrich_metadata.py

"""
FASE 0 - ETAPA B: Enriquecimento de metadados.
Lê os arquivos JSONL exportados e enriquece cada documento com:
- Hash de conteúdo (SHA256) para deduplicação
- Normalização de nomes de matérias
- Campo de concurso padronizado
- Score de qualidade do chunk
- Timestamp de migração

Salva os documentos enriquecidos em novos arquivos JSONL (*_enriched.jsonl).
"""

import json
import hashlib
import sys
import re
import time
from pathlib import Path
from datetime import datetime
from typing import Optional

from loguru import logger
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn
from rich.table import Table

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import (
    MIGRATION_EXPORT_DIR,
    EMBEDDING_DIMENSIONS,
    ensure_directories,
)

console = Console()


# ============================================================
# MAPEAMENTO DE NORMALIZAÇÃO DE MATÉRIAS
# ============================================================
# Este mapa converte nomes inconsistentes do v2 para nomes padronizados
SUBJECT_NORMALIZATION_MAP = {
    # Português
    "portugues_estrategia": "Língua Portuguesa",
    "portugues2_tcu": "Língua Portuguesa",
    "lingua_portuguesa_tcdf": "Língua Portuguesa",
    "língua portuguesa": "Língua Portuguesa",
    "português": "Língua Portuguesa",
    
    # Inglês
    "ingles_tcu": "Língua Inglesa",
    "inglês": "Língua Inglesa",
    "língua inglesa": "Língua Inglesa",
    
    # Raciocínio Lógico
    "raciocinio_logico_tcu": "Raciocínio Lógico",
    "raciocínio lógico": "Raciocínio Lógico",
    
    # Direito Constitucional
    "direito_constitucional_tcu": "Direito Constitucional",
    "direito_constitucional_I_tcdf": "Direito Constitucional",
    "direito_constitucional_II_tcdf": "Direito Constitucional",
    "direito constitucional": "Direito Constitucional",
    
    # Análise de Dados / TI
    "analise_dados_tcdf_auditor": "Análise de Dados",
    "análise de dados": "Análise de Dados",
    "conhecimentos_de_ti_tcu": "Tecnologia da Informação",
    "tecnologia_informacao_tcu": "Tecnologia da Informação",
    
    # Auditoria
    "auditoria_governamental_tcdf": "Auditoria Governamental",
    "auditoria governamental": "Auditoria Governamental",
    
    # AFO
    "afo_para_tcdf_auditor": "Administração Financeira e Orçamentária",
    "afo_para_tcu_auditor": "Administração Financeira e Orçamentária",
    
    # Vade Mecum
    "vade_mecum_tcu": "Legislação TCU",
    "vade mecum tcu": "Legislação TCU",
}


def normalize_subject_name(raw_name: Optional[str]) -> str:
    """
    Normaliza o nome da matéria para o padrão iWinner 3.0.
    Busca no mapa de normalização; se não encontrar, capitaliza.
    """
    if not raw_name:
        return "Não Classificado"
    
    # Tenta buscar pelo nome exato (lowercase)
    key = raw_name.strip().lower()
    if key in SUBJECT_NORMALIZATION_MAP:
        return SUBJECT_NORMALIZATION_MAP[key]
    
    # Tenta buscar por substring
    for pattern, normalized in SUBJECT_NORMALIZATION_MAP.items():
        if pattern in key:
            return normalized
    
    # Se não encontrou, capitaliza o nome original
    return raw_name.strip().title()


def calculate_content_hash(text: str) -> str:
    """Calcula SHA256 do texto normalizado (lowercase, sem espaços extras)."""
    normalized = re.sub(r'\s+', ' ', text.strip().lower())
    return hashlib.sha256(normalized.encode('utf-8')).hexdigest()


def calculate_chunk_quality(text: str) -> float:
    """
    Calcula um score de qualidade do chunk (0.0 a 1.0).
    Baseado em heurísticas simples:
    - Comprimento adequado
    - Presença de pontuação (indica texto completo)
    - Ausência de artefatos de OCR
    - Proporção de caracteres alfanuméricos
    """
    if not text or len(text.strip()) == 0:
        return 0.0
    
    score = 0.0
    text_clean = text.strip()
    
    # 1. Comprimento (ideal entre 100-2000 chars)
    length = len(text_clean)
    if 100 <= length <= 2000:
        score += 0.30
    elif 50 <= length < 100 or 2000 < length <= 5000:
        score += 0.15
    elif length < 50:
        score += 0.05  # Muito curto, provavelmente fragmento
    else:
        score += 0.10  # Muito longo
    
    # 2. Proporção de caracteres alfanuméricos
    alnum_count = sum(1 for c in text_clean if c.isalnum())
    alnum_ratio = alnum_count / length if length > 0 else 0
    if alnum_ratio > 0.6:
        score += 0.25
    elif alnum_ratio > 0.4:
        score += 0.15
    else:
        score += 0.05  # Muito "sujo"
    
    # 3. Presença de pontuação (indica frases completas)
    punctuation_count = sum(1 for c in text_clean if c in '.!?;:,')
    if punctuation_count >= 3:
        score += 0.20
    elif punctuation_count >= 1:
        score += 0.10
    
    # 4. Ausência de artefatos comuns de OCR
    ocr_artifacts = ['□', '■', '●', '▪', '\x00', '\ufffd']
    artifact_count = sum(text_clean.count(a) for a in ocr_artifacts)
    if artifact_count == 0:
        score += 0.15
    elif artifact_count < 3:
        score += 0.08
    
    # 5. Presença de letras maiúsculas (indica estrutura)
    upper_count = sum(1 for c in text_clean if c.isupper())
    upper_ratio = upper_count / length if length > 0 else 0
    if 0.02 < upper_ratio < 0.15:
        score += 0.10
    elif upper_ratio <= 0.02 or upper_ratio >= 0.15:
        score += 0.05
    
    return min(score, 1.0)


def detect_content_type(text: str, metadata: dict) -> str:
    """
    Detecta o tipo de conteúdo com base em heurísticas.
    Retorna: 'teoria', 'legislacao', 'jurisprudencia', 'questao', 'exemplo', 'outros'
    """
    text_lower = text.lower()
    
    # Legislação
    if any(kw in text_lower for kw in ['art.', 'artigo', 'inciso', 'parágrafo', '§', 'lei nº', 'decreto']):
        return 'legislacao'
    
    # Jurisprudência
    if any(kw in text_lower for kw in ['stf', 'stj', 'súmula', 'acórdão', 'jurisprudência', 'julgado']):
        return 'jurisprudencia'
    
    # Questão
    if any(kw in text_lower for kw in ['alternativa', 'assinale', 'questão', 'gabarito', 'certo ou errado', 'julgue']):
        return 'questao'
    
    # Exemplo
    if any(kw in text_lower for kw in ['exemplo:', 'por exemplo', 'ex.:', 'ilustração']):
        return 'exemplo'
    
    # Teoria (default para texto didático)
    return 'teoria'


def enrich_document(doc: dict) -> dict:
    """
    Enriquece um documento extraído com metadados adicionais.
    Retorna o documento enriquecido.
    """
    text = doc.get("text", "")
    metadata = doc.get("metadata", {})
    embedding = doc.get("embedding")
    
    # 1. Hash de conteúdo para deduplicação
    metadata["content_hash"] = calculate_content_hash(text)
    
    # 2. Normalização do nome da matéria
    raw_subject = metadata.get("materia") or metadata.get("subject") or metadata.get("source", "")
    metadata["materia_original"] = raw_subject
    metadata["materia_normalized"] = normalize_subject_name(raw_subject)
    
    # 3. Campo de concurso padronizado
    metadata["concurso"] = metadata.get("concurso", "TCU_2025_Auditor_TI")
    
    # 4. Score de qualidade
    metadata["quality_score"] = round(calculate_chunk_quality(text), 3)
    
    # 5. Tipo de conteúdo
    metadata["content_type"] = detect_content_type(text, metadata)
    
    # 6. Comprimento do texto
    metadata["text_length"] = len(text)
    
    # 7. Validação da dimensão do embedding
    if embedding:
        metadata["embedding_valid"] = (len(embedding) == EMBEDDING_DIMENSIONS)
        metadata["embedding_dimensions"] = len(embedding)
    else:
        metadata["embedding_valid"] = False
        metadata["embedding_dimensions"] = 0
    
    # 8. Timestamps de migração
    metadata["migrated_at"] = datetime.now().isoformat()
    metadata["source_system"] = "iwinner_v2_chromadb"
    metadata["target_system"] = "iwinner_v3_qdrant"
    
    doc["metadata"] = metadata
    return doc


def run_enrichment() -> dict:
    """
    Executa o enriquecimento de TODOS os arquivos JSONL exportados.
    """
    ensure_directories()
    
    console.print("\n[bold blue]═══════════════════════════════════════════════[/bold blue]")
    console.print("[bold blue]  FASE 0 - ETAPA B: Enriquecimento de Metadados[/bold blue]")
    console.print("[bold blue]═══════════════════════════════════════════════[/bold blue]\n")
    
    # Busca arquivos JSONL exportados (exclui os já enriquecidos)
    jsonl_files = [
        f for f in MIGRATION_EXPORT_DIR.glob("*.jsonl")
        if not f.name.endswith("_enriched.jsonl")
    ]
    
    if not jsonl_files:
        console.print("[bold red]Nenhum arquivo JSONL encontrado em {MIGRATION_EXPORT_DIR}![/bold red]")
        console.print("[yellow]Execute primeiro: python migration/phase0_extract_chromadb.py[/yellow]")
        sys.exit(1)
    
    console.print(f"[green]Arquivos encontrados:[/green] {len(jsonl_files)}\n")
    
    global_stats = {
        "total_processed": 0,
        "total_enriched": 0,
        "total_duplicates": 0,
        "total_invalid_embedding": 0,
        "quality_distribution": {"high": 0, "medium": 0, "low": 0},
        "content_types": {},
        "subjects": {},
        "files": [],
    }
    
    # Set para deduplicação global (por hash de conteúdo)
    seen_hashes = set()
    
    start_time = time.time()
    
    for jsonl_file in jsonl_files:
        output_file = MIGRATION_EXPORT_DIR / f"{jsonl_file.stem}_enriched.jsonl"
        
        file_stats = {
            "file": jsonl_file.name,
            "processed": 0,
            "enriched": 0,
            "duplicates": 0,
            "invalid_embedding": 0,
        }
        
        # Conta total de linhas para progress bar
        with open(jsonl_file, "r", encoding="utf-8") as f:
            total_lines = sum(1 for _ in f)
        
        console.print(f"[bold]Processando:[/bold] {jsonl_file.name} ({total_lines:,} documentos)")
        
        with open(output_file, "w", encoding="utf-8") as out_f:
            with open(jsonl_file, "r", encoding="utf-8") as in_f:
                with Progress(
                    SpinnerColumn(),
                    TextColumn("[progress.description]{task.description}"),
                    BarColumn(),
                    TaskProgressColumn(),
                    console=console,
                ) as progress:
                    task = progress.add_task("Enriquecendo", total=total_lines)
                    
                    for line in in_f:
                        file_stats["processed"] += 1
                        
                        try:
                            doc = json.loads(line.strip())
                        except json.JSONDecodeError:
                            progress.advance(task)
                            continue
                        
                        # Enriquece
                        doc = enrich_document(doc)
                        
                        # Verifica duplicata
                        content_hash = doc["metadata"]["content_hash"]
                        if content_hash in seen_hashes:
                            file_stats["duplicates"] += 1
                            global_stats["total_duplicates"] += 1
                            progress.advance(task)
                            continue
                        seen_hashes.add(content_hash)
                        
                        # Verifica embedding válido
                        if not doc["metadata"].get("embedding_valid", False):
                            file_stats["invalid_embedding"] += 1
                            global_stats["total_invalid_embedding"] += 1
                            progress.advance(task)
                            continue
                        
                        # Salva documento enriquecido
                        out_f.write(json.dumps(doc, ensure_ascii=False) + "\n")
                        file_stats["enriched"] += 1
                        
                        # Atualiza estatísticas globais
                        quality = doc["metadata"]["quality_score"]
                        if quality >= 0.7:
                            global_stats["quality_distribution"]["high"] += 1
                        elif quality >= 0.4:
                            global_stats["quality_distribution"]["medium"] += 1
                        else:
                            global_stats["quality_distribution"]["low"] += 1
                        
                        content_type = doc["metadata"]["content_type"]
                        global_stats["content_types"][content_type] = \
                            global_stats["content_types"].get(content_type, 0) + 1
                        
                        subject = doc["metadata"]["materia_normalized"]
                        global_stats["subjects"][subject] = \
                            global_stats["subjects"].get(subject, 0) + 1
                        
                        progress.advance(task)
        
        global_stats["total_processed"] += file_stats["processed"]
        global_stats["total_enriched"] += file_stats["enriched"]
        global_stats["files"].append(file_stats)
        
        console.print(
            f"  → Enriquecidos: {file_stats['enriched']:,} | "
            f"Duplicatas removidas: {file_stats['duplicates']:,} | "
            f"Embeddings inválidos: {file_stats['invalid_embedding']:,}\n"
        )
    
    elapsed = time.time() - start_time
    
    # Relatório Final
    console.print("\n[bold green]═══════════════════════════════════════════════[/bold green]")
    console.print("[bold green]  ENRIQUECIMENTO CONCLUÍDO[/bold green]")
    console.print("[bold green]═══════════════════════════════════════════════[/bold green]\n")
    
    # Tabela de Distribuição por Matéria
    subject_table = Table(title="Distribuição por Matéria (Normalizada)")
    subject_table.add_column("Matéria", style="cyan")
    subject_table.add_column("Documentos", style="green", justify="right")
    
    for subject, count in sorted(global_stats["subjects"].items(), key=lambda x: -x[1]):
        subject_table.add_row(subject, f"{count:,}")
    console.print(subject_table)
    
    # Tabela de Tipos de Conteúdo
    type_table = Table(title="Distribuição por Tipo de Conteúdo")
    type_table.add_column("Tipo", style="cyan")
    type_table.add_column("Documentos", style="green", justify="right")
    
    for ctype, count in sorted(global_stats["content_types"].items(), key=lambda x: -x[1]):
        type_table.add_row(ctype, f"{count:,}")
    console.print(type_table)
    
    # Resumo
    console.print(f"\n[bold]Processados:[/bold] {global_stats['total_processed']:,}")
    console.print(f"[bold green]Enriquecidos:[/bold green] {global_stats['total_enriched']:,}")
    console.print(f"[bold yellow]Duplicatas removidas:[/bold yellow] {global_stats['total_duplicates']:,}")
    console.print(f"[bold yellow]Embeddings inválidos:[/bold yellow] {global_stats['total_invalid_embedding']:,}")
    console.print(f"[bold]Qualidade:[/bold] Alta={global_stats['quality_distribution']['high']:,} | "
                  f"Média={global_stats['quality_distribution']['medium']:,} | "
                  f"Baixa={global_stats['quality_distribution']['low']:,}")
    console.print(f"[bold]Tempo:[/bold] {elapsed:.1f}s\n")
    
    # Salva relatório
    report_path = MIGRATION_EXPORT_DIR / "enrichment_report.json"
    global_stats["elapsed_seconds"] = elapsed
    global_stats["enrichment_date"] = datetime.now().isoformat()
    
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(global_stats, f, indent=2, ensure_ascii=False)
    
    console.print(f"[bold]Relatório salvo em:[/bold] {report_path}\n")
    
    return global_stats


if __name__ == "__main__":
    run_enrichment()
