# projeto_winner/ui/pages/essay.py

"""
Pagina de Redacao — Placeholder para a Fase 5.
"""

from nicegui import ui


def render_essay(session_factory, fsm):
    """Placeholder da pagina de redacao."""
    with ui.column().classes("w-full items-center justify-center gap-6 py-16"):
        ui.icon("create", size="5rem", color="amber")
        ui.label("Modulo de Redacao").classes(
            "text-2xl font-bold text-amber-800"
        )
        ui.label(
            "Este modulo sera implementado na Fase 5 — Essay Engine."
        ).classes("text-gray-500 text-center")
        with ui.card().classes("max-w-md"):
            with ui.card_section():
                ui.label("O que estara disponivel:").classes(
                    "font-semibold mb-2"
                )
                for feature in [
                    "Geracao de temas por LLM com textos motivadores",
                    "Editor de texto com contagem de palavras",
                    "Correcao por 3 LLMs diferentes em paralelo",
                    "Consolidacao de nota por LLM dedicado",
                    "Criterios Cebraspe (conteudo, estrutura, linguagem)",
                    "Feedback detalhado e pontos de melhoria",
                    "Historico de redacoes com evolucao de nota",
                ]:
                    with ui.row().classes("items-center gap-2"):
                        ui.icon("check", color="green", size="1rem")
                        ui.label(feature).classes("text-sm")
