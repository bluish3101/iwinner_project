# projeto_winner/ui/pages/simulation.py

"""
Pagina de Simulados — Placeholder para a Fase 6.
"""

from nicegui import ui


def render_simulation(session_factory, fsm):
    """Placeholder da pagina de simulados."""
    with ui.column().classes("w-full items-center justify-center gap-6 py-16"):
        ui.icon("assignment", size="5rem", color="green")
        ui.label("Modulo de Simulados").classes(
            "text-2xl font-bold text-green-800"
        )
        ui.label(
            "Este modulo sera implementado na Fase 6 — Simulation Engine."
        ).classes("text-gray-500 text-center")
        with ui.card().classes("max-w-md"):
            with ui.card_section():
                ui.label("O que estara disponivel:").classes(
                    "font-semibold mb-2"
                )
                for feature in [
                    "Simulado completo (P1, P2, P3) com edital TCU",
                    "Timer regressivo em tempo real",
                    "Navegacao livre entre questoes",
                    "Marcacao de questoes para revisao",
                    "Estrategia Cebraspe (desconto por erro)",
                    "Relatorio detalhado pos-simulado",
                    "Comparativo de evolucao entre simulados",
                ]:
                    with ui.row().classes("items-center gap-2"):
                        ui.icon("check", color="green", size="1rem")
                        ui.label(feature).classes("text-sm")
