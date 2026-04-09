from __future__ import annotations

import ast
import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import List, Optional


EXCLUDED_DIRS = {
    ".venv",
    "__pycache__",
    ".git",
    ".idea",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
}

EXCLUDED_FILES = {
    ".env",
}


@dataclass
class FileAudit:
    path: str
    name: str
    size_bytes: int
    purpose: str
    file_type: str


@dataclass
class DirectoryAudit:
    path: str
    files: List[FileAudit]


def extract_python_purpose(file_path: Path) -> str:
    try:
        source = file_path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return "não foi possível ler o arquivo"

    try:
        module = ast.parse(source)
        doc = ast.get_docstring(module)
        if doc:
            first = " ".join(line.strip() for line in doc.strip().splitlines()[:4])
            return first[:300]
    except Exception:
        pass

    for line in source.splitlines()[:20]:
        stripped = line.strip()
        if stripped.startswith("#") and len(stripped) > 1:
            return stripped.lstrip("#").strip()[:300]

    return "finalidade não identificada"


def detect_file_type(file_path: Path) -> str:
    suffix = file_path.suffix.lower()
    if suffix == ".py":
        return "python"
    if suffix in {".md", ".txt", ".rst"}:
        return "documentação"
    if suffix in {".toml", ".yaml", ".yml", ".json", ".ini"}:
        return "configuração"
    if suffix in {".duckdb", ".db", ".sqlite"}:
        return "banco"
    return suffix.lstrip(".") or "sem extensão"


def build_file_audit(file_path: Path) -> FileAudit:
    purpose = (
        extract_python_purpose(file_path)
        if file_path.suffix.lower() == ".py"
        else "finalidade não analisada automaticamente"
    )

    return FileAudit(
        path=str(file_path.resolve()),
        name=file_path.name,
        size_bytes=file_path.stat().st_size,
        purpose=purpose,
        file_type=detect_file_type(file_path),
    )


def should_skip(path: Path) -> bool:
    if path.name in EXCLUDED_DIRS:
        return True
    if path.name in EXCLUDED_FILES:
        return True
    return False


def audit_directory(root: Path) -> List[DirectoryAudit]:
    result: List[DirectoryAudit] = []

    for directory in sorted(
        [p for p in root.rglob("*") if p.is_dir() and not should_skip(p)],
        key=lambda p: str(p).lower(),
    ):
        if any(part in EXCLUDED_DIRS for part in directory.parts):
            continue

        files = []
        for file_path in sorted(directory.iterdir(), key=lambda p: str(p).lower()):
            if not file_path.is_file():
                continue
            if should_skip(file_path):
                continue
            if any(part in EXCLUDED_DIRS for part in file_path.parts):
                continue

            files.append(build_file_audit(file_path))

        if files:
            result.append(
                DirectoryAudit(
                    path=str(directory.resolve()),
                    files=files,
                )
            )

    return result


def project_summary(audit: List[DirectoryAudit]) -> dict:
    total_dirs = len(audit)
    total_files = sum(len(d.files) for d in audit)
    total_py = sum(
        1 for d in audit for f in d.files if f.file_type == "python"
    )
    total_bytes = sum(f.size_bytes for d in audit for f in d.files)

    return {
        "total_directories": total_dirs,
        "total_files": total_files,
        "total_python_files": total_py,
        "total_size_bytes": total_bytes,
    }


def write_markdown_report(root: Path, audit: List[DirectoryAudit]) -> Path:
    out_path = root / "project_audit_map.md"
    summary = project_summary(audit)

    lines = []
    lines.append("# Mapeamento e Auditoria Dinâmica do Projeto")
    lines.append("")
    lines.append(f"**Raiz:** `{root.resolve()}`")
    lines.append("")
    lines.append("## Resumo")
    lines.append("")
    lines.append(f"- Diretórios auditados: **{summary['total_directories']}**")
    lines.append(f"- Arquivos auditados: **{summary['total_files']}**")
    lines.append(f"- Arquivos Python: **{summary['total_python_files']}**")
    lines.append(f"- Tamanho total: **{summary['total_size_bytes']} bytes**")
    lines.append("")

    for directory in audit:
        lines.append(f"## Pasta: `{directory.path}`")
        lines.append("")
        for file in directory.files:
            lines.append(f"- **Arquivo:** `{file.name}`")
            lines.append(f"  - Caminho completo: `{file.path}`")
            lines.append(f"  - Tipo: `{file.file_type}`")
            lines.append(f"  - Tamanho: `{file.size_bytes} bytes`")
            lines.append(f"  - Finalidade: {file.purpose}")
        lines.append("")

    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


def write_json_report(root: Path, audit: List[DirectoryAudit]) -> Path:
    out_path = root / "project_audit_map.json"
    payload = {
        "root": str(root.resolve()),
        "summary": project_summary(audit),
        "directories": [asdict(d) for d in audit],
    }
    out_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return out_path


def main():
    root = Path.cwd().resolve()
    audit = audit_directory(root)

    md_report = write_markdown_report(root, audit)
    json_report = write_json_report(root, audit)

    print("=" * 80)
    print("AUDITORIA DINÂMICA DO PROJETO CONCLUÍDA")
    print("=" * 80)
    print(f"Raiz: {root}")
    print(f"Relatório Markdown: {md_report}")
    print(f"Relatório JSON: {json_report}")
    print("=" * 80)


if __name__ == "__main__":
    main()
