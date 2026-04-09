# projeto_winner/core/persistence/repositories.py

"""
Repositorios de acesso a dados (CRUD).
Cada repositorio encapsula as operacoes de banco para um modelo.
A camada de negocio (engines) usa os repositorios, nunca SQLAlchemy direto.
"""

import hashlib
import re
from datetime import datetime, timedelta
from typing import Optional
from sqlalchemy.orm import Session
from loguru import logger

from core.persistence.database import (
    Question, UserAnswer, StudySession,
    EssaySubmission, SimulationResult, ExamProfile, ChatHistory,
)


# ============================================================
# QUESTION REPOSITORY
# ============================================================

class QuestionRepository:
    """CRUD para o banco de questoes."""

    def __init__(self, session: Session):
        self.session = session

    @staticmethod
    def compute_hash(enunciado: str) -> str:
        """Hash unico para deduplicacao de questoes."""
        normalized = re.sub(r'\s+', ' ', enunciado.strip().lower())
        return hashlib.sha256(normalized.encode('utf-8')).hexdigest()

    def exists(self, enunciado: str) -> bool:
        """Verifica se questao com este enunciado ja existe."""
        h = self.compute_hash(enunciado)
        return self.session.query(Question).filter_by(
            question_hash=h
        ).first() is not None

    def create(self, data: dict) -> Optional[Question]:
        """
        Cria nova questao se nao existir duplicata.
        Retorna None se ja existir.
        """
        h = self.compute_hash(data["enunciado"])
        if self.session.query(Question).filter_by(
            question_hash=h
        ).first():
            logger.debug(
                f"Questao duplicada ignorada: {data['enunciado'][:60]}"
            )
            return None

        question = Question(
            question_hash=h,
            enunciado=data["enunciado"],
            tipo=data["tipo"],
            alternativas=data.get("alternativas"),
            gabarito=data["gabarito"],
            justificativa=data.get("justificativa"),
            materia=data["materia"],
            topico=data.get("topico"),
            concurso=data.get("concurso", "TCU_2025_Auditor_TI"),
            dificuldade=data.get("dificuldade", "medio"),
            source_chunk_id=data.get("source_chunk_id"),
            source_qdrant_point_id=data.get("source_qdrant_point_id"),
            source_text_preview=data.get("source_text_preview"),
            gerada_por_llm=data.get("gerada_por_llm"),
            validada=data.get("validada", False),
        )
        self.session.add(question)
        self.session.commit()
        self.session.refresh(question)
        return question

    def get_unseen_by_user(
        self,
        materia: str,
        tipo: str,
        concurso: str = "TCU_2025_Auditor_TI",
        limit: int = 10,
    ) -> list[Question]:
        """
        Busca questoes que o usuario NUNCA respondeu.
        Essencia do sistema anti-repeticao.
        """
        answered_ids = self.session.query(UserAnswer.question_id).distinct()

        questions = (
            self.session.query(Question)
            .filter(
                Question.materia == materia,
                Question.tipo == tipo,
                Question.concurso == concurso,
                Question.ativa == True,
                Question.validada == True,
                ~Question.id.in_(answered_ids),
            )
            .limit(limit)
            .all()
        )
        return questions

    def get_for_review(
        self,
        materia: Optional[str] = None,
        limit: int = 10,
    ) -> list[Question]:
        """
        Busca questoes que estao na fila de revisao (SM-2).
        Retorna questoes cujo next_review <= agora.
        """
        now = datetime.now()
        query = (
            self.session.query(Question)
            .join(UserAnswer)
            .filter(
                UserAnswer.next_review <= now,
                Question.ativa == True,
            )
        )
        if materia:
            query = query.filter(Question.materia == materia)

        return query.limit(limit).all()

    def count_by_materia(self, concurso: str = "TCU_2025_Auditor_TI") -> dict:
        """Contagem de questoes por materia."""
        from sqlalchemy import func
        rows = (
            self.session.query(
                Question.materia,
                func.count(Question.id).label("total")
            )
            .filter(Question.concurso == concurso, Question.ativa == True)
            .group_by(Question.materia)
            .all()
        )
        return {row.materia: row.total for row in rows}

    def get_all_hashes(self, materia: Optional[str] = None) -> set[str]:
        """Retorna todos os hashes de questoes (para exclusao na geracao)."""
        query = self.session.query(Question.question_hash)
        if materia:
            query = query.filter(Question.materia == materia)
        return {row[0] for row in query.all()}


# ============================================================
# USER ANSWER REPOSITORY
# ============================================================

class UserAnswerRepository:
    """CRUD para respostas do usuario com logica SM-2."""

    def __init__(self, session: Session):
        self.session = session

    def record_answer(
        self,
        question_id: int,
        resposta_usuario: str,
        correta: bool,
        tempo_resposta_segundos: Optional[float] = None,
        session_id: Optional[int] = None,
    ) -> UserAnswer:
        """
        Registra resposta e atualiza SM-2.

        Quality rating SM-2:
          5 = Resposta correta, sem hesitacao (< 10s)
          4 = Resposta correta, com leve hesitacao (10-30s)
          3 = Resposta correta, mas demorou (> 30s)
          2 = Resposta errada, mas a correta era familiar
          1 = Resposta errada, era dificil
          0 = Blackout total, nem a correta era conhecida
        """
        # Calcula quality rating
        if correta:
            if tempo_resposta_segundos and tempo_resposta_segundos < 10:
                quality = 5
            elif tempo_resposta_segundos and tempo_resposta_segundos < 30:
                quality = 4
            else:
                quality = 3
        else:
            quality = 1  # Simplificado; poderia ser 0, 1 ou 2

        # Busca ultimo answer para esta questao (SM-2 usa historico)
        last_answer = (
            self.session.query(UserAnswer)
            .filter_by(question_id=question_id)
            .order_by(UserAnswer.answered_at.desc())
            .first()
        )

        # Calcula novos parametros SM-2
        repetitions, easiness_factor, interval_days = self._sm2_update(
            quality=quality,
            prev_repetitions=last_answer.repetitions if last_answer else 0,
            prev_ef=last_answer.easiness_factor if last_answer else 2.5,
            prev_interval=last_answer.interval_days if last_answer else 1,
        )

        next_review = datetime.now() + timedelta(days=interval_days)

        answer = UserAnswer(
            question_id=question_id,
            session_id=session_id,
            resposta_usuario=resposta_usuario,
            correta=correta,
            tempo_resposta_segundos=tempo_resposta_segundos,
            quality_rating=quality,
            repetitions=repetitions,
            easiness_factor=easiness_factor,
            interval_days=interval_days,
            next_review=next_review,
        )
        self.session.add(answer)
        self.session.commit()
        self.session.refresh(answer)
        return answer

    @staticmethod
    def _sm2_update(
        quality: int,
        prev_repetitions: int,
        prev_ef: float,
        prev_interval: int,
    ) -> tuple[int, float, int]:
        """
        Algoritmo SM-2 (SuperMemo 2).
        Retorna (repetitions, easiness_factor, interval_days).

        Regras:
        - Se quality >= 3: resposta correta, incrementa repeticoes e intervalo
        - Se quality < 3: reset das repeticoes (precisa rever logo)
        - EF minimo: 1.3 (nunca fica mais facil que isso)
        """
        ef = prev_ef + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
        ef = max(1.3, ef)  # EF minimo

        if quality < 3:
            # Erro: reinicia repeticoes, review amanha
            return 0, ef, 1

        repetitions = prev_repetitions + 1
        if repetitions == 1:
            interval = 1
        elif repetitions == 2:
            interval = 6
        else:
            interval = round(prev_interval * ef)

        return repetitions, ef, interval

    def get_stats_by_materia(self) -> dict:
        """Taxa de acerto por materia."""
        from sqlalchemy import func
        rows = (
            self.session.query(
                Question.materia,
                func.count(UserAnswer.id).label("total"),
                func.sum(
                    UserAnswer.correta.cast(Integer)
                ).label("acertos"),
            )
            .join(Question, UserAnswer.question_id == Question.id)
            .group_by(Question.materia)
            .all()
        )
        return {
            row.materia: {
                "total": row.total,
                "acertos": row.acertos or 0,
                "taxa": round(
                    (row.acertos or 0) / row.total * 100, 1
                ) if row.total > 0 else 0.0,
            }
            for row in rows
        }


# ============================================================
# STUDY SESSION REPOSITORY
# ============================================================

class StudySessionRepository:
    """CRUD para sessoes de estudo."""

    def __init__(self, session: Session):
        self.session = session

    def start_session(
        self,
        session_type: str,
        materia: Optional[str] = None,
        concurso: str = "TCU_2025_Auditor_TI",
        topico: Optional[str] = None,
    ) -> StudySession:
        """Inicia nova sessao de estudo."""
        study_session = StudySession(
            session_type=session_type,
            materia=materia,
            concurso=concurso,
            topico=topico,
        )
        self.session.add(study_session)
        self.session.commit()
        self.session.refresh(study_session)
        return study_session

    def finish_session(self, session_id: int) -> Optional[StudySession]:
        """Finaliza sessao, calcula taxa de acerto e duracao."""
        study_session = self.session.get(StudySession, session_id)
        if not study_session:
            return None

        study_session.finalizada = True
        study_session.finished_at = datetime.now()

        if study_session.started_at:
            duration = (
                study_session.finished_at - study_session.started_at
            )
            study_session.duracao_segundos = duration.total_seconds()

        total = study_session.total_questoes
        if total > 0:
            study_session.taxa_acerto = round(
                study_session.total_acertos / total * 100, 1
            )

        self.session.commit()
        self.session.refresh(study_session)
        return study_session

    def increment_answer(
        self, session_id: int, correta: bool
    ) -> None:
        """Incrementa contadores da sessao apos cada resposta."""
        study_session = self.session.get(StudySession, session_id)
        if study_session:
            study_session.total_questoes += 1
            if correta:
                study_session.total_acertos += 1
            else:
                study_session.total_erros += 1
            self.session.commit()

    def get_recent(self, limit: int = 10) -> list[StudySession]:
        """Retorna sessoes mais recentes."""
        return (
            self.session.query(StudySession)
            .order_by(StudySession.started_at.desc())
            .limit(limit)
            .all()
        )


# ============================================================
# EXAM PROFILE REPOSITORY
# ============================================================

class ExamProfileRepository:
    """CRUD para perfis de edital."""

    def __init__(self, session: Session):
        self.session = session

    def get_by_concurso(self, concurso: str) -> Optional[ExamProfile]:
        """Busca perfil pelo codigo do concurso."""
        return self.session.query(ExamProfile).filter_by(
            concurso=concurso, ativo=True
        ).first()

    def list_active(self) -> list[ExamProfile]:
        """Lista todos os perfis ativos."""
        return (
            self.session.query(ExamProfile)
            .filter_by(ativo=True)
            .order_by(ExamProfile.ano.desc())
            .all()
        )


# ============================================================
# CHAT HISTORY REPOSITORY
# ============================================================

class ChatHistoryRepository:
    """CRUD para historico de chat."""

    def __init__(self, session: Session):
        self.session = session

    def add_message(
        self,
        session_key: str,
        role: str,
        content: str,
        rag_chunks_used: int = 0,
        rag_max_score: Optional[float] = None,
        rag_min_score: Optional[float] = None,
        llm_provider: Optional[str] = None,
        llm_model: Optional[str] = None,
    ) -> ChatHistory:
        """Adiciona mensagem ao historico."""
        msg = ChatHistory(
            session_key=session_key,
            role=role,
            content=content,
            rag_chunks_used=rag_chunks_used,
            rag_max_score=rag_max_score,
            rag_min_score=rag_min_score,
            llm_provider=llm_provider,
            llm_model=llm_model,
        )
        self.session.add(msg)
        self.session.commit()
        self.session.refresh(msg)
        return msg

    def get_session_messages(
        self, session_key: str, limit: int = 50
    ) -> list[ChatHistory]:
        """Retorna mensagens de uma sessao de chat."""
        return (
            self.session.query(ChatHistory)
            .filter_by(session_key=session_key)
            .order_by(ChatHistory.created_at.asc())
            .limit(limit)
            .all()
        )

    def get_as_list(self, session_key: str) -> list[dict]:
        """
        Retorna historico como lista de dicts para envio a LLMs.
        Formato: [{"role": "user", "content": "..."}, ...]
        """
        messages = self.get_session_messages(session_key)
        return [
            {"role": m.role, "content": m.content}
            for m in messages
        ]

    def clear_session(self, session_key: str) -> int:
        """Limpa historico de uma sessao. Retorna quantas mensagens deletadas."""
        deleted = (
            self.session.query(ChatHistory)
            .filter_by(session_key=session_key)
            .delete()
        )
        self.session.commit()
        return deleted
