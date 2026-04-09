# projeto_winner/ui/pages/study.py
"""
Pagina de Estudo — Fase 2: seletor de materia alimentado pelo banco.
O motor de questoes sera implementado na Fase 3.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from nicegui import ui
from core.knowledge.rag_engine import RagEngine
from core.concurso.service import ConcursoService, NenhumConcursoAtivoError


def render_study(session_factory, fsm, rag_engine: RagEngine):
    with ui.column().classes("w-full gap-4"):

        # Cabeçalho
        with ui.row().classes("w-full items-center justify-between"):
            ui.label("Módulo de Questões").classes(
                "text-2xl font-bold text-blue-900"
            )
            ui.icon("quiz", size="2.5rem", color="blue")

        ui.separator()

        # Carrega matérias do concurso ativo
        materias_p1 = []
        materias_p2 = []
        concurso_nome = "Concurso"

        try:
            with session_factory() as db:
                svc = ConcursoService(db)
                concurso_nome = svc.get_concurso_ativo().nome
                materias_p1 = svc.get_materias_do_ativo(prova="P1")
                materias_p2 = svc.get_materias_do_ativo(prova="P2")
        except NenhumConcursoAtivoError:
            ui.label("⚠️ Nenhum concurso ativo. Configure um concurso primeiro.") \
                .classes("text-red-600 font-semibold")
            return

        # Monta opções agrupadas por prova
        opcoes: dict[str, list[str]] = {
            "P1 — Conhecimentos Gerais": [
                m.materia_display for m in materias_p1
            ],
            "P2 — Conhecimentos Específicos": [
                m.materia_display for m in materias_p2
            ],
        }

        # Mapeia display -> materia_nome (normalizado para Qdrant)
        display_to_nome: dict[str, str] = {
            m.materia_display: m.materia_nome
            for m in materias_p1 + materias_p2
        }

        todas_displays = [m.materia_display for m in materias_p1 + materias_p2]

        ui.label("Selecione a Matéria").classes(
            "text-lg font-semibold text-gray-700"
        )
        ui.label(concurso_nome).classes("text-sm text-gray-400 -mt-2")

        selected_prova = {"value": list(opcoes.keys())[0]}
        selected_display = {"value": todas_displays[0] if todas_displays else ""}

        with ui.row().classes("w-full gap-4 flex-wrap items-start"):

            # Seletor de prova
            with ui.column().classes("gap-2 min-w-64"):
                ui.label("Prova:").classes("text-sm text-gray-600 font-medium")
                prova_select = ui.select(
                    options=list(opcoes.keys()),
                    value=selected_prova["value"],
                ).classes("w-full")

            # Seletor de matéria
            with ui.column().classes("gap-2 min-w-64"):
                ui.label("Matéria:").classes(
                    "text-sm text-gray-600 font-medium"
                )
                subject_select = ui.select(
                    options=opcoes[selected_prova["value"]],
                    value=selected_display["value"],
                ).classes("w-full")

                # Atualiza matérias ao mudar prova
        def on_prova_change(e):
            value = e.args  # ✅ GenericEventArguments usa .args
            selected_prova["value"] = value
            new_subjects = opcoes.get(value, [])
            subject_select.options = new_subjects
            if new_subjects:
                subject_select.value = new_subjects[0]
                selected_display["value"] = new_subjects[0]
            subject_select.update()

        prova_select.on("update:model-value", on_prova_change)

        def on_subject_change(e):
            selected_display["value"] = e.args  # ✅

        subject_select.on("update:model-value", on_subject_change)


        ui.separator()

        # Painel de info da matéria selecionada
        info_panel = ui.column().classes("w-full gap-3")

        async def show_subject_info():
            info_panel.clear()
            display = selected_display["value"]
            nome = display_to_nome.get(display, display)

            with info_panel:
                with ui.row().classes("items-center gap-2"):
                    ui.spinner(size="sm", color="blue")
                    ui.label(
                        f"Carregando info de '{display}'..."
                    ).classes("text-sm text-gray-500")

            # Busca contagem de chunks no Qdrant
            chunks = 0
            if rag_engine._store.is_ready:
                counts = await rag_engine._store.get_subjects_count()
                chunks = counts.get(nome, 0)

            info_panel.clear()
            with info_panel:
                _render_subject_info(display, nome, chunks, fsm)

        ui.button(
            "Ver detalhes da matéria",
            icon="info",
            on_click=show_subject_info,
        ).props("color=primary outline")

        ui.separator()

        # Placeholder do Exercise Engine
        with ui.card().classes("w-full"):
            with ui.card_section().classes("items-center text-center gap-4"):
                ui.icon("construction", size="3rem", color="blue")
                ui.label(
                    "Motor de Questões — Fase 3"
                ).classes("text-lg font-semibold text-gray-600")
                ui.label(
                    "A geração e exibição de questões será "
                    "implementada na próxima fase."
                ).classes("text-sm text-gray-400")

                with ui.row().classes("gap-2 flex-wrap justify-center mt-2"):
                    for feature in [
                        "Geração via LLM + RAG",
                        "Anti-repetição (SHA256)",
                        "Spaced Repetition SM-2",
                        "Múltipla escolha e C/E",
                        "Feedback com justificativa",
                    ]:
                        ui.badge(feature, color="blue").classes("text-xs")


def _render_subject_info(display: str, nome: str, chunks: int, fsm):
    """Exibe painel de informações da matéria selecionada."""
    with ui.card().classes("w-full border-l-4 border-blue-600"):
        with ui.card_section():
            with ui.row().classes(
                "w-full items-center justify-between flex-wrap gap-4"
            ):
                # Info da matéria
                with ui.column().classes("gap-1"):
                    ui.label(display).classes(
                        "text-xl font-bold text-blue-900"
                    )
                    ui.label(nome).classes("text-xs text-gray-400")

                # Métricas
                with ui.row().classes("gap-6"):
                    with ui.column().classes("items-center"):
                        ui.label(
                            f"{chunks:,}" if chunks > 0 else "—"
                        ).classes("text-2xl font-bold text-teal-700")
                        ui.label("chunks").classes("text-xs text-gray-400")

                    with ui.column().classes("items-center"):
                        ui.label("0").classes(
                            "text-2xl font-bold text-blue-700"
                        )
                        ui.label("questões geradas").classes(
                            "text-xs text-gray-400"
                        )

                    with ui.column().classes("items-center"):
                        ui.label("0%").classes(
                            "text-2xl font-bold text-green-700"
                        )
                        ui.label("taxa de acerto").classes(
                            "text-xs text-gray-400"
                        )

            # Status RAG
            if chunks > 0:
                ui.label(
                    f"Base de conhecimento disponível: "
                    f"{chunks:,} trechos indexados para esta matéria."
                ).classes("text-sm text-green-700 mt-2")
            else:
                ui.label(
                    "Qdrant ainda carregando ou matéria sem chunks "
                    "indexados. Tente novamente em instantes."
                ).classes("text-sm text-orange-600 mt-2")
