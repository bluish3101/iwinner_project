# projeto_winner/core/concurso/repository.py
"""
Repositório de acesso a dados para Concursos, Matérias e Temas de Redação.
Segue o mesmo padrão de core/persistence/repositories.py.
A camada de negócio usa este repositório — nunca SQLAlchemy direto.
"""
from typing import Optional
from sqlalchemy.orm import Session
from loguru import logger
from core.persistence.database import Concurso, ConcursoMateria, TemaRedacao


# ============================================================
# CONCURSO REPOSITORY
# ============================================================
class ConcursoRepository:
    """CRUD para concursos cadastrados na plataforma."""

    def __init__(self, session: Session):
        self.session = session

    # ----------------------------------------------------------
    # LEITURA
    # ----------------------------------------------------------

    def get_ativo(self) -> Optional[Concurso]:
        """
        Retorna o concurso atualmente ativo (selecionado pelo usuário).
        Regra: apenas UM concurso pode ter ativo=True por vez.
        """
        return self.session.query(Concurso).filter_by(
            ativo=True, status="ativo"
        ).first()

    def get_by_id(self, concurso_id: int) -> Optional[Concurso]:
        """Busca concurso pelo ID."""
        return self.session.get(Concurso, concurso_id)

    def get_by_nome(self, nome: str) -> Optional[Concurso]:
        """Busca concurso pelo nome exato."""
        return self.session.query(Concurso).filter_by(nome=nome).first()

    def list_ativos(self) -> list[Concurso]:
        """
        Lista todos os concursos com status='ativo', ordenados por ano desc.
        Usado na tela de seleção de concurso.
        """
        return (
            self.session.query(Concurso)
            .filter_by(status="ativo")
            .order_by(Concurso.ano.desc())
            .all()
        )

    def list_all(self) -> list[Concurso]:
        """Lista todos os concursos (inclusive arquivados)."""
        return (
            self.session.query(Concurso)
            .order_by(Concurso.ano.desc())
            .all()
        )

    # ----------------------------------------------------------
    # ESCRITA
    # ----------------------------------------------------------

    def create(self, data: dict) -> Concurso:
        """
        Cria novo concurso.
        data esperado:
        {
            "nome": str,
            "orgao": str,
            "banca": str | None,
            "cargo": str | None,
            "ano": int | None,
            "tem_redacao": bool,
            "tipo_redacao": str | None,
            "edital_filename": str | None,
            "edital_raw_text": str | None,
        }
        """
        concurso = Concurso(
            nome=data["nome"],
            orgao=data["orgao"],
            banca=data.get("banca"),
            cargo=data.get("cargo"),
            ano=data.get("ano"),
            tem_redacao=data.get("tem_redacao", False),
            tipo_redacao=data.get("tipo_redacao"),
            edital_filename=data.get("edital_filename"),
            edital_raw_text=data.get("edital_raw_text"),
            status="ativo",
            ativo=False,  # não ativa automaticamente — usuário escolhe
        )
        self.session.add(concurso)
        self.session.commit()
        self.session.refresh(concurso)
        logger.info(f"Concurso criado: {concurso.nome} (id={concurso.id})")
        return concurso

    def set_ativo(self, concurso_id: int) -> Optional[Concurso]:
        """
        Define o concurso ativo.
        Desativa todos os outros antes de ativar o escolhido.
        Regra de negócio: apenas 1 concurso ativo por vez.
        """
        # Desativa todos
        self.session.query(Concurso).update({"ativo": False})

        # Ativa o escolhido
        concurso = self.session.get(Concurso, concurso_id)
        if not concurso:
            logger.warning(f"Concurso id={concurso_id} não encontrado.")
            self.session.commit()
            return None

        concurso.ativo = True
        self.session.commit()
        self.session.refresh(concurso)
        logger.info(f"Concurso ativo definido: {concurso.nome}")
        return concurso

    def arquivar(self, concurso_id: int) -> Optional[Concurso]:
        """
        Arquiva um concurso (não deleta — preserva histórico).
        Se for o ativo, remove o status ativo também.
        """
        concurso = self.session.get(Concurso, concurso_id)
        if not concurso:
            return None

        concurso.status = "arquivado"
        concurso.ativo = False
        self.session.commit()
        self.session.refresh(concurso)
        logger.info(f"Concurso arquivado: {concurso.nome}")
        return concurso


# ============================================================
# CONCURSO MATERIA REPOSITORY
# ============================================================
class ConcursoMateriaRepository:
    """CRUD para matérias de um concurso."""

    def __init__(self, session: Session):
        self.session = session

    def get_by_concurso(
        self,
        concurso_id: int,
        apenas_ativas: bool = True,
    ) -> list[ConcursoMateria]:
        """
        Lista matérias de um concurso, ordenadas por 'ordem'.
        Usado para montar seletores de matéria na UI.
        """
        query = self.session.query(ConcursoMateria).filter_by(
            concurso_id=concurso_id
        )
        if apenas_ativas:
            query = query.filter_by(ativo=True)
        return query.order_by(ConcursoMateria.ordem).all()

    def get_by_prova(
        self,
        concurso_id: int,
        prova: str,
        apenas_ativas: bool = True,
    ) -> list[ConcursoMateria]:
        """
        Lista matérias filtradas por prova (P1, P2...).
        Usado para montar o simulado por prova.
        """
        query = self.session.query(ConcursoMateria).filter_by(
            concurso_id=concurso_id,
            prova=prova,
        )
        if apenas_ativas:
            query = query.filter_by(ativo=True)
        return query.order_by(ConcursoMateria.ordem).all()

    def get_nomes_normalizados(self, concurso_id: int) -> list[str]:
        """
        Retorna lista de materia_nome normalizados do concurso.
        Usado para filtrar queries no Qdrant.
        Ex: ["direito_constitucional", "banco_de_dados", ...]
        """
        rows = (
            self.session.query(ConcursoMateria.materia_nome)
            .filter_by(concurso_id=concurso_id, ativo=True)
            .order_by(ConcursoMateria.ordem)
            .all()
        )
        return [row.materia_nome for row in rows]

    def create_bulk(
        self,
        concurso_id: int,
        materias: list[dict],
    ) -> list[ConcursoMateria]:
        """
        Cria múltiplas matérias para um concurso.
        Cada dict esperado:
        {
            "materia_nome": str,        # normalizado, bate com Qdrant
            "materia_display": str,     # amigável para UI
            "num_questoes": int | None,
            "peso": float | None,
            "prova": str | None,        # "P1", "P2"
            "ordem": int,
        }
        Ignora silenciosamente matérias duplicadas (mesmo concurso_id + nome).
        """
        criadas = []
        for i, data in enumerate(materias):
            existing = (
                self.session.query(ConcursoMateria)
                .filter_by(
                    concurso_id=concurso_id,
                    materia_nome=data["materia_nome"],
                )
                .first()
            )
            if existing:
                logger.debug(
                    f"Matéria já existe, ignorada: {data['materia_nome']}"
                )
                continue

            materia = ConcursoMateria(
                concurso_id=concurso_id,
                materia_nome=data["materia_nome"],
                materia_display=data.get("materia_display"),
                num_questoes=data.get("num_questoes"),
                peso=data.get("peso"),
                prova=data.get("prova"),
                ordem=data.get("ordem", i),
                ativo=True,
            )
            self.session.add(materia)
            criadas.append(materia)

        self.session.commit()
        for m in criadas:
            self.session.refresh(m)

        logger.info(
            f"Matérias criadas para concurso_id={concurso_id}: "
            f"{len(criadas)} novas."
        )
        return criadas

    def toggle_ativo(
        self, concurso_id: int, materia_nome: str, ativo: bool
    ) -> Optional[ConcursoMateria]:
        """
        Ativa ou desativa uma matéria individualmente.
        Usuário pode desativar matérias que não estudará.
        """
        materia = (
            self.session.query(ConcursoMateria)
            .filter_by(concurso_id=concurso_id, materia_nome=materia_nome)
            .first()
        )
        if not materia:
            return None

        materia.ativo = ativo
        self.session.commit()
        self.session.refresh(materia)
        return materia


# ============================================================
# TEMA REDACAO REPOSITORY
# ============================================================
class TemaRedacaoRepository:
    """CRUD para temas de redação vinculados a concursos."""

    def __init__(self, session: Session):
        self.session = session

    def get_proximo_nao_usado(
        self, concurso_id: int
    ) -> Optional[TemaRedacao]:
        """
        Retorna o próximo tema não usado para o concurso.
        Ordem: temas do edital primeiro, depois sugeridos por LLM.
        """
        return (
            self.session.query(TemaRedacao)
            .filter_by(concurso_id=concurso_id, usado=False)
            .order_by(
                # "edital" vem antes de "sugerido_llm" alfabeticamente
                TemaRedacao.origem.asc(),
                TemaRedacao.created_at.asc(),
            )
            .first()
        )

    def get_by_concurso(
        self, concurso_id: int, apenas_nao_usados: bool = False
    ) -> list[TemaRedacao]:
        """Lista todos os temas de um concurso."""
        query = self.session.query(TemaRedacao).filter_by(
            concurso_id=concurso_id
        )
        if apenas_nao_usados:
            query = query.filter_by(usado=False)
        return query.order_by(TemaRedacao.created_at.asc()).all()

    def create(self, concurso_id: int, data: dict) -> TemaRedacao:
        """
        Cria novo tema de redação.
        data esperado:
        {
            "tema": str,
            "textos_motivadores": list | None,
            "origem": "edital" | "sugerido_llm",
            "llm_gerador": str | None,
        }
        """
        tema = TemaRedacao(
            concurso_id=concurso_id,
            tema=data["tema"],
            textos_motivadores=data.get("textos_motivadores"),
            origem=data.get("origem", "sugerido_llm"),
            llm_gerador=data.get("llm_gerador"),
            usado=False,
        )
        self.session.add(tema)
        self.session.commit()
        self.session.refresh(tema)
        logger.debug(
            f"Tema criado para concurso_id={concurso_id}: "
            f"{str(tema.tema)[:60]}"
        )
        return tema

    def marcar_usado(self, tema_id: int) -> Optional[TemaRedacao]:
        """
        Marca tema como usado após apresentar ao usuário.
        Evita repetição de temas na mesma sessão de estudos.
        """
        tema = self.session.get(TemaRedacao, tema_id)
        if not tema:
            return None

        tema.usado = True
        self.session.commit()
        self.session.refresh(tema)
        return tema

    def count_disponiveis(self, concurso_id: int) -> int:
        """
        Conta temas ainda não usados para o concurso.
        Usado para decidir se o LLM deve gerar novos temas.
        """
        return (
            self.session.query(TemaRedacao)
            .filter_by(concurso_id=concurso_id, usado=False)
            .count()
        )
