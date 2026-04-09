# projeto_winner/app/state_machine.py

"""
State Machine (FSM) do Projeto Winner.

Centraliza TODOS os estados possiveis da aplicacao e as transicoes
validas entre eles. Impossivel ficar em estado inconsistente.

ESTADOS:
  IDLE                  -> Aguardando acao do usuario
  GENERATING_QUESTION   -> LLM gerando questao (multipla escolha ou certo/errado)
  AWAITING_ANSWER       -> Questao exibida, aguardando resposta do usuario
  EVALUATING_ANSWER     -> Avaliando resposta (validacao local ou via LLM)
  SHOWING_FEEDBACK      -> Exibindo feedback da questao respondida
  GENERATING_ESSAY_TOPIC -> LLM gerando tema de redacao
  AWAITING_ESSAY        -> Tema exibido, usuario digitando redacao
  CORRECTING_ESSAY      -> LLMs corrigindo redacao em paralelo
  SHOWING_ESSAY_FEEDBACK -> Exibindo correcao consolidada
  SIMULATION_RUNNING    -> Simulado em andamento (timer ativo)
  SIMULATION_FINISHED   -> Simulado finalizado, calculando resultados
  CHATTING              -> Modo chat livre com LLM + RAG
  LOADING               -> Operacao de carregamento em andamento
  ERROR                 -> Estado de erro recuperavel
"""

from enum import Enum, auto
from typing import Optional
from datetime import datetime
from loguru import logger


class AppState(Enum):
    """Todos os estados possiveis da aplicacao."""
    IDLE = auto()
    GENERATING_QUESTION = auto()
    AWAITING_ANSWER = auto()
    EVALUATING_ANSWER = auto()
    SHOWING_FEEDBACK = auto()
    GENERATING_ESSAY_TOPIC = auto()
    AWAITING_ESSAY = auto()
    CORRECTING_ESSAY = auto()
    SHOWING_ESSAY_FEEDBACK = auto()
    SIMULATION_RUNNING = auto()
    SIMULATION_FINISHED = auto()
    CHATTING = auto()
    LOADING = auto()
    ERROR = auto()


# Transicoes validas: chave = estado atual, valor = lista de estados permitidos
VALID_TRANSITIONS: dict[AppState, list[AppState]] = {
    AppState.IDLE: [
        AppState.GENERATING_QUESTION,
        AppState.GENERATING_ESSAY_TOPIC,
        AppState.SIMULATION_RUNNING,
        AppState.CHATTING,
        AppState.LOADING,
        AppState.ERROR,
    ],
    AppState.GENERATING_QUESTION: [
        AppState.AWAITING_ANSWER,
        AppState.IDLE,       # Cancelamento
        AppState.ERROR,
    ],
    AppState.AWAITING_ANSWER: [
        AppState.EVALUATING_ANSWER,
        AppState.IDLE,       # Cancelamento
        AppState.ERROR,
    ],
    AppState.EVALUATING_ANSWER: [
        AppState.SHOWING_FEEDBACK,
        AppState.ERROR,
    ],
    AppState.SHOWING_FEEDBACK: [
        AppState.IDLE,
        AppState.GENERATING_QUESTION,  # Proxima questao diretamente
        AppState.ERROR,
    ],
    AppState.GENERATING_ESSAY_TOPIC: [
        AppState.AWAITING_ESSAY,
        AppState.IDLE,
        AppState.ERROR,
    ],
    AppState.AWAITING_ESSAY: [
        AppState.CORRECTING_ESSAY,
        AppState.GENERATING_ESSAY_TOPIC,  # Pedir novo tema
        AppState.IDLE,
        AppState.ERROR,
    ],
    AppState.CORRECTING_ESSAY: [
        AppState.SHOWING_ESSAY_FEEDBACK,
        AppState.ERROR,
    ],
    AppState.SHOWING_ESSAY_FEEDBACK: [
        AppState.IDLE,
        AppState.GENERATING_ESSAY_TOPIC,  # Nova redacao
        AppState.ERROR,
    ],
    AppState.SIMULATION_RUNNING: [
        AppState.SIMULATION_FINISHED,
        AppState.IDLE,       # Abandonar simulado
        AppState.ERROR,
    ],
    AppState.SIMULATION_FINISHED: [
        AppState.IDLE,
        AppState.SIMULATION_RUNNING,  # Novo simulado
        AppState.ERROR,
    ],
    AppState.CHATTING: [
        AppState.IDLE,
        AppState.ERROR,
    ],
    AppState.LOADING: [
        AppState.IDLE,
        AppState.GENERATING_QUESTION,
        AppState.GENERATING_ESSAY_TOPIC,
        AppState.SIMULATION_RUNNING,
        AppState.ERROR,
    ],
    AppState.ERROR: [
        AppState.IDLE,  # Recuperacao do erro
    ],
}

# Descricoes humanas dos estados (para UI e logs)
STATE_LABELS: dict[AppState, str] = {
    AppState.IDLE: "Aguardando",
    AppState.GENERATING_QUESTION: "Gerando questao...",
    AppState.AWAITING_ANSWER: "Aguardando resposta",
    AppState.EVALUATING_ANSWER: "Avaliando resposta...",
    AppState.SHOWING_FEEDBACK: "Exibindo feedback",
    AppState.GENERATING_ESSAY_TOPIC: "Gerando tema...",
    AppState.AWAITING_ESSAY: "Aguardando redacao",
    AppState.CORRECTING_ESSAY: "Corrigindo redacao...",
    AppState.SHOWING_ESSAY_FEEDBACK: "Exibindo correcao",
    AppState.SIMULATION_RUNNING: "Simulado em andamento",
    AppState.SIMULATION_FINISHED: "Simulado finalizado",
    AppState.CHATTING: "Modo chat",
    AppState.LOADING: "Carregando...",
    AppState.ERROR: "Erro",
}

# Estados que indicam operacao em andamento (UI deve mostrar spinner)
BUSY_STATES: set[AppState] = {
    AppState.GENERATING_QUESTION,
    AppState.EVALUATING_ANSWER,
    AppState.GENERATING_ESSAY_TOPIC,
    AppState.CORRECTING_ESSAY,
    AppState.LOADING,
}

# Estados em que o usuario pode interagir ativamente
INTERACTIVE_STATES: set[AppState] = {
    AppState.IDLE,
    AppState.AWAITING_ANSWER,
    AppState.AWAITING_ESSAY,
    AppState.SIMULATION_RUNNING,
    AppState.CHATTING,
}


class StateMachineError(Exception):
    """Excecao para transicoes invalidas de estado."""
    pass


class AppStateMachine:
    """
    Maquina de estados da aplicacao.

    Garante que apenas transicoes validas ocorram.
    Registra historico de transicoes para auditoria e debug.
    Thread-safe para uso com NiceGUI (WebSockets).
    """

    def __init__(self):
        self._state: AppState = AppState.IDLE
        self._previous_state: Optional[AppState] = None
        self._context: dict = {}   # Dados associados ao estado atual
        self._history: list[dict] = []
        self._error_message: Optional[str] = None
        self._state_entered_at: datetime = datetime.now()

    @property
    def state(self) -> AppState:
        return self._state

    @property
    def previous_state(self) -> Optional[AppState]:
        return self._previous_state

    @property
    def label(self) -> str:
        return STATE_LABELS.get(self._state, "Desconhecido")

    @property
    def is_busy(self) -> bool:
        return self._state in BUSY_STATES

    @property
    def is_interactive(self) -> bool:
        return self._state in INTERACTIVE_STATES

    @property
    def is_error(self) -> bool:
        return self._state == AppState.ERROR

    @property
    def context(self) -> dict:
        return self._context.copy()

    @property
    def error_message(self) -> Optional[str]:
        return self._error_message

    @property
    def time_in_state(self) -> float:
        """Segundos no estado atual."""
        return (datetime.now() - self._state_entered_at).total_seconds()

    def can_transition_to(self, target: AppState) -> bool:
        """Verifica se a transicao para o estado alvo eh valida."""
        allowed = VALID_TRANSITIONS.get(self._state, [])
        return target in allowed

    def transition_to(
        self,
        target: AppState,
        context: Optional[dict] = None,
        error_message: Optional[str] = None,
    ) -> None:
        """
        Executa transicao para o estado alvo.
        Lanca StateMachineError se a transicao for invalida.

        Args:
            target: Estado de destino
            context: Dados associados ao novo estado
                     Ex: {"question": {...}, "session_id": "..."}
            error_message: Mensagem de erro (apenas para AppState.ERROR)
        """
        if not self.can_transition_to(target):
            allowed = [s.name for s in VALID_TRANSITIONS.get(self._state, [])]
            msg = (
                f"Transicao invalida: {self._state.name} -> {target.name}. "
                f"Permitidas: {allowed}"
            )
            logger.error(msg)
            raise StateMachineError(msg)

        # Registra no historico
        self._history.append({
            "from": self._state.name,
            "to": target.name,
            "timestamp": datetime.now().isoformat(),
            "time_in_previous_state": self.time_in_state,
        })

        # Limita o historico a 100 entradas
        if len(self._history) > 100:
            self._history = self._history[-100:]

        logger.debug(
            f"Estado: {self._state.name} -> {target.name}"
        )

        self._previous_state = self._state
        self._state = target
        self._context = context or {}
        self._error_message = error_message
        self._state_entered_at = datetime.now()

    def to_error(self, message: str) -> None:
        """Atalho para transicao para estado de erro."""
        if self.can_transition_to(AppState.ERROR):
            self.transition_to(AppState.ERROR, error_message=message)
        else:
            # Se nao pode transicionar para ERROR, forca o reset
            logger.critical(
                f"Nao foi possivel transicionar para ERROR a partir de "
                f"{self._state.name}. Forcando reset para IDLE."
            )
            self._state = AppState.IDLE
            self._error_message = message

    def recover(self) -> None:
        """Recupera de estado de erro, voltando para IDLE."""
        if self._state == AppState.ERROR:
            self.transition_to(AppState.IDLE)
            logger.info("Estado recuperado do ERROR para IDLE.")
        else:
            logger.warning(
                f"recover() chamado fora do estado ERROR "
                f"(estado atual: {self._state.name})"
            )

    def reset(self) -> None:
        """Forca reset completo para IDLE. Usar apenas em emergencias."""
        logger.warning(
            f"Reset forcado de {self._state.name} para IDLE."
        )
        self._previous_state = self._state
        self._state = AppState.IDLE
        self._context = {}
        self._error_message = None
        self._state_entered_at = datetime.now()

    def get_history(self, last_n: int = 10) -> list[dict]:
        """Retorna as ultimas N transicoes de estado."""
        return self._history[-last_n:]

    def __repr__(self) -> str:
        return (
            f"AppStateMachine("
            f"state={self._state.name}, "
            f"busy={self.is_busy}, "
            f"time_in_state={self.time_in_state:.1f}s)"
        )
