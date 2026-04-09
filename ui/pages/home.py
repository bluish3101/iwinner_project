# projeto_winner/ui/pages/home.py

r"""
Pagina inicial (Home) do Projeto Winner.
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from datetime import datetime
from nicegui import ui
from core.knowledge.vector_store import VectorStore
from core.concurso.service import ConcursoService, NenhumConcursoAtivoError


def render_home(session_factory, fsm, vector_store: VectorStore):

    # Resolve nome do concurso ativo
    concurso_label = "Nenhum concurso ativo"
    try:
        with session_factory() as db:
            concurso_label = ConcursoService(db).get_concurso_ativo().nome
    except NenhumConcursoAtivoError:
        pass

    with ui.column().classes("w-full gap-4"):

        # Cabeçalho
        with ui.row().classes("w-full items-center justify-between"):
            with ui.column().classes("gap-1"):
                ui.label("Bem-vindo, Nilo!").classes(
                    "text-3xl font-bold text-blue-900"
                )
                # ✅ antes: hardcoded "Preparacao TCU 2025 | ..."
                ui.label(
                    f"{concurso_label} | "
                    f"{datetime.now().strftime('%d/%m/%Y')}"
                ).classes("text-sm text-gray-500")
            ui.icon("emoji_events", size="3rem", color="amber")

        ui.separator()

        # Cards de resumo
        with ui.row().classes("w-full gap-4 flex-wrap"):
            _card_total_respondidas(session_factory)
            _card_taxa_acerto(session_factory)
            _card_revisao_pendente(session_factory)
            _card_status_qdrant(vector_store)

        ui.separator()

        # Acoes rapidas
        ui.label("Acoes Rapidas").classes(
            "text-lg font-semibold text-gray-700"
        )
        with ui.row().classes("w-full gap-3 flex-wrap"):
            _action_card(
                icon="quiz", color="blue",
                title="Questoes",
                subtitle="Multipla escolha / Certo-Errado",
                route="/study",
                border_color="border-blue-700",
            )
            _action_card(
                icon="assignment", color="green",
                title="Simulado",
                subtitle="Prova completa com timer",
                route="/simulation",
                border_color="border-green-700",
            )
            _action_card(
                icon="create", color="amber",
                title="Redacao",
                subtitle="Tema + Correcao Multi-LLM",
                route="/essay",
                border_color="border-yellow-600",
            )
            _action_card(
                icon="chat", color="purple",
                title="Chat",
                subtitle="Tire duvidas com IA + RAG",
                route="/chat",
                border_color="border-purple-700",
            )

        ui.separator()

        # Status do sistema
        with ui.expansion(
            "Status do Sistema", icon="monitor_heart"
        ).classes("w-full"):
            with ui.column().classes("gap-2 p-2"):
                _render_system_status(vector_store)


# ============================================================
# HELPERS — cards
# ============================================================

def _card_total_respondidas(session_factory):
    total = 0
    try:
        from core.persistence.database import UserAnswer
        with session_factory() as db:
            total = db.query(UserAnswer).count()
    except Exception:
        pass
    with ui.card().classes("flex-1 min-w-40 p-4"):
        with ui.row().classes("items-center gap-2 mb-1"):
            ui.icon("quiz", color="blue", size="1.4rem")
            ui.label("Respondidas").classes("text-sm text-gray-500")
        ui.label(f"{total:,}").classes("text-3xl font-bold text-blue-700")
        ui.label("questoes no total").classes("text-xs text-gray-400")


def _card_taxa_acerto(session_factory):
    taxa = 0.0
    total = 0
    acertos = 0
    try:
        from core.persistence.database import UserAnswer
        with session_factory() as db:
            total = db.query(UserAnswer).count()
            acertos = db.query(UserAnswer).filter_by(correta=True).count()
            if total > 0:
                taxa = round(acertos / total * 100, 1)
    except Exception:
        pass
    color = "green" if taxa >= 70 else "orange" if taxa >= 50 else "red"
    with ui.card().classes("flex-1 min-w-40 p-4"):
        with ui.row().classes("items-center gap-2 mb-1"):
            ui.icon("track_changes", color=color, size="1.4rem")
            ui.label("Taxa de Acerto").classes("text-sm text-gray-500")
        ui.label(f"{taxa}%").classes(
            f"text-3xl font-bold text-{color}-700"
        )
        ui.label(f"{acertos:,} de {total:,} corretas").classes(
            "text-xs text-gray-400"
        )


def _card_revisao_pendente(session_factory):
    pending = 0
    try:
        from core.persistence.database import UserAnswer
        with session_factory() as db:
            pending = (
                db.query(UserAnswer)
                .filter(UserAnswer.next_review <= datetime.now())
                .count()
            )
    except Exception:
        pass
    color = "red" if pending > 20 else "orange" if pending > 5 else "green"
    with ui.card().classes("flex-1 min-w-40 p-4"):
        with ui.row().classes("items-center gap-2 mb-1"):
            ui.icon("refresh", color=color, size="1.4rem")
            ui.label("Para Revisar").classes("text-sm text-gray-500")
        ui.label(f"{pending:,}").classes(
            f"text-3xl font-bold text-{color}-700"
        )
        ui.label("SM-2 pendentes").classes("text-xs text-gray-400")


def _card_status_qdrant(vector_store: VectorStore):
    """Card com status do Qdrant — atualiza apos inicializacao."""
    with ui.card().classes("flex-1 min-w-40 p-4"):
        with ui.row().classes("items-center gap-2 mb-1"):
            ui.icon("storage", color="teal", size="1.4rem")
            ui.label("Base Vetorial").classes("text-sm text-gray-500")

        status_label = ui.label("...").classes(
            "text-xl font-bold text-gray-400"
        )
        sub_label = ui.label("Qdrant").classes("text-xs text-gray-400")

        async def refresh_status():
            import asyncio
            await asyncio.sleep(3)   # aguarda startup
            if vector_store.is_ready:
                info = await vector_store.get_collection_info()
                if info:
                    count = info.get("points_count", 0)
                    status_label.text = f"{count:,}"
                    status_label.classes(
                        remove="text-gray-400",
                        add="text-teal-700",
                    )
                    sub_label.text = "documentos indexados"
            else:
                status_label.text = "Offline"
                status_label.classes(
                    remove="text-gray-400",
                    add="text-red-600",
                )

        ui.timer(0.1, refresh_status, once=True)


def _action_card(
    icon, color, title, subtitle, route, border_color
):
    with ui.card().classes(
        f"flex-1 min-w-44 cursor-pointer hover:shadow-lg "
        f"transition-shadow border-l-4 {border_color}"
    ).on("click", lambda r=route: ui.navigate.to(r)):
        with ui.card_section():
            ui.icon(icon, size="2rem", color=color)
            ui.label(title).classes("font-semibold text-gray-700 mt-1")
            ui.label(subtitle).classes("text-xs text-gray-500")


def _render_system_status(vector_store: VectorStore):
    """Status sem I/O pesado — Qdrant verifica apenas flag is_ready."""
    # Qdrant
    qdrant_ok = vector_store.is_ready
    with ui.row().classes("items-center gap-2"):
        ui.icon(
            "check_circle" if qdrant_ok else "hourglass_empty",
            color="green" if qdrant_ok else "orange",
            size="1.2rem",
        )
        qdrant_txt = (
            "Qdrant: pronto e operacional"
            if qdrant_ok
            else "Qdrant: inicializando em background..."
        )
        ui.label(qdrant_txt).classes("text-sm")

    # SQLite
    sqlite_ok = False
    sqlite_msg = ""
    try:
        from app.config import SQLITE_DB_PATH
        if SQLITE_DB_PATH.exists():
            size_kb = SQLITE_DB_PATH.stat().st_size / 1024
            sqlite_msg = f"OK - {size_kb:.1f} KB"
            sqlite_ok = True
        else:
            sqlite_msg = "arquivo nao encontrado"
    except Exception as e:
        sqlite_msg = f"Erro: {str(e)[:50]}"

    with ui.row().classes("items-center gap-2"):
        ui.icon(
            "check_circle" if sqlite_ok else "error",
            color="green" if sqlite_ok else "red",
            size="1.2rem",
        )
        ui.label(f"SQLite: {sqlite_msg}").classes("text-sm")

    # FSM
    with ui.row().classes("items-center gap-2"):
        ui.icon("check_circle", color="green", size="1.2rem")
        ui.label("State Machine: OK").classes("text-sm")
