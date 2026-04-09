# projeto_winner/app/main.py

r"""
Entry point do Projeto Winner.

Para executar:
  uv run python app/main.py
"""

import sys
import asyncio
from pathlib import Path

# Windows + Python 3.13: usar SelectorEventLoop para evitar bugs
# do ProactorEventLoop com ThreadPoolExecutor e I/O de disco (RocksDB/Qdrant)
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nicegui import ui, app as nicegui_app
from loguru import logger

from app.config import (
    ensure_directories,
    QDRANT_HOST,
    QDRANT_PORT,
    QDRANT_COLLECTION_NAME,
)
from app.state_machine import AppStateMachine
from core.persistence.database import init_database
from core.knowledge.vector_store import VectorStore
from ui.pages.ingestion import render_ingestion
from core.knowledge.rag_engine import RagEngine
from ui.theme import NICEGUI_THEME, COLORS
from ui.pages.home import render_home
from ui.pages.study import render_study
from ui.pages.simulation import render_simulation
from ui.pages.essay import render_essay


# ============================================================
# INICIALIZACAO SINCRONA (SQLite — rapido)
# ============================================================
ensure_directories()
SessionFactory = init_database()
_fsm = AppStateMachine()
logger.info("SQLite e FSM inicializados.")

# ============================================================
# INSTANCIAS GLOBAIS (ainda nao inicializadas)
# ============================================================
_vector_store = VectorStore()
_rag_engine = RagEngine(_vector_store)


# ============================================================
# STARTUP ASYNC — inicializa Qdrant apos servidor subir
# ============================================================

@nicegui_app.on_startup
async def startup():
    """
    Dispara inicializacao do Qdrant em thread daemon.
    Retorna IMEDIATAMENTE — nao bloqueia o NiceGUI.
    """
    logger.info("Iniciando VectorStore em background...")
    _vector_store.start_background_init(
    host=QDRANT_HOST,
    port=QDRANT_PORT,
    collection_name=QDRANT_COLLECTION_NAME,
)
    # Nao aguarda — o NiceGUI ja esta disponivel
    # O indicador no header faz polling ate ficar pronto

@nicegui_app.on_shutdown
async def shutdown():
    """Fecha o cliente Qdrant corretamente ao encerrar."""
    try:
        await _vector_store.close()
    except Exception:
        pass
    logger.info("VectorStore encerrado.")


# ============================================================
# FOOTER
# ============================================================

def _render_footer():
    with ui.footer().classes("text-center py-2 bg-blue-900"):
        ui.label(
            "Projeto Winner v3.0 - Preparacao TCU 2025"
        ).classes("text-xs text-white opacity-60")


# ============================================================
# LAYOUT
# ============================================================

def create_layout():
    ui.colors(**NICEGUI_THEME)

    with ui.header().classes(
        "items-center justify-between px-6 py-2 shadow-lg bg-blue-900"
    ):
        with ui.row().classes("items-center gap-3"):
            ui.icon("emoji_events", size="2rem").style("color: #c9a84c")
            with ui.column().classes("gap-0"):
                ui.label("Projeto Winner").classes(
                    "text-xl font-bold text-white"
                )
                ui.label("TCU 2025 - Auditor Federal TI").classes(
                    "text-xs text-white opacity-60"
                )

        with ui.row().classes("items-center gap-1"):
            ui.button(
                "Inicio", icon="home",
                on_click=lambda: ui.navigate.to("/"),
            ).props("flat color=white size=sm")
            ui.button(
                "Questoes", icon="quiz",
                on_click=lambda: ui.navigate.to("/study"),
            ).props("flat color=white size=sm")
            ui.button(
                "Simulado", icon="assignment",
                on_click=lambda: ui.navigate.to("/simulation"),
            ).props("flat color=white size=sm")
            ui.button(
                "Redacao", icon="create",
                on_click=lambda: ui.navigate.to("/essay"),
            ).props("flat color=white size=sm")
            ui.button(
                "Chat", icon="chat",
                on_click=lambda: ui.navigate.to("/chat"),
            ).props("flat color=white size=sm")
            ui.button(
                "Ingestão", icon="cloud_upload",
                on_click=lambda: ui.navigate.to("/ingestion"),
            ).props("flat color=white size=sm")

         

        # Indicador de status Qdrant no header
        with ui.row().classes("items-center gap-1"):
            status_icon = ui.icon("circle", size="0.6rem", color="yellow")
            status_label = ui.label("Carregando...").classes(
                "text-xs text-yellow-300 font-mono"
            )

        async def update_header_status():
            # Polling simples ate o Qdrant ficar pronto
            for _ in range(30):   # tenta por ate 30s
                await asyncio.sleep(1)
                if _vector_store.is_ready:
                    status_icon.props("color=green-4")
                    status_label.text = "RAG Pronto"
                    status_label.classes(
                        remove="text-yellow-300",
                        add="text-green-300",
                    )
                    return
            # Timeout
            status_icon.props("color=red-4")
            status_label.text = "Sem RAG"
            status_label.classes(
                remove="text-yellow-300",
                add="text-red-300",
            )

        ui.timer(0.1, update_header_status, once=True)


# ============================================================
# PAGINAS
# ============================================================

@ui.page("/")
def page_home():
    create_layout()
    with ui.column().classes("w-full max-w-5xl mx-auto p-6"):
        try:
            render_home(
                session_factory=SessionFactory,
                fsm=_fsm,
                vector_store=_vector_store,
            )
        except Exception as ex:
            import traceback
            ui.label(f"ERRO: {ex}").classes("text-red-600 font-bold")
            ui.label(traceback.format_exc()).classes("text-xs font-mono whitespace-pre")
    _render_footer()



@ui.page("/study")
def page_study():
    create_layout()
    with ui.column().classes("w-full max-w-5xl mx-auto p-6"):
        try:
            render_study(
                session_factory=SessionFactory,
                fsm=_fsm,
                rag_engine=_rag_engine,
            )
        except Exception as ex:
            import traceback
            ui.label(f"ERRO: {ex}").classes("text-red-600 font-bold")
            ui.label(traceback.format_exc()).classes("text-xs font-mono whitespace-pre")
    _render_footer()


@ui.page("/simulation")
def page_simulation():
    create_layout()
    with ui.column().classes("w-full max-w-5xl mx-auto p-6"):
        render_simulation(session_factory=SessionFactory, fsm=_fsm)
    _render_footer()


@ui.page("/essay")
def page_essay():
    create_layout()
    with ui.column().classes("w-full max-w-5xl mx-auto p-6"):
        render_essay(session_factory=SessionFactory, fsm=_fsm)
    _render_footer()

@ui.page("/ingestion")
def page_ingestion():
    create_layout()
    with ui.column().classes("w-full max-w-5xl mx-auto p-6"):
        try:
            render_ingestion()
        except Exception as ex:
            import traceback
            ui.label(f"ERRO: {ex}").classes("text-red-600 font-bold")
            ui.label(traceback.format_exc()).classes("text-xs font-mono whitespace-pre")
    _render_footer()


@ui.page("/chat")
def page_chat():
    create_layout()
    with ui.column().classes("w-full max-w-5xl mx-auto p-6"):
        with ui.column().classes(
            "w-full items-center justify-center gap-6 py-16"
        ):
            ui.icon("chat", size="5rem", color="purple")
            ui.label("Modulo de Chat").classes(
                "text-2xl font-bold text-purple-800"
            )
            ui.label(
                "Sera implementado na Fase 4 - LLM Orchestrator."
            ).classes("text-gray-500 text-center")
    _render_footer()


# ============================================================
# PONTO DE ENTRADA
# ============================================================

if __name__ in {"__main__", "__mp_main__"}:
    logger.info("Iniciando servidor NiceGUI...")
    ui.run(
        title="Projeto Winner",
        host="127.0.0.1",
        port=8080,
        reload=False,
        show=True,
        favicon="🏆",
    )