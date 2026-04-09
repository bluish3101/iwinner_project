# projeto_winner/core/persistence/database.py

"""
Modelos SQLAlchemy do Projeto Winner.

Tabelas:
  questions           -> Banco de questoes geradas e validadas
  user_answers        -> Respostas do usuario + dados SM-2
  study_sessions      -> Sessoes de estudo
  essay_submissions   -> Redacoes submetidas e corrigidas
  simulation_results  -> Resultados de simulados
  exam_profiles       -> Perfis de edital por concurso
  chat_history        -> Historico de conversas
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    create_engine, Column, Integer, String, Float, Boolean,
    DateTime, Text, JSON, ForeignKey, Index, UniqueConstraint,
)
from sqlalchemy.orm import (
    DeclarativeBase, relationship, Session, sessionmaker,
)
from loguru import logger

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from app.config import SQLITE_DB_PATH, ensure_directories


# ============================================================
# BASE
# ============================================================

class Base(DeclarativeBase):
    pass


# ============================================================
# MODELOS
# ============================================================

class Question(Base):
    """
    Banco de questoes geradas e validadas.

    Cada questao possui:
    - Hash unico para prevenir duplicatas
    - Tipo: multipla_escolha ou certo_errado
    - Gabarito e justificativa
    - Rastreabilidade: qual chunk do Qdrant originou a questao
    - Metadados para SM-2 e Analytics
    """
    __tablename__ = "questions"

    id = Column(Integer, primary_key=True, autoincrement=True)

    # Identificacao unica
    question_hash = Column(String(64), unique=True, nullable=False,
                           index=True)

    # Conteudo
    enunciado = Column(Text, nullable=False)
    tipo = Column(String(20), nullable=False)
    # multipla_escolha: {"A": "...", "B": "...", "C": "...", "D": "...", "E": "..."}
    # certo_errado: null
    alternativas = Column(JSON, nullable=True)
    gabarito = Column(String(10), nullable=False)
    justificativa = Column(Text, nullable=True)

    # Classificacao
    materia = Column(String(200), nullable=False, index=True)
    topico = Column(String(200), nullable=True)
    concurso = Column(String(100), nullable=False,
                      default="TCU_2025_Auditor_TI", index=True)
    dificuldade = Column(String(20), nullable=False,
                         default="medio")  # facil, medio, dificil

    # Rastreabilidade (qual chunk originou esta questao)
    source_chunk_id = Column(String(200), nullable=True)
    source_qdrant_point_id = Column(Integer, nullable=True)
    source_text_preview = Column(String(500), nullable=True)

    # Controle
    gerada_por_llm = Column(String(50), nullable=True)
    validada = Column(Boolean, default=False, nullable=False)
    ativa = Column(Boolean, default=True, nullable=False)

    # Timestamps
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    updated_at = Column(DateTime, default=datetime.now,
                        onupdate=datetime.now)

    # Relacionamentos
    answers = relationship("UserAnswer", back_populates="question",
                           cascade="all, delete-orphan")

    def __repr__(self):
        return (
            f"Question(id={self.id}, tipo={self.tipo}, "
            f"materia={self.materia[:30]})"
        )


class UserAnswer(Base):
    """
    Respostas do usuario + dados para Spaced Repetition (SM-2).

    O algoritmo SM-2 usa:
    - repetitions: quantas vezes respondeu corretamente em sequencia
    - easiness_factor: fator de facilidade (inicia em 2.5)
    - interval: dias ate proxima revisao
    - next_review: data da proxima revisao
    """
    __tablename__ = "user_answers"

    id = Column(Integer, primary_key=True, autoincrement=True)

    # Relacionamentos
    question_id = Column(Integer, ForeignKey("questions.id"),
                         nullable=False, index=True)
    session_id = Column(Integer, ForeignKey("study_sessions.id"),
                        nullable=True, index=True)

    # Resposta
    resposta_usuario = Column(String(10), nullable=False)
    correta = Column(Boolean, nullable=False)
    tempo_resposta_segundos = Column(Float, nullable=True)

    # SM-2 (atualizados apos cada resposta)
    quality_rating = Column(Integer, nullable=False,
                            default=0)  # 0-5 (0=blackout, 5=perfeito)
    repetitions = Column(Integer, nullable=False, default=0)
    easiness_factor = Column(Float, nullable=False, default=2.5)
    interval_days = Column(Integer, nullable=False, default=1)
    next_review = Column(DateTime, nullable=True)

    # Timestamp
    answered_at = Column(DateTime, default=datetime.now, nullable=False)

    # Relacionamentos
    question = relationship("Question", back_populates="answers")
    session = relationship("StudySession", back_populates="answers")

    def __repr__(self):
        return (
            f"UserAnswer(id={self.id}, correta={self.correta}, "
            f"quality={self.quality_rating})"
        )


class StudySession(Base):
    """
    Sessoes de estudo do usuario.
    Agrupa questoes respondidas em uma sessao.
    """
    __tablename__ = "study_sessions"

    id = Column(Integer, primary_key=True, autoincrement=True)

    # Identificacao
    session_type = Column(String(50), nullable=False)
    # questao_livre, simulado, revisao_sm2, chat

    # Escopo da sessao
    materia = Column(String(200), nullable=True, index=True)
    concurso = Column(String(100), nullable=False,
                      default="TCU_2025_Auditor_TI")
    topico = Column(String(200), nullable=True)

    # Metricas da sessao
    total_questoes = Column(Integer, default=0)
    total_acertos = Column(Integer, default=0)
    total_erros = Column(Integer, default=0)
    total_em_branco = Column(Integer, default=0)
    taxa_acerto = Column(Float, nullable=True)
    duracao_segundos = Column(Float, nullable=True)

    # Controle
    finalizada = Column(Boolean, default=False)
    started_at = Column(DateTime, default=datetime.now, nullable=False)
    finished_at = Column(DateTime, nullable=True)

    # Relacionamentos
    answers = relationship("UserAnswer", back_populates="session")
    simulation = relationship("SimulationResult", back_populates="session",
                              uselist=False)

    def __repr__(self):
        return (
            f"StudySession(id={self.id}, type={self.session_type}, "
            f"acertos={self.total_acertos}/{self.total_questoes})"
        )


class EssaySubmission(Base):
    """
    Redacoes submetidas pelo usuario e suas correcoes.
    """
    __tablename__ = "essay_submissions"

    id = Column(Integer, primary_key=True, autoincrement=True)

    # Tema
    tema = Column(Text, nullable=False)
    textos_motivadores = Column(JSON, nullable=True)
    tipo_redacao = Column(String(50), default="dissertativo_argumentativo")

    # Texto do usuario
    texto_usuario = Column(Text, nullable=False)
    numero_palavras = Column(Integer, nullable=True)
    numero_linhas = Column(Integer, nullable=True)

    # Correcoes (uma por LLM corretora)
    correcao_llm1 = Column(JSON, nullable=True)  # {"provider": "openai", "notas": {...}, "feedback": "..."}
    correcao_llm2 = Column(JSON, nullable=True)  # {"provider": "google", ...}
    correcao_llm3 = Column(JSON, nullable=True)  # {"provider": "deepseek", ...}

    # Consolidacao final
    nota_final = Column(Float, nullable=True)        # 0-10
    nota_conteudo = Column(Float, nullable=True)     # 0-10 (peso 40%)
    nota_estrutura = Column(Float, nullable=True)    # 0-10 (peso 20%)
    nota_linguagem = Column(Float, nullable=True)    # 0-10 (peso 20%)
    nota_coerencia = Column(Float, nullable=True)    # 0-10 (peso 10%)
    nota_adequacao = Column(Float, nullable=True)    # 0-10 (peso 10%)
    feedback_consolidado = Column(Text, nullable=True)
    pontos_fortes = Column(JSON, nullable=True)
    pontos_melhoria = Column(JSON, nullable=True)

    # Controle
    concurso = Column(String(100), default="TCU_2025_Auditor_TI")
    llm_gerador_tema = Column(String(50), nullable=True)
    llm_consolidador = Column(String(50), nullable=True)
    correcao_concluida = Column(Boolean, default=False)

    # Timestamps
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    corrected_at = Column(DateTime, nullable=True)

    def __repr__(self):
        return (
            f"EssaySubmission(id={self.id}, nota={self.nota_final}, "
            f"tema={str(self.tema)[:50]})"
        )


class SimulationResult(Base):
    """
    Resultados completos de simulados.
    """
    __tablename__ = "simulation_results"

    id = Column(Integer, primary_key=True, autoincrement=True)

    # Relacionamento com sessao
    session_id = Column(Integer, ForeignKey("study_sessions.id"),
                        nullable=False, index=True)

    # Configuracao do simulado
    exam_profile_id = Column(Integer, ForeignKey("exam_profiles.id"),
                             nullable=True)
    prova = Column(String(50), nullable=False)  # P1, P2, P3
    concurso = Column(String(100), nullable=False)

    # Resultado geral
    total_questoes = Column(Integer, nullable=False)
    total_acertos = Column(Integer, default=0)
    total_erros = Column(Integer, default=0)
    total_em_branco = Column(Integer, default=0)
    nota_bruta = Column(Float, nullable=True)
    nota_liquida = Column(Float, nullable=True)  # Com desconto Cebraspe

    # Resultado por materia (JSON)
    resultado_por_materia = Column(JSON, nullable=True)
    # {"Direito Constitucional": {"acertos": 5, "erros": 2, "branco": 1}}

    # Tempo
    tempo_total_minutos = Column(Integer, nullable=True)
    tempo_utilizado_minutos = Column(Float, nullable=True)
    finalizado_no_tempo = Column(Boolean, default=True)

    # Controle
    numero_simulado = Column(Integer, default=1)  # 1o, 2o, 3o simulado...
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    # Relacionamentos
    session = relationship("StudySession", back_populates="simulation")
    exam_profile = relationship("ExamProfile",
                                back_populates="simulations")

    def __repr__(self):
        return (
            f"SimulationResult(id={self.id}, prova={self.prova}, "
            f"nota={self.nota_liquida})"
        )


class ExamProfile(Base):
    """
    Perfis de edital por concurso.
    Define a distribuicao de questoes, tempo e criterios de pontuacao.
    """
    __tablename__ = "exam_profiles"

    id = Column(Integer, primary_key=True, autoincrement=True)

    # Identificacao
    concurso = Column(String(100), nullable=False, unique=True, index=True)
    nome_completo = Column(String(300), nullable=False)
    banca = Column(String(100), nullable=True)
    ano = Column(Integer, nullable=True)
    cargo = Column(String(200), nullable=True)

    # Configuracao das provas (JSON completo)
    # Estrutura: {"P1": {"nome": "...", "distribuicao": {...}, ...}, ...}
    provas_config = Column(JSON, nullable=False)

    # Controle
    ativo = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    # Relacionamentos
    simulations = relationship("SimulationResult",
                               back_populates="exam_profile")

    def __repr__(self):
        return f"ExamProfile(concurso={self.concurso}, banca={self.banca})"


class ChatHistory(Base):
    """
    Historico de mensagens do chat com LLM.
    """
    __tablename__ = "chat_history"

    id = Column(Integer, primary_key=True, autoincrement=True)

    # Sessao de chat
    session_key = Column(String(100), nullable=False, index=True)
    # Unico por sessao de chat (UUID gerado no inicio)

    # Mensagem
    role = Column(String(20), nullable=False)   # user, assistant, system
    content = Column(Text, nullable=False)

    # Contexto RAG usado
    rag_chunks_used = Column(Integer, default=0)
    rag_max_score = Column(Float, nullable=True)
    rag_min_score = Column(Float, nullable=True)

    # LLM que respondeu
    llm_provider = Column(String(50), nullable=True)
    llm_model = Column(String(100), nullable=True)

    # Timestamps
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    def __repr__(self):
        return (
            f"ChatHistory(id={self.id}, role={self.role}, "
            f"session={self.session_key[:8]})"
        )

# ============================================================
# FASE 2 — MODELOS MULTI-CONCURSO
# ============================================================

class Concurso(Base):
    """
    Concurso extraído de edital oficial (PDF).
    Elemento central que configura toda a plataforma dinamicamente.
    Um concurso é sempre criado a partir de um edital — nunca manualmente.
    """
    __tablename__ = "concursos"

    id = Column(Integer, primary_key=True, autoincrement=True)

    # Identificação
    nome = Column(String(300), nullable=False)
    # Ex: "TCU 2026 — Auditor Federal de Controle Externo - TI"
    orgao = Column(String(200), nullable=False)
    # Ex: "Tribunal de Contas da União"
    banca = Column(String(100), nullable=True)
    # Ex: "Cebraspe", "FCC", "VUNESP"
    cargo = Column(String(200), nullable=True)
    # Ex: "Auditor Federal de Controle Externo - TI"
    ano = Column(Integer, nullable=True)

    # Configuração da prova discursiva
    tem_redacao = Column(Boolean, default=False, nullable=False)
    tipo_redacao = Column(String(100), nullable=True)
    # Ex: "dissertativo_argumentativo", "peca_tecnica", "relatorio"

    # Datas importantes
    data_prova = Column(DateTime, nullable=True)
    data_inscricao_fim = Column(DateTime, nullable=True)

    # Rastreabilidade — origem do edital
    edital_filename = Column(String(500), nullable=True)
    # Nome do arquivo PDF original
    edital_raw_text = Column(Text, nullable=True)
    # Texto bruto extraído do PDF (para reprocessamento)

    # Controle
    status = Column(String(20), nullable=False, default="ativo")
    # "ativo" | "arquivado"
    ativo = Column(Boolean, default=True, nullable=False)
    # True = concurso selecionado atualmente pelo usuário

    # Timestamps
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    updated_at = Column(DateTime, default=datetime.now,
                        onupdate=datetime.now)

    # Relacionamentos
    materias = relationship(
        "ConcursoMateria",
        back_populates="concurso",
        cascade="all, delete-orphan",
        order_by="ConcursoMateria.ordem",
    )
    temas_redacao = relationship(
        "TemaRedacao",
        back_populates="concurso",
        cascade="all, delete-orphan",
    )

    def __repr__(self):
        return f"Concurso(id={self.id}, nome={self.nome[:50]})"


class ConcursoMateria(Base):
    """
    Matérias de um concurso extraídas do edital.
    O campo 'materia_nome' deve corresponder exatamente
    aos valores de 'materia_normalized' no Qdrant para
    que o filtro semântico funcione corretamente.
    """
    __tablename__ = "concurso_materias"

    id = Column(Integer, primary_key=True, autoincrement=True)

    # FK para o concurso
    concurso_id = Column(
        Integer, ForeignKey("concursos.id"),
        nullable=False, index=True,
    )

    # Nome normalizado — DEVE bater com payload do Qdrant
    materia_nome = Column(String(200), nullable=False)
    # Ex: "direito_constitucional", "banco_de_dados"

    # Nome amigável para exibição na UI
    materia_display = Column(String(200), nullable=True)
    # Ex: "Direito Constitucional", "Banco de Dados"

    # Peso no edital (%)
    peso = Column(Float, nullable=True)
    # Ex: 16.67 (para 20 questões em 120 totais)

    # Número de questões previstas
    num_questoes = Column(Integer, nullable=True)

    # Prova à qual pertence (P1, P2, etc.)
    prova = Column(String(10), nullable=True)
    # Ex: "P1", "P2"

    # Ordem de exibição na UI
    ordem = Column(Integer, default=0, nullable=False)

    # Controle — usuário pode desativar individualmente
    ativo = Column(Boolean, default=True, nullable=False)

    # Timestamp
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    # Relacionamentos
    concurso = relationship("Concurso", back_populates="materias")

    # Índice único: mesmo concurso não pode ter a mesma matéria duplicada
    __table_args__ = (
        UniqueConstraint(
            "concurso_id", "materia_nome",
            name="uq_concurso_materia",
        ),
    )

    def __repr__(self):
        return (
            f"ConcursoMateria(concurso_id={self.concurso_id}, "
            f"materia={self.materia_nome}, peso={self.peso})"
        )


class TemaRedacao(Base):
    """
    Temas de redação vinculados a um concurso.
    Podem vir do edital oficial ou ser sugeridos pelo LLM
    com base no perfil do concurso.
    """
    __tablename__ = "temas_redacao"

    id = Column(Integer, primary_key=True, autoincrement=True)

    # FK para o concurso
    concurso_id = Column(
        Integer, ForeignKey("concursos.id"),
        nullable=False, index=True,
    )

    # Tema
    tema = Column(Text, nullable=False)
    # Ex: "Controle externo e transparência na gestão pública"

    # Textos motivadores (se houver)
    textos_motivadores = Column(JSON, nullable=True)

    # Origem do tema
    origem = Column(String(30), nullable=False, default="sugerido_llm")
    # "edital" | "sugerido_llm"

    # LLM que sugeriu (se aplicável)
    llm_gerador = Column(String(50), nullable=True)
    # Ex: "claude-sonnet-4", "gpt-4o"

    # Controle
    usado = Column(Boolean, default=False, nullable=False)
    # True = já foi apresentado ao usuário

    # Timestamp
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    # Relacionamentos
    concurso = relationship("Concurso", back_populates="temas_redacao")

    def __repr__(self):
        return (
            f"TemaRedacao(concurso_id={self.concurso_id}, "
            f"origem={self.origem}, tema={str(self.tema)[:50]})"
        )

# ============================================================
# ENGINE E SESSION FACTORY
# ============================================================

def create_db_engine(db_path=None):
    """Cria engine SQLAlchemy com configuracoes otimizadas para SQLite."""
    if db_path is None:
        db_path = SQLITE_DB_PATH

    ensure_directories()

    engine = create_engine(
        f"sqlite:///{db_path}",
        echo=False,      # True para debug SQL
        connect_args={
            "check_same_thread": False,  # Necessario para NiceGUI
            "timeout": 30,
        },
    )
    return engine


def init_database(db_path=None):
    """
    Inicializa o banco de dados.
    Cria todas as tabelas se nao existirem.
    Retorna a SessionFactory.
    """
    # Garante que os diretorios existem antes de qualquer coisa
    ensure_directories()

    # Resolve o path final
    if db_path is None:
        from app.config import SQLITE_DB_PATH as _DEFAULT_PATH
        db_path = _DEFAULT_PATH

    engine = create_db_engine(db_path)
    Base.metadata.create_all(engine)
    SessionFactory = sessionmaker(bind=engine, expire_on_commit=False)

    # Insere ExamProfile do TCU 2025 se nao existir
    with SessionFactory() as session:
        existing = session.query(ExamProfile).filter_by(
            concurso="TCU_2025_Auditor_TI"
        ).first()

        if not existing:
            _seed_tcu_2025_profile(session)
            logger.info("ExamProfile TCU 2025 inserido no banco.")

    # Seed do Concurso TCU 2025 no novo formato multi-concurso
    with SessionFactory() as session:
        existing_concurso = session.query(Concurso).filter_by(
            nome="TCU 2025 — Auditor Federal de Controle Externo - TI"
        ).first()

        if not existing_concurso:
            _seed_tcu_2025_concurso(session)
            logger.info("Concurso TCU 2025 inserido no novo formato.")

    logger.info(f"Banco de dados inicializado em: {db_path}")
    return SessionFactory

def _seed_tcu_2025_concurso(session: Session) -> None:
    """
    Insere o concurso TCU 2025 no novo modelo multi-concurso.
    Matérias com materia_nome alinhado ao subject_normalizer do Qdrant.
    """
    concurso = Concurso(
        nome="TCU 2025 — Auditor Federal de Controle Externo - TI",
        orgao="Tribunal de Contas da União",
        banca="Cebraspe",
        cargo="Auditor Federal de Controle Externo - TI",
        ano=2025,
        tem_redacao=True,
        tipo_redacao="dissertativo_argumentativo",
        edital_filename="edital_tcu_2025_auditor_ti.pdf",
        status="ativo",
        ativo=True,
    )
    session.add(concurso)
    session.flush()  # gera o ID antes de inserir as matérias

    # Matérias P1 — Conhecimentos Básicos
    materias_p1 = [
        ("lingua_portuguesa",       "Língua Portuguesa",       20, 16.67, "P1", 0),
        ("lingua_inglesa",          "Língua Inglesa",           10,  8.33, "P1", 1),
        ("raciocinio_logico",       "Raciocínio Lógico",        20, 16.67, "P1", 2),
        ("direito_constitucional",  "Direito Constitucional",   20, 16.67, "P1", 3),
        ("direito_administrativo",  "Direito Administrativo",   20, 16.67, "P1", 4),
        ("administracao_publica",   "Administração Pública",    10,  8.33, "P1", 5),
        ("controle_externo",        "Controle Externo",         20, 16.67, "P1", 6),
    ]

    # Matérias P2 — Conhecimentos Específicos TI
    materias_p2 = [
        ("banco_de_dados",          "Banco de Dados",           15, 12.50, "P2", 7),
        ("analise_de_dados",        "Análise de Dados",         15, 12.50, "P2", 8),
        ("redes_e_seguranca",       "Redes e Segurança",        20, 16.67, "P2", 9),
        ("governanca_de_ti",        "Governança de TI",         15, 12.50, "P2", 10),
        ("engenharia_de_software",  "Engenharia de Software",   15, 12.50, "P2", 11),
        ("auditoria_de_ti",         "Auditoria de TI",          20, 16.67, "P2", 12),
        ("infraestrutura",          "Infraestrutura",           20, 16.67, "P2", 13),
    ]

    for nome, display, num_q, peso, prova, ordem in materias_p1 + materias_p2:
        session.add(ConcursoMateria(
            concurso_id=concurso.id,
            materia_nome=nome,
            materia_display=display,
            num_questoes=num_q,
            peso=peso,
            prova=prova,
            ordem=ordem,
            ativo=True,
        ))

    # Temas de redação iniciais (sugeridos)
    temas_iniciais = [
        "Controle externo e transparência na gestão pública",
        "O papel da tecnologia da informação na modernização do Estado",
        "Governança pública e eficiência na aplicação dos recursos federais",
    ]
    for tema in temas_iniciais:
        session.add(TemaRedacao(
            concurso_id=concurso.id,
            tema=tema,
            origem="sugerido_llm",
            llm_gerador="seed_inicial",
            usado=False,
        ))

    session.commit()


def _seed_tcu_2025_profile(session: Session) -> None:
    """Insere o perfil do edital TCU 2025 Auditor Federal de TI."""
    profile = ExamProfile(
        concurso="TCU_2025_Auditor_TI",
        nome_completo=(
            "TCU - Auditor Federal de Controle Externo "
            "- Area de Tecnologia da Informacao"
        ),
        banca="Cebraspe",
        ano=2025,
        cargo="Auditor Federal de Controle Externo - TI",
        provas_config={
            "P1": {
                "nome": "Conhecimentos Basicos",
                "tipo_questao": "certo_errado",
                "total_questoes": 120,
                "distribuicao": {
                    "Lingua Portuguesa": 20,
                    "Lingua Inglesa": 10,
                    "Raciocinio Logico": 20,
                    "Direito Constitucional": 20,
                    "Direito Administrativo": 20,
                    "Administracao Publica": 10,
                    "Controle Externo": 20,
                },
                "tempo_total_minutos": 240,
                "pontuacao": {
                    "acerto": 1.0,
                    "erro": -1.0,
                    "branco": 0.0,
                },
            },
            "P2": {
                "nome": "Conhecimentos Especificos - TI",
                "tipo_questao": "certo_errado",
                "total_questoes": 120,
                "distribuicao": {
                    "Banco de Dados": 15,
                    "Analise de Dados": 15,
                    "Redes e Seguranca": 20,
                    "Governanca de TI": 15,
                    "Engenharia de Software": 15,
                    "Auditoria de TI": 20,
                    "Infraestrutura": 20,
                },
                "tempo_total_minutos": 240,
                "pontuacao": {
                    "acerto": 1.0,
                    "erro": -1.0,
                    "branco": 0.0,
                },
            },
            "P3": {
                "nome": "Prova Discursiva",
                "tipo_questao": "dissertativa",
                "total_questoes": 2,
                "distribuicao": {},
                "tempo_total_minutos": 240,
                "pontuacao": {
                    "peso_total": 50.0,
                },
                "criterios": {
                    "conteudo": 0.40,
                    "estrutura": 0.20,
                    "linguagem": 0.20,
                    "coerencia": 0.10,
                    "adequacao": 0.10,
                },
            },
        },
    )
    session.add(profile)
    session.commit()
