# projeto_winner/core/concurso/service.py
"""
Camada de negócio para Concursos.
Orquestra ConcursoRepository, ConcursoMateriaRepository e TemaRedacaoRepository.
Nunca acessa SQLAlchemy diretamente — apenas os repositórios.
Recebe Session já aberta (padrão do projeto).
"""
from sqlalchemy.orm import Session
from loguru import logger

from core.persistence.database import Concurso, ConcursoMateria, TemaRedacao
from core.concurso.repository import (
    ConcursoRepository,
    ConcursoMateriaRepository,
    TemaRedacaoRepository,
)


# ============================================================
# EXCEÇÕES DE NEGÓCIO
# ============================================================

class NenhumConcursoAtivoError(Exception):
    """Lançada quando nenhum concurso está ativo e a operação exige um."""
    pass


class ConcursoNaoEncontradoError(Exception):
    """Lançada quando o concurso solicitado não existe no banco."""
    pass


# ============================================================
# CONCURSO SERVICE
# ============================================================

class ConcursoService:
    """
    Camada de negócio para Concursos, Matérias e Temas de Redação.
    Recebe uma Session já aberta — não abre nem fecha sessão.
    """

    def __init__(self, session: Session):
        self.session = session
        self._repo = ConcursoRepository(session)
        self._mat_repo = ConcursoMateriaRepository(session)
        self._tema_repo = TemaRedacaoRepository(session)

    # ----------------------------------------------------------
    # CONCURSO
    # ----------------------------------------------------------

    def get_concurso_ativo(self) -> Concurso:
        """
        Retorna o concurso atualmente ativo.
        Lança NenhumConcursoAtivoError se nenhum estiver ativo.
        Usado por todas as outras camadas que precisam do contexto atual.
        """
        concurso = self._repo.get_ativo()
        if not concurso:
            raise NenhumConcursoAtivoError(
                "Nenhum concurso ativo encontrado. "
                "Selecione um concurso antes de continuar."
            )
        return concurso

    def selecionar_concurso(self, concurso_id: int) -> Concurso:
        """
        Define o concurso ativo pelo ID.
        Desativa todos os outros automaticamente (regra: 1 ativo por vez).
        Lança ConcursoNaoEncontradoError se o ID não existir.
        """
        concurso = self._repo.set_ativo(concurso_id)
        if not concurso:
            raise ConcursoNaoEncontradoError(
                f"Concurso id={concurso_id} não encontrado."
            )
        logger.info(f"Concurso selecionado: {concurso.nome}")
        return concurso

    def listar_concursos(self) -> list[Concurso]:
        """
        Lista todos os concursos com status='ativo' para a tela de seleção.
        Ordenados por ano desc.
        """
        return self._repo.list_ativos()

    # ----------------------------------------------------------
    # MATÉRIAS
    # ----------------------------------------------------------

    def get_materias_do_ativo(
        self,
        prova: str | None = None,
    ) -> list[ConcursoMateria]:
        """
        Retorna matérias do concurso ativo.
        - prova=None  → todas as matérias ativas
        - prova="P1"  → apenas matérias da P1
        - prova="P2"  → apenas matérias da P2
        Lança NenhumConcursoAtivoError se nenhum concurso estiver ativo.
        """
        concurso = self.get_concurso_ativo()

        if prova:
            return self._mat_repo.get_by_prova(
                concurso_id=concurso.id,
                prova=prova,
            )
        return self._mat_repo.get_by_concurso(concurso_id=concurso.id)

    def get_nomes_normalizados(self) -> list[str]:
        """
        Retorna lista de materia_nome normalizados do concurso ativo.
        Usado para filtrar queries no Qdrant.
        Ex: ["direito_constitucional", "banco_de_dados", ...]
        Lança NenhumConcursoAtivoError se nenhum concurso estiver ativo.
        """
        concurso = self.get_concurso_ativo()
        return self._mat_repo.get_nomes_normalizados(concurso_id=concurso.id)

    def toggle_materia(
        self,
        materia_nome: str,
        ativo: bool,
    ) -> ConcursoMateria:
        """
        Ativa ou desativa uma matéria individualmente no concurso ativo.
        Útil para o usuário personalizar quais matérias estudar.
        Lança NenhumConcursoAtivoError se nenhum concurso estiver ativo.
        Lança ValueError se a matéria não existir no concurso.
        """
        concurso = self.get_concurso_ativo()
        materia = self._mat_repo.toggle_ativo(
            concurso_id=concurso.id,
            materia_nome=materia_nome,
            ativo=ativo,
        )
        if not materia:
            raise ValueError(
                f"Matéria '{materia_nome}' não encontrada "
                f"no concurso '{concurso.nome}'."
            )
        status = "ativada" if ativo else "desativada"
        logger.info(f"Matéria {status}: {materia_nome}")
        return materia

    # ----------------------------------------------------------
    # TEMAS DE REDAÇÃO
    # ----------------------------------------------------------

    def get_proximo_tema_redacao(self) -> TemaRedacao | None:
        """
        Retorna o próximo tema de redação não usado do concurso ativo.
        Prioridade: temas do edital > temas sugeridos por LLM.
        Retorna None se não houver temas disponíveis —
        sinal para o LLM gerar novos temas.
        """
        concurso = self.get_concurso_ativo()
        tema = self._tema_repo.get_proximo_nao_usado(
            concurso_id=concurso.id
        )
        if not tema:
            logger.warning(
                f"Nenhum tema disponível para '{concurso.nome}'. "
                "LLM deve gerar novos temas."
            )
        return tema

    def registrar_tema_usado(self, tema_id: int) -> None:
        """
        Marca o tema como usado após apresentar ao usuário.
        Evita repetição de temas na mesma sessão de estudos.
        """
        self._tema_repo.marcar_usado(tema_id)
        logger.debug(f"Tema id={tema_id} marcado como usado.")