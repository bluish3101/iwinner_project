# projeto_winner/ui/theme.py

"""
Tema visual global do Projeto Winner.
Centraliza cores, tamanhos e estilos para consistencia.
Baseado em Quasar/Tailwind (NiceGUI 3.0).
"""

# ============================================================
# PALETA DE CORES
# ============================================================
COLORS = {
    # Primaria (azul escuro TCU)
    "primary": "#1a3a5c",
    "primary_light": "#2e5f8a",
    "primary_dark": "#0f2338",

    # Secundaria (dourado)
    "secondary": "#c9a84c",
    "secondary_light": "#d4b96a",
    "secondary_dark": "#a8892e",

    # Semanticas
    "success": "#2e7d32",
    "warning": "#f57f17",
    "error": "#c62828",
    "info": "#0277bd",

    # Neutras
    "background": "#f5f5f5",
    "surface": "#ffffff",
    "text_primary": "#212121",
    "text_secondary": "#757575",
    "divider": "#e0e0e0",

    # Especificas da aplicacao
    "correct": "#2e7d32",       # Verde: resposta correta
    "incorrect": "#c62828",     # Vermelho: resposta errada
    "blank": "#757575",         # Cinza: em branco
    "highlight": "#fff9c4",     # Amarelo: texto destacado
    "timer_ok": "#2e7d32",      # Timer normal
    "timer_warning": "#f57f17", # Timer < 20%
    "timer_critical": "#c62828",# Timer < 5%
}

# ============================================================
# CLASSES TAILWIND REUTILIZAVEIS
# ============================================================

# Layout
LAYOUT = {
    "page_container": "w-full max-w-5xl mx-auto p-4",
    "card": "w-full rounded-lg shadow-md",
    "card_header": "p-4 rounded-t-lg",
    "card_body": "p-4",
    "card_footer": "p-3 border-t border-gray-200",
}

# Tipografia
TYPOGRAPHY = {
    "page_title": "text-2xl font-bold text-gray-800",
    "section_title": "text-lg font-semibold text-gray-700",
    "body": "text-base text-gray-700",
    "caption": "text-sm text-gray-500",
    "badge": "text-xs font-medium px-2 py-1 rounded-full",
}

# Botoes
BUTTONS = {
    "primary": "bg-blue-900 text-white font-medium px-6 py-2 rounded",
    "secondary": "bg-yellow-600 text-white font-medium px-6 py-2 rounded",
    "success": "bg-green-700 text-white font-medium px-6 py-2 rounded",
    "danger": "bg-red-700 text-white font-medium px-6 py-2 rounded",
    "ghost": "text-blue-900 font-medium px-4 py-2 rounded border border-blue-900",
    "icon_only": "p-2 rounded-full hover:bg-gray-100",
}

# Badges de materia
SUBJECT_COLORS = {
    "Lingua Portuguesa": "bg-blue-100 text-blue-800",
    "Lingua Inglesa": "bg-indigo-100 text-indigo-800",
    "Raciocinio Logico": "bg-purple-100 text-purple-800",
    "Direito Constitucional": "bg-green-100 text-green-800",
    "Direito Administrativo": "bg-emerald-100 text-emerald-800",
    "Administracao Publica": "bg-teal-100 text-teal-800",
    "Controle Externo": "bg-cyan-100 text-cyan-800",
    "Banco de Dados": "bg-orange-100 text-orange-800",
    "Analise de Dados": "bg-amber-100 text-amber-800",
    "Redes e Seguranca": "bg-red-100 text-red-800",
    "Governanca de TI": "bg-rose-100 text-rose-800",
    "Engenharia de Software": "bg-pink-100 text-pink-800",
    "Auditoria de TI": "bg-fuchsia-100 text-fuchsia-800",
    "Infraestrutura": "bg-violet-100 text-violet-800",
    "default": "bg-gray-100 text-gray-800",
}


def get_subject_badge_class(materia: str) -> str:
    """Retorna classe CSS do badge para uma materia."""
    for key, css_class in SUBJECT_COLORS.items():
        if key.lower() in materia.lower():
            return css_class
    return SUBJECT_COLORS["default"]


# ============================================================
# NICEGUI THEME CONFIG
# ============================================================

NICEGUI_THEME = {
    "primary": COLORS["primary"],
    "secondary": COLORS["secondary"],
    "accent": COLORS["secondary"],
    "positive": COLORS["success"],
    "negative": COLORS["error"],
    "info": COLORS["info"],
    "warning": COLORS["warning"],
}
