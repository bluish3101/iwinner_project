# projeto_winner/core/knowledge/subject_normalizer.py
r"""
Normalizador de nomes de materias.

Historico de atualizacoes:
  v1.0 - versao inicial
  v1.1 - adicao de novos fragmentos por area
  v1.2 - 2026-02-25: adicao de 53 padroes identificados via check_outros_all.py
         (zero pontos como 'Outros' no Qdrant apos fix_outros_definitivo.py)
"""

import re
import unicodedata
from functools import lru_cache


_FRAGMENT_MAP: list[tuple[str, str]] = [

    # --- LINGUA PORTUGUESA ---
    ("lingua_portuguesa",                   "Lingua Portuguesa"),
    ("portugues",                           "Lingua Portuguesa"),
    ("redacao_oficial",                     "Lingua Portuguesa"),
    ("gramatica",                           "Lingua Portuguesa"),
    ("interpretacao_texto",                 "Lingua Portuguesa"),
    ("coesao",                              "Lingua Portuguesa"),
    ("coerencia",                           "Lingua Portuguesa"),
    ("tipologia",                           "Lingua Portuguesa"),
    ("tipologias",                          "Lingua Portuguesa"),
    ("generos_textuais",                    "Lingua Portuguesa"),
    ("sintaxe",                             "Lingua Portuguesa"),
    ("fonetica",                            "Lingua Portuguesa"),
    ("acentuacao",                          "Lingua Portuguesa"),
    ("ortografia",                          "Lingua Portuguesa"),
    ("concordancia",                        "Lingua Portuguesa"),
    ("regencia",                            "Lingua Portuguesa"),
    ("crase",                               "Lingua Portuguesa"),
    ("pontuacao",                           "Lingua Portuguesa"),
    ("formacao_de_palavras",                "Lingua Portuguesa"),
    ("formacao_palavras",                   "Lingua Portuguesa"),
    ("estrutura_e_processos",               "Lingua Portuguesa"),
    ("compreensao_e_interpretacao",         "Lingua Portuguesa"),
    ("compreensao",                         "Lingua Portuguesa"),
    ("interpretacao_de_textos",             "Lingua Portuguesa"),
    ("nocoes_de_fonetica",                  "Lingua Portuguesa"),
    # v1.2 ↓
    ("classes_de_palavras",                 "Lingua Portuguesa"),
    ("classes_i",                           "Lingua Portuguesa"),
    ("classes_ii",                          "Lingua Portuguesa"),
    ("classes_iii",                         "Lingua Portuguesa"),
    ("classes_iv",                          "Lingua Portuguesa"),
    ("colocacao_pronominal",                "Lingua Portuguesa"),
    ("correlacao_verbal",                   "Lingua Portuguesa"),
    ("vozes_verbais",                       "Lingua Portuguesa"),
    ("semantica",                           "Lingua Portuguesa"),
    ("variacao_linguistica",                "Lingua Portuguesa"),
    ("figuras_de_linguagem",                "Lingua Portuguesa"),
    ("figuras_de_estilo",                   "Lingua Portuguesa"),

    # --- LINGUA INGLESA ---
    ("lingua_inglesa",                      "Lingua Inglesa"),
    ("ingles",                              "Lingua Inglesa"),
    ("english",                             "Lingua Inglesa"),
    ("idiomas",                             "Lingua Inglesa"),
    ("discursos",                           "Lingua Inglesa"),
    ("numerais",                            "Lingua Inglesa"),
    ("questions_tags",                      "Lingua Inglesa"),
    ("tempos_verbais",                      "Lingua Inglesa"),
    ("verbos_frasais",                      "Lingua Inglesa"),
    ("adjetivos",                           "Lingua Inglesa"),
    ("adverbios",                           "Lingua Inglesa"),
    ("prefixos",                            "Lingua Inglesa"),
    ("sufixos",                             "Lingua Inglesa"),
    ("conjuncoes",                          "Lingua Inglesa"),
    ("auxiliares_e_modais",                 "Lingua Inglesa"),
    ("substantivos",                        "Lingua Inglesa"),
    ("artigos",                             "Lingua Inglesa"),
    ("pronomes_e_preposicoes",              "Lingua Inglesa"),
    # v1.2 ↓
    ("presente_passado_e_futuro",           "Lingua Inglesa"),
    ("quantificadores",                     "Lingua Inglesa"),

    # --- RACIOCINIO LOGICO ---
    ("raciocinio_logico",                   "Raciocinio Logico"),
    ("logica",                              "Raciocinio Logico"),
    ("matematica_logica",                   "Raciocinio Logico"),
    ("matematica",                          "Raciocinio Logico"),
    ("estatistica",                         "Raciocinio Logico"),
    ("probabilidade",                       "Raciocinio Logico"),
    ("diagramas_logicos",                   "Raciocinio Logico"),
    ("operador_condicional",                "Raciocinio Logico"),
    ("operadores_logicos",                  "Raciocinio Logico"),
    ("analise_combinatoria",                "Raciocinio Logico"),
    ("raciocinio_sequencial",               "Raciocinio Logico"),
    ("raciocinio_analitico",                "Raciocinio Logico"),
    ("orientacao_temporal",                 "Raciocinio Logico"),
    ("orientacao_espacial",                 "Raciocinio Logico"),
    ("equacoes_do",                         "Raciocinio Logico"),
    # v1.2 ↓
    ("binomio_de_newton",                   "Raciocinio Logico"),
    ("binomio",                             "Raciocinio Logico"),
    ("progressao",                          "Raciocinio Logico"),
    ("geometria",                           "Raciocinio Logico"),
    ("trigonometria",                       "Raciocinio Logico"),

    # --- DIREITO CONSTITUCIONAL ---
    ("direito_constitucional",              "Direito Constitucional"),
    ("constitucional",                      "Direito Constitucional"),
    ("constituicao",                        "Direito Constitucional"),
    ("direitos_fundamentais",               "Direito Constitucional"),
    ("organizacao_estado",                  "Direito Constitucional"),
    ("direitos_e_deveres",                  "Direito Constitucional"),
    ("poder_judiciario",                    "Direito Constitucional"),
    ("poder_legislativo",                   "Direito Constitucional"),
    ("poder_executivo",                     "Direito Constitucional"),
    ("poder_constituinte",                  "Direito Constitucional"),
    ("funcoes_essenciais",                  "Direito Constitucional"),
    ("defesa_do_estado",                    "Direito Constitucional"),
    ("ordem_economica",                     "Direito Constitucional"),
    ("ordem_financeira",                    "Direito Constitucional"),
    ("principios_fundamentais",             "Direito Constitucional"),
    ("reparticao_de_competencias",          "Direito Constitucional"),
    ("reparticao_competencias",             "Direito Constitucional"),
    ("teoria_geral_dos_direitos",           "Direito Constitucional"),
    ("nacionalidade",                       "Direito Constitucional"),
    # v1.2 ↓
    ("direitos_e_garantias_fundamentais",   "Direito Constitucional"),
    ("direitos_sociais",                    "Direito Constitucional"),
    ("direitos_politicos",                  "Direito Constitucional"),
    ("partidos_politicos",                  "Direito Constitucional"),
    ("processo_legislativo",                "Direito Constitucional"),
    ("titulo_i",                            "Direito Constitucional"),
    ("titulo_ii",                           "Direito Constitucional"),
    ("titulo_iii",                          "Direito Constitucional"),
    ("titulo_iv",                           "Direito Constitucional"),
    ("titulo_v",                            "Direito Constitucional"),
    ("tributacao_e_orcamento",              "Direito Constitucional"),
    ("organizacao_do_distrito_federal",     "Direito Constitucional"),
    ("distrito_federal",                    "Direito Constitucional"),

    # --- DIREITO ADMINISTRATIVO ---
    ("direito_administrativo",              "Direito Administrativo"),
    ("administrativo",                      "Direito Administrativo"),
    ("licitacao",                           "Direito Administrativo"),
    ("contrato_administrativo",             "Direito Administrativo"),
    ("ato_administrativo",                  "Direito Administrativo"),
    ("improbidade",                         "Direito Administrativo"),
    ("lei_8112",                            "Direito Administrativo"),
    ("lei_8666",                            "Direito Administrativo"),
    ("lei_14133",                           "Direito Administrativo"),

    # --- ADMINISTRACAO PUBLICA ---
    ("administracao_publica",               "Administracao Publica"),
    ("gestao_publica",                      "Administracao Publica"),
    ("planejamento_estrategico",            "Administracao Publica"),
    ("gestao_pessoas",                      "Administracao Publica"),
    ("gestao_processos",                    "Administracao Publica"),
    ("orgaos_publicos",                     "Administracao Publica"),
    # v1.2 ↓
    ("gestao_de_risco",                     "Administracao Publica"),
    ("gestao_risco",                        "Administracao Publica"),
    ("risco_no_setor_publico",              "Administracao Publica"),

    # --- CONTROLE EXTERNO ---
    ("controle_externo",                    "Controle Externo"),
    ("tcu",                                 "Controle Externo"),
    ("tribunal_contas",                     "Controle Externo"),
    ("fiscalizacao",                        "Controle Externo"),
    ("auditoria_governamental",             "Controle Externo"),
    ("vade.mecum",                          "Controle Externo"),
    ("vade_mecum",                          "Controle Externo"),
    ("lei_8443",                            "Controle Externo"),
    ("riscos",                              "Controle Externo"),
    ("nbasp",                               "Controle Externo"),
    ("nbaspas",                             "Controle Externo"),
    ("intosai",                             "Controle Externo"),
    ("coso",                                "Controle Externo"),
    ("governanca_no_setor",                 "Controle Externo"),
    ("controles_internos",                  "Controle Externo"),
    ("normas_da_intosai",                   "Controle Externo"),

    # --- BANCO DE DADOS ---
    ("banco_de_dados",                      "Banco de Dados"),
    ("banco_dados",                         "Banco de Dados"),
    ("sql",                                 "Banco de Dados"),
    ("sgbd",                                "Banco de Dados"),
    ("oracle",                              "Banco de Dados"),
    ("postgresql",                          "Banco de Dados"),
    ("mysql",                               "Banco de Dados"),
    ("nosql",                               "Banco de Dados"),
    ("mongodb",                             "Banco de Dados"),
    ("data_warehouse",                      "Banco de Dados"),
    ("modelagem_dados",                     "Banco de Dados"),
    ("er_diagram",                          "Banco de Dados"),
    ("bancos_relacionais",                  "Banco de Dados"),

    # --- ANALISE DE DADOS ---
    ("analise_dados",                       "Analise de Dados"),
    ("data_science",                        "Analise de Dados"),
    ("machine_learning",                    "Analise de Dados"),
    ("inteligencia_artificial",             "Analise de Dados"),
    ("big_data",                            "Analise de Dados"),
    ("python_dados",                        "Analise de Dados"),
    ("bi_business",                         "Analise de Dados"),
    ("business_intelligence",               "Analise de Dados"),
    ("power_bi",                            "Analise de Dados"),
    ("tableau",                             "Analise de Dados"),
    ("analise_de_informacoes",              "Analise de Dados"),
    ("mineracao_de_dados",                  "Analise de Dados"),
    ("mineracao",                           "Analise de Dados"),
    # v1.2 ↓
    ("data_mining",                         "Analise de Dados"),
    ("ferramentas_etl",                     "Analise de Dados"),
    ("etl",                                 "Analise de Dados"),
    ("olap",                                "Analise de Dados"),
    ("linguagem_natural",                   "Analise de Dados"),
    ("visao_computacional",                 "Analise de Dados"),
    ("series_temporais",                    "Analise de Dados"),
    ("gestao_conhecimento",                 "Analise de Dados"),
    ("gestao_do_conhecimento",              "Analise de Dados"),
    ("modelagem_de_dados",                  "Analise de Dados"),
    ("analise_exploratoria",                "Analise de Dados"),
    ("powerbi",                             "Analise de Dados"),
    ("python",                              "Analise de Dados"),

    # --- REDES E SEGURANCA ---
    ("redes",                               "Redes e Seguranca"),
    ("seguranca",                           "Redes e Seguranca"),
    ("ciberseguranca",                      "Redes e Seguranca"),
    ("firewall",                            "Redes e Seguranca"),
    ("criptografia",                        "Redes e Seguranca"),
    ("vpn",                                 "Redes e Seguranca"),
    ("tcp_ip",                              "Redes e Seguranca"),
    ("protocolo",                           "Redes e Seguranca"),
    ("ids_ips",                             "Redes e Seguranca"),
    ("iso_27001",                           "Redes e Seguranca"),
    ("nist",                                "Redes e Seguranca"),
    ("lgpd",                                "Redes e Seguranca"),
    ("tipos_de_ataques",                    "Redes e Seguranca"),
    ("ataques",                             "Redes e Seguranca"),
    ("enderecamento_ipv6",                  "Redes e Seguranca"),
    ("enderecamento_ipv4",                  "Redes e Seguranca"),
    ("tcp_udp",                             "Redes e Seguranca"),
    ("normativos_iso",                      "Redes e Seguranca"),
    ("assinatura_e_certificacao",           "Redes e Seguranca"),
    ("certificacao_digital",                "Redes e Seguranca"),
    # v1.2 ↓
    ("nbr_iso",                             "Redes e Seguranca"),
    ("iso_iec",                             "Redes e Seguranca"),
    ("27001",                               "Redes e Seguranca"),
    ("legislacoes_e_normas",                "Redes e Seguranca"),

    # --- GOVERNANCA DE TI ---
    ("governanca_ti",                       "Governanca de TI"),
    ("governanca",                          "Governanca de TI"),
    ("cobit",                               "Governanca de TI"),
    ("itil",                                "Governanca de TI"),
    ("iso_20000",                           "Governanca de TI"),
    ("iso_38500",                           "Governanca de TI"),
    ("pdti",                                "Governanca de TI"),
    ("ti_estrategica",                      "Governanca de TI"),
    ("gerenciamento_de_servicos",           "Governanca de TI"),
    ("gerenciamento_servicos",              "Governanca de TI"),
    ("governo_eletronico",                  "Governanca de TI"),
    ("governo_digital",                     "Governanca de TI"),

    # --- ENGENHARIA DE SOFTWARE ---
    ("engenharia_software",                 "Engenharia de Software"),
    ("desenvolvimento",                     "Engenharia de Software"),
    ("agil",                                "Engenharia de Software"),
    ("scrum",                               "Engenharia de Software"),
    ("devops",                              "Engenharia de Software"),
    ("uml",                                 "Engenharia de Software"),
    ("design_pattern",                      "Engenharia de Software"),
    ("arquitetura_software",                "Engenharia de Software"),
    ("microsservico",                       "Engenharia de Software"),
    ("api_rest",                            "Engenharia de Software"),
    ("testes_software",                     "Engenharia de Software"),
    ("pmbok",                               "Engenharia de Software"),
    ("cmmi",                                "Engenharia de Software"),
    ("metodos_ageis",                       "Engenharia de Software"),
    # v1.2 ↓
    ("servidores_java",                     "Engenharia de Software"),
    ("java_ee",                             "Engenharia de Software"),
    ("balanceamento_de_carga",              "Engenharia de Software"),
    ("balanceamento_carga",                 "Engenharia de Software"),
    ("disponibilidade",                     "Engenharia de Software"),
    ("mps_br",                              "Engenharia de Software"),
    ("mps.br",                              "Engenharia de Software"),

    # --- AUDITORIA DE TI ---
    ("auditoria_ti",                        "Auditoria de TI"),
    ("auditoria_sistemas",                  "Auditoria de TI"),
    ("controles_ti",                        "Auditoria de TI"),
    ("cobit_auditoria",                     "Auditoria de TI"),
    # v1.2 ↓
    ("comunicacao_dos_resultados",          "Auditoria de TI"),
    ("relatorios_de_auditoria",             "Auditoria de TI"),
    ("exame_e_avaliacao",                   "Auditoria de TI"),
    ("controle_interno",                    "Auditoria de TI"),
    ("materialidade",                       "Auditoria de TI"),
    ("risco_inerente",                      "Auditoria de TI"),
    ("risco_de_controle",                   "Auditoria de TI"),
    ("risco_de_deteccao",                   "Auditoria de TI"),
    ("risco_de_auditoria",                  "Auditoria de TI"),
    ("resolucao_de_provas",                 "Auditoria de TI"),

    # --- INFRAESTRUTURA ---
    ("infraestrutura",                      "Infraestrutura"),
    ("cloud",                               "Infraestrutura"),
    ("aws",                                 "Infraestrutura"),
    ("azure",                               "Infraestrutura"),
    ("linux",                               "Infraestrutura"),
    ("windows_server",                      "Infraestrutura"),
    ("virtualizacao",                       "Infraestrutura"),
    ("containers",                          "Infraestrutura"),
    ("docker",                              "Infraestrutura"),
    ("kubernetes",                          "Infraestrutura"),
    ("backup",                              "Infraestrutura"),
    ("servidores_windows",                  "Infraestrutura"),
    ("datacenter",                          "Infraestrutura"),
]


# ============================================================
# AGRUPAMENTO POR AREA (para UI)
# ============================================================
AREAS: dict[str, list[str]] = {
    "Conhecimentos Basicos (P1)": [
        "Lingua Portuguesa",
        "Lingua Inglesa",
        "Raciocinio Logico",
        "Direito Constitucional",
        "Direito Administrativo",
        "Administracao Publica",
        "Controle Externo",
    ],
    "Conhecimentos Especificos TI (P2)": [
        "Banco de Dados",
        "Analise de Dados",
        "Redes e Seguranca",
        "Governanca de TI",
        "Engenharia de Software",
        "Auditoria de TI",
        "Infraestrutura",
    ],
}

ALL_SUBJECTS: list[str] = [
    s for subjects in AREAS.values() for s in subjects
]


@lru_cache(maxsize=4096)
def normalize_subject(raw_name: str) -> str:
    """
    Converte nome tecnico do arquivo .md para nome humano da materia.

    Pipeline de normalizacao:
      1. lowercase
      2. remove acentos (NFD)
      3. remove extensao do arquivo (.md, .pdf, etc.)
      4. substitui hifens e espacos por underscore
      5. remove prefixo 'aula_N_'
      6. remove numeracao inicial '1._', '10._', etc.
      7. busca por fragmento no _FRAGMENT_MAP
    """
    if not raw_name:
        return "Outros"

    normalized = raw_name.lower()

    # Remove acentos
    normalized = unicodedata.normalize("NFD", normalized)
    normalized = "".join(c for c in normalized if unicodedata.category(c) != "Mn")

    # Remove extensao
    normalized = re.sub(r'\.(md|pdf|txt|docx?)$', '', normalized)

    # Normaliza separadores
    normalized = normalized.replace('-', '_').replace(' ', '_')

    # Remove prefixos de aula e numeracao
    normalized = re.sub(r'aula_\d+_?', '', normalized)
    normalized = re.sub(r'^\d+\._?', '', normalized)

    # Remove underscores multiplos
    normalized = re.sub(r'_+', '_', normalized).strip('_')

    for fragment, human_name in _FRAGMENT_MAP:
        if fragment in normalized:
            return human_name

    return "Outros"


def get_subjects_for_area(area: str) -> list[str]:
    return AREAS.get(area, [])


def get_area_for_subject(subject: str) -> str:
    for area, subjects in AREAS.items():
        if subject in subjects:
            return area
    return "Outros"


def get_all_areas() -> list[str]:
    return list(AREAS.keys())
