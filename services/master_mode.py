# services/master_mode.py
"""
MasterMode — Middleware do Modo Treinador Master (MODO_CALIBRACAO).

Quando MODO_CALIBRACAO=True:
  - TODAS as perguntas de ambiguidade (AnaliseIncerteza) são enviadas ao Master
  - TODOS os AlertasCriticos são enviados ao Master
  - O frentista só recebe confirmação de "processando..." sem dúvidas
  - Cada resposta do Master é salva como patch + decision memory

Objetivo: Márcio valida as primeiras 150 transações, construindo a base de
conhecimento antes de liberar o sistema aos frentistas.

Fluxo:
  1. Bot recebe foto do frentista (telegram_id=X)
  2. MasterMode.deve_redirecionar() → True
  3. Pergunta vai para MASTER_TELEGRAM_ID ao invés de X
  4. Master responde via /confirmar ou /corrigir
  5. LearningService salva patch + decision
  6. Quando total_transacoes_master >= CALIBRACAO_META_TRANSACOES:
       MODO_CALIBRACAO pode ser desativado manualmente no .env
"""
from __future__ import annotations
import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, TYPE_CHECKING

from core.config import settings
from core.logging import get_logger

if TYPE_CHECKING:
    from services.audit_service import AlertaCritico, ResultadoConferencia
    from services.uncertainty_service import AnaliseIncerteza

logger = get_logger(__name__)


# ─── Status de Calibração ────────────────────────────────────────────────────

@dataclass
class StatusCalibracao:
    ativo: bool
    master_telegram_id: Optional[int]
    transacoes_validadas: int
    meta_transacoes: int
    percentual_concluido: float
    pode_desativar: bool          # True se meta atingida

    def __str__(self) -> str:
        if not self.ativo:
            return "🟢 Modo Calibração: DESATIVADO — sistema operando normalmente."
        barra = int(self.percentual_concluido / 5)  # 20 chars
        prog = "█" * barra + "░" * (20 - barra)
        status = "✅ META ATINGIDA" if self.pode_desativar else "🔄 Em andamento"
        return (
            f"🎓 *MODO CALIBRAÇÃO ATIVO*\n"
            f"[{prog}] {self.percentual_concluido:.0f}%\n"
            f"Transações: {self.transacoes_validadas}/{self.meta_transacoes}\n"
            f"Status: {status}"
        )


# ─── Envelope de Pergunta Redirecionada ──────────────────────────────────────

@dataclass
class PerguntaRedirecionada:
    """
    Encapsula uma pergunta/alerta que deveria ir ao frentista
    mas foi redirecionada ao Master.
    """
    id: str
    tipo: str                          # "ambiguidade" | "alerta_critico"
    frentista_telegram_id: int         # quem enviou a foto original
    frentista_nome: Optional[str]
    session_id: str
    payload: dict                      # AnaliseIncerteza ou AlertaCritico serializado
    mensagem_master: str               # texto formatado para o Master
    timestamp: datetime = field(default_factory=datetime.utcnow)
    respondida: bool = False
    resposta_master: Optional[dict] = None


# ─── MasterModeService ────────────────────────────────────────────────────────

class MasterModeService:
    """
    Centraliza toda a lógica do Modo Treinador Master.
    Instância singleton — use master_mode_service abaixo.
    """

    def __init__(self) -> None:
        self._transacoes_validadas: int = 0
        self._perguntas_pendentes: dict[str, PerguntaRedirecionada] = {}
        logger.info(
            "[MasterMode] Inicializado. MODO_CALIBRACAO=%s | MASTER_ID=%s",
            settings.MODO_CALIBRACAO,
            settings.MASTER_TELEGRAM_ID,
        )

    # ── Verificações ─────────────────────────────────────────────────────────

    @property
    def ativo(self) -> bool:
        return settings.MODO_CALIBRACAO and settings.MASTER_TELEGRAM_ID is not None

    @property
    def master_id(self) -> Optional[int]:
        return settings.MASTER_TELEGRAM_ID

    def deve_redirecionar(self, telegram_id: int) -> bool:
        """
        Retorna True se a pergunta deve ir ao Master ao invés do remetente.
        No modo calibração, TODOS são redirecionados — inclusive se o próprio
        Master mandar foto (para manter consistência do log).
        """
        return self.ativo

    # ── Status ───────────────────────────────────────────────────────────────

    def get_status(self) -> StatusCalibracao:
        meta = settings.CALIBRACAO_META_TRANSACOES
        pct = min(100.0, (self._transacoes_validadas / meta) * 100) if meta > 0 else 0
        return StatusCalibracao(
            ativo=self.ativo,
            master_telegram_id=self.master_id,
            transacoes_validadas=self._transacoes_validadas,
            meta_transacoes=meta,
            percentual_concluido=pct,
            pode_desativar=self._transacoes_validadas >= meta,
        )

    def incrementar_validacoes(self, n: int = 1) -> StatusCalibracao:
        self._transacoes_validadas += n
        status = self.get_status()
        if status.pode_desativar:
            logger.info(
                "[MasterMode] 🎉 Meta atingida (%d transações). "
                "Defina MODO_CALIBRACAO=False no .env para liberar aos frentistas.",
                self._transacoes_validadas,
            )
        return status

    # ── Redirecionar Ambiguidade ──────────────────────────────────────────────

    def criar_pergunta_ambiguidade(
        self,
        session_id: str,
        frentista_telegram_id: int,
        frentista_nome: Optional[str],
        campos_ambiguos: list[dict],   # lista de {campo, valor_ocr, confianca, opcoes}
    ) -> PerguntaRedirecionada:
        """
        Formata e enfileira uma pergunta de ambiguidade para o Master.
        """
        import uuid
        pergunta_id = str(uuid.uuid4())[:8]

        linhas = [
            f"🎓 *[CALIBRAÇÃO #{pergunta_id}]* Dúvida do sistema",
            f"👤 Frentista: {frentista_nome or 'ID ' + str(frentista_telegram_id)}",
            f"📋 Sessão: `{session_id}`",
            "",
            "❓ *Campos com baixa confiança:*",
        ]

        for i, c in enumerate(campos_ambiguos, 1):
            campo = c.get("campo", "?")
            valor = c.get("valor_ocr", "?")
            conf = c.get("confianca", 0.0)
            opcoes = c.get("opcoes", [])
            linhas.append(
                f"\n  {i}. *{campo}*: `{valor}` (conf: {conf:.0%})"
            )
            if opcoes:
                linhas.append(f"     Sugestões: {' | '.join(opcoes)}")

        linhas += [
            "",
            "📝 Responda com:",
            "  /ok_calibracao <id> — confirmar como está",
            "  /corrigir_calibracao <id> <campo>=<valor_correto>",
        ]

        mensagem = "\n".join(linhas)

        pergunta = PerguntaRedirecionada(
            id=pergunta_id,
            tipo="ambiguidade",
            frentista_telegram_id=frentista_telegram_id,
            frentista_nome=frentista_nome,
            session_id=session_id,
            payload={"campos_ambiguos": campos_ambiguos},
            mensagem_master=mensagem,
        )
        self._perguntas_pendentes[pergunta_id] = pergunta

        logger.info(
            "[MasterMode] Pergunta ambiguidade enfileirada: id=%s | frentista=%d | campos=%d",
            pergunta_id, frentista_telegram_id, len(campos_ambiguos),
        )
        return pergunta

    # ── Redirecionar Alerta Crítico ───────────────────────────────────────────

    def criar_alerta_critico_master(
        self,
        session_id: str,
        frentista_telegram_id: int,
        frentista_nome: Optional[str],
        alerta_mensagem: str,          # mensagem já formatada do AuditService
    ) -> PerguntaRedirecionada:
        """
        Redireciona um AlertaCritico para o Master ao invés do frentista.
        """
        import uuid
        pergunta_id = str(uuid.uuid4())[:8]

        mensagem = (
            f"🎓 *[CALIBRAÇÃO #{pergunta_id}]* Alerta Crítico de Caixa\n"
            f"👤 Frentista: {frentista_nome or 'ID ' + str(frentista_telegram_id)}\n"
            f"📋 Sessão: `{session_id}`\n\n"
            + alerta_mensagem
            + "\n\n📝 Responda com:\n"
            "  /justificar_calibracao <id> <justificativa>"
        )

        pergunta = PerguntaRedirecionada(
            id=pergunta_id,
            tipo="alerta_critico",
            frentista_telegram_id=frentista_telegram_id,
            frentista_nome=frentista_nome,
            session_id=session_id,
            payload={"alerta_mensagem": alerta_mensagem},
            mensagem_master=mensagem,
        )
        self._perguntas_pendentes[pergunta_id] = pergunta

        logger.info(
            "[MasterMode] AlertaCritico enfileirado: id=%s | frentista=%d",
            pergunta_id, frentista_telegram_id,
        )
        return pergunta

    # ── Processar Resposta do Master ──────────────────────────────────────────

    def registrar_resposta(
        self,
        pergunta_id: str,
        resposta: dict,
    ) -> Optional[PerguntaRedirecionada]:
        """
        Marca a pergunta como respondida e armazena a resposta do Master.
        Retorna None se ID não encontrado.
        """
        pergunta = self._perguntas_pendentes.get(pergunta_id)
        if not pergunta:
            logger.warning("[MasterMode] Pergunta não encontrada: %s", pergunta_id)
            return None

        pergunta.respondida = True
        pergunta.resposta_master = resposta
        self.incrementar_validacoes(1)

        logger.info(
            "[MasterMode] Resposta registrada: id=%s | tipo=%s",
            pergunta_id, pergunta.tipo,
        )
        return pergunta

    def get_pergunta(self, pergunta_id: str) -> Optional[PerguntaRedirecionada]:
        return self._perguntas_pendentes.get(pergunta_id)

    def listar_pendentes(self) -> list[PerguntaRedirecionada]:
        return [p for p in self._perguntas_pendentes.values() if not p.respondida]

    # ── Mensagem de status para o frentista ──────────────────────────────────

    @staticmethod
    def mensagem_aguarde_frentista() -> str:
        """Mensagem que o frentista recebe enquanto o Master valida."""
        return (
            "✅ *Fechamento recebido!*\n\n"
            "🎓 _Sistema em fase de calibração._\n"
            "Seus dados foram enviados para validação do gestor.\n"
            "Você receberá a confirmação em breve."
        )

    # ── Mensagem de notificação pós-resposta ─────────────────────────────────

    @staticmethod
    def mensagem_confirmado_frentista(session_id: str) -> str:
        return (
            f"✅ *Fechamento validado!*\n"
            f"Sessão `{session_id}` aprovada pelo gestor.\n"
            f"Dados registrados com sucesso."
        )


# ─── Singleton ────────────────────────────────────────────────────────────────

master_mode_service = MasterModeService()
