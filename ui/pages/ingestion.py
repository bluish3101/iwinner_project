# projeto_winner/ui/pages/ingestion.py
r"""
Página de Ingestão de Conhecimento — NiceGUI.

Funcionalidades:
  - Lista PDFs disponíveis em data/raw_pdfs/
  - Botão "Ingestar" por arquivo (com barra de progresso em tempo real)
  - Lista matérias já ingeridas com opção de deletar
  - Status visual (novo / atualizado / sem mudança / erro)
"""

import asyncio
import threading
from pathlib import Path
from typing import Optional

from nicegui import ui

from core.knowledge.knowledge_ingestion import KnowledgeIngestion
from core.knowledge.pdf_processor import RAW_PDF_DIR


# ============================================================
# HELPERS VISUAIS
# ============================================================

STATUS_COLOR = {
    "active":  "positive",
    "deleted": "negative",
}

ACTION_LABEL = {
    "new":    ("🆕 Novo",       "blue"),
    "update": ("🔄 Atualizado", "orange"),
    "skip":   ("✅ Sem mudança","green"),
}


# ============================================================
# COMPONENTE DE PROGRESSO
# ============================================================

class IngestionProgress:
    """Card de progresso de uma ingestão em andamento."""

    def __init__(self, filename: str):
        self.filename = filename
        self._bar: Optional[ui.linear_progress] = None
        self._label: Optional[ui.label] = None
        self._card: Optional[ui.card] = None

    def render(self):
        with ui.card().classes("w-full q-mb-sm border-l-4 border-blue-400") as self._card:
            with ui.row().classes("items-center gap-3 w-full"):
                ui.icon("hourglass_top", color="blue")
                ui.label(self.filename).classes("font-mono text-sm font-bold flex-1")
            self._label = ui.label("Iniciando...").classes("text-xs text-gray-500")
            self._bar = ui.linear_progress(value=0).classes("w-full")

    def update(self, etapa: str, pct: float):
        if self._label:
            self._label.set_text(etapa)
        if self._bar:
            self._bar.set_value(pct)

    def finish(self, success: bool, message: str):
        color = "green" if success else "red"
        icon  = "check_circle" if success else "error"
        if self._card:
            self._card.classes(
                remove="border-blue-400",
                add=f"border-{'green' if success else 'red'}-400",
            )
        if self._label:
            self._label.set_text(message)
        if self._bar:
            self._bar.set_value(1.0 if success else 0)


# ============================================================
# PÁGINA PRINCIPAL
# ============================================================

def render_ingestion():
    """Renderiza a página de ingestão no NiceGUI."""

    ingestion = KnowledgeIngestion()

    # ---- Cabeçalho ----
    with ui.row().classes("items-center gap-3 mb-4"):
        ui.icon("cloud_upload", size="2rem", color="blue")
        with ui.column().classes("gap-0"):
            ui.label("Ingestão de Conhecimento").classes("text-2xl font-bold text-blue-900")
            ui.label("Gerencie os materiais de estudo indexados no Qdrant").classes("text-sm text-gray-500")

    ui.separator()

    # ---- Seção: PDFs disponíveis ----
    with ui.expansion("📂 PDFs disponíveis para ingestão", value=True).classes("w-full mb-4"):
        with ui.column().classes("w-full gap-2") as pdf_list_container:
            pass  # Preenchido em refresh_pdf_list()

    # ---- Área de progresso ----
    ui.label("⚙️ Progresso").classes("text-lg font-bold text-gray-700 mt-4")
    with ui.column().classes("w-full gap-2") as progress_container:
        pass

    # ---- Seção: Matérias ingeridas ----
    ui.separator().classes("my-4")
    with ui.row().classes("items-center justify-between w-full"):
        ui.label("📚 Matérias ingeridas").classes("text-lg font-bold text-gray-700")
        ui.button("🔄 Atualizar", on_click=lambda: refresh_all()).props("flat size=sm")

    with ui.column().classes("w-full gap-1") as registry_container:
        pass

    # ============================================================
    # FUNÇÕES DE REFRESH
    # ============================================================

    def refresh_pdf_list():
        pdf_list_container.clear()
        pdfs = ingestion.get_raw_pdfs()

        with pdf_list_container:
            if not pdfs:
                with ui.row().classes("items-center gap-2 text-gray-400 p-4"):
                    ui.icon("inbox")
                    ui.label(f"Nenhum PDF encontrado em {RAW_PDF_DIR}/")
                    ui.label("Coloque os arquivos .pdf na pasta acima e clique em Atualizar.").classes("text-xs")
            else:
                for pdf in pdfs:
                    _render_pdf_row(pdf)

    def _render_pdf_row(pdf: Path):
        with ui.card().classes("w-full p-2"):
            with ui.row().classes("items-center gap-3 w-full"):
                ui.icon("picture_as_pdf", color="red")
                with ui.column().classes("gap-0 flex-1"):
                    ui.label(pdf.name).classes("font-mono text-sm font-bold")
                    size_kb = pdf.stat().st_size / 1024
                    ui.label(f"{size_kb:.1f} KB").classes("text-xs text-gray-400")

                ui.button(
                    "Ingestar",
                    icon="upload",
                    on_click=lambda p=pdf: handle_ingest(p),
                ).props("color=blue size=sm")

    def refresh_registry():
        registry_container.clear()
        records = ingestion.status()

        with registry_container:
            if not records:
                ui.label("Nenhuma matéria registrada ainda.").classes("text-gray-400 text-sm p-4")
                return

            # Cabeçalho da tabela
            with ui.row().classes("w-full bg-gray-100 px-3 py-2 rounded font-bold text-sm"):
                ui.label("Arquivo").classes("flex-1")
                ui.label("Matéria").classes("w-48")
                ui.label("Chunks").classes("w-20 text-center")
                ui.label("Ingerido em").classes("w-40")
                ui.label("Status").classes("w-24 text-center")
                ui.label("Ação").classes("w-24 text-center")

            for rec in records:
                _render_registry_row(rec)

    def _render_registry_row(rec: dict):
        from core.knowledge.subject_normalizer import normalize_subject
        materia = normalize_subject(rec["source_file"])
        status  = rec.get("status", "active")
        color   = "green" if status == "active" else "red"
        ingested_at = rec.get("ingested_at", "")[:19].replace("T", " ")

        with ui.row().classes(
            f"w-full px-3 py-2 border-b items-center "
            f"{'bg-white' if status == 'active' else 'bg-red-50 opacity-60'}"
        ):
            ui.label(rec["source_file"]).classes("flex-1 font-mono text-xs")
            ui.label(materia).classes("w-48 text-sm")
            ui.label(str(rec.get("point_count", 0))).classes("w-20 text-center text-sm font-mono")
            ui.label(ingested_at).classes("w-40 text-xs text-gray-500")
            ui.badge(status, color=color).classes("w-24")

            if status == "active":
                ui.button(
                    icon="delete",
                    on_click=lambda s=rec["source_file"]: handle_delete(s),
                ).props("flat color=red size=xs")
            else:
                ui.label("—").classes("w-24 text-center text-gray-300")

    def refresh_all():
        refresh_pdf_list()
        refresh_registry()

    # ============================================================
    # HANDLERS
    # ============================================================

    def handle_ingest(pdf: Path):
        """Dispara ingestão em thread separada para não bloquear a UI."""
        prog = IngestionProgress(pdf.name)
        with progress_container:
            prog.render()

        def run():
            def on_progress(etapa: str, pct: float):
                ui.timer(0, lambda: prog.update(etapa, pct), once=True)

            result = ingestion.ingest(pdf, progress_callback=on_progress)

            def on_done():
                prog.finish(result["success"], result["message"])
                if result["success"]:
                    refresh_registry()
                    ui.notify(result["message"], type="positive")
                else:
                    ui.notify(result["message"], type="negative")

            ui.timer(0, on_done, once=True)

        thread = threading.Thread(target=run, daemon=True)
        thread.start()

    def handle_delete(source_file: str):
        """Confirma e deleta uma matéria do Qdrant."""
        with ui.dialog() as dialog, ui.card():
            ui.label(f"⚠️ Confirmar exclusão").classes("text-lg font-bold text-red-700")
            ui.label(f"Isso removerá TODOS os pontos de '{source_file}' do Qdrant.").classes("text-sm")
            ui.label("Esta ação não pode ser desfeita.").classes("text-xs text-gray-500")
            with ui.row().classes("gap-2 mt-4"):
                ui.button("Cancelar", on_click=dialog.close).props("flat")
                ui.button(
                    "Confirmar exclusão",
                    icon="delete_forever",
                    on_click=lambda: _do_delete(source_file, dialog),
                ).props("color=red")
        dialog.open()

    def _do_delete(source_file: str, dialog):
        dialog.close()
        result = ingestion.delete(source_file)
        if result["success"]:
            ui.notify(result["message"], type="positive")
            refresh_registry()
        else:
            ui.notify(result["message"], type="negative")

    # ============================================================
    # CARGA INICIAL
    # ============================================================
    refresh_all()
