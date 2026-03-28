# services/uncertainty_service.py
"""
UncertaintyService — Heurística de Incerteza Adaptativa.

Fase Alfa (comportamento padrão):
  threshold_inicial = 0.90  → sistema é CAUTELOSO
  Se confiança OCR < threshold em QUALQUER campo → gera pergunta obrigatória

Redução Gradual (aprendizado):
  A cada lote de N confirmações sem correção, o threshold cai um passo.
  Limites: 0.90 (alfa) → 0.75 (operacional) → não cai abaixo de 0.60

  Fórmula de adaptação:
    novo_threshold = max(THRESHOLD_MIN, threshold_atual - PASSO * taxa_acerto)

Memória de Erro:
  Quando o usuário corrige um mapeamento (gateway, bandeira, código):
    → Salva ErroMemoria (texto_detectado + padrão correto)
    → Na próxima vez que o padrão aparecer, usa o mapeamento correto
    → Aumenta a confiança do acerto registrado

Aprendizado por Confirmação:
  Confirmação = usuário disse "Sim, está correto"
    → Incrementa total_confirmacoes do User
    → Salva HandwritingPatch no banco
    → Recalcula threshold se atingir CONFIRMACOES_POR_CICLO
"""
from __future__ import annotations
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional, Any

from core.logging import get_logger
from models.user import User, UserAction, ActionType

logger = get_logger(__name__)


# ─── Constantes de Calibração ─────────────────────────────────────────────────

THRESHOLD_ALFA        = 0.90   # padrão fase alfa — muito cauteloso
THRESHOLD_OPERACIONAL = 0.75   # alvo após rodagem suficiente
THRESHOLD_MIN         = 0.60   # nunca cai abaixo disso
PASSO_REDUCAO         = 0.02   # reduz 2pp por ciclo de aprendizado
CONFIRMACOES_POR_CICLO = 20    # confirmações necessárias para revisar threshold
TAXA_ACERTO_MINIMA    = 0.80   # threshold só cai se taxa_acerto >= 80%


# ─── Modelos ──────────────────────────────────────────────────────────────────

class TipoIncerteza(str, Enum):
    VALOR     = "VALOR"
    GATEWAY   = "GATEWAY"
    BANDEIRA  = "BANDEIRA"
    NOME      = "NOME"
    HORARIO   = "HORARIO"
    CODIGO    = "CODIGO"


@dataclass
class CampoIncerto:
    """Um campo que ficou abaixo do threshold de confiança."""
    campo: str
    tipo: TipoIncerteza
    valor_ocr: Optional[str]          # o que o OCR leu
    confianca_ocr: float
    threshold_exigido: float
    pergunta_telegram: str             # texto da pergunta para o frentista
    opcoes: list[str] = field(default_factory=list)  # botões inline


@dataclass
class AnaliseIncerteza:
    """
    Resultado da análise de incerteza de um campo ou conjunto de campos.
    Se campos_incertos não está vazio, DEVE-SE perguntar ao frentista.
    """
    session_id: str
    user_telegram_id: int
    threshold_usado: float
    campos_incertos: list[CampoIncerto] = field(default_factory=list)
    campos_ok: list[str] = field(default_factory=list)
    deve_perguntar: bool = False       # True se há campos_incertos

    def __post_init__(self):
        self.deve_perguntar = len(self.campos_incertos) > 0


@dataclass
class ErroMemoria:
    """
    Memória de um mapeamento incorreto corrigido pelo usuário.
    Prioridade máxima nas futuras classificações.
    """
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    user_telegram_id: int = 0
    company_id: str = ""

    # O padrão que gerou o erro
    texto_detectado: str = ""
    campo_afetado: str = ""

    # O que o sistema sugeriu vs. o que estava correto
    valor_sugerido: str = ""
    valor_correto: str = ""

    # Para mapeamentos de conta
    codigo_sugerido: Optional[str] = None
    codigo_correto: Optional[str] = None

    # Metadados de aprendizado
    vezes_visto: int = 0
    confianca_regra: float = 1.0       # começa com confiança máxima
    criado_em: datetime = field(default_factory=datetime.utcnow)
    ultima_aplicacao: Optional[datetime] = None

    def aplicar(self) -> None:
        self.vezes_visto += 1
        self.ultima_aplicacao = datetime.utcnow()


@dataclass
class ResultadoAprendizado:
    """Retorno de confirmar_leitura() e registrar_correcao()."""
    user_telegram_id: int
    threshold_anterior: float
    threshold_novo: float
    threshold_reduziu: bool
    mensagem: str


# ─── Service ──────────────────────────────────────────────────────────────────

class UncertaintyService:
    """
    Gerencia a heurística de incerteza adaptativa.
    Instância única por aplicação — mantém memória de erros em memória
    (persistência no banco feita pelo LearningService).
    """

    def __init__(self) -> None:
        # Memória de erros em cache: (texto_norm, campo) → ErroMemoria
        self._erros: list[ErroMemoria] = []
        # Ciclos de confirmação por usuário: telegram_id → count desde último ciclo
        self._ciclos: dict[int, int] = {}
        logger.info(
            "UncertaintyService inicializado. threshold_alfa=%.2f", THRESHOLD_ALFA
        )

    # ── API Principal ─────────────────────────────────────────────────────────

    def analisar_campos(
        self,
        session_id: str,
        user: User,
        campos: dict[str, tuple[Optional[str], float]],
        # campos = {nome_campo: (valor_ocr, confianca_ocr)}
    ) -> AnaliseIncerteza:
        """
        Analisa um conjunto de campos e determina quais precisam de confirmação.

        Args:
            session_id: ID da sessão atual
            user: User com threshold_atual já carregado
            campos: Dict de {campo: (valor_lido, confianca)}

        Returns:
            AnaliseIncerteza com lista de campos incertos e perguntas prontas.
        """
        threshold = user.threshold_atual
        incertos = []
        ok = []

        for campo, (valor_ocr, confianca) in campos.items():
            # Verifica se há ErroMemoria que contradiz o valor atual
            erro_mem = self._buscar_erro(campo, valor_ocr or "", user.telegram_id)
            if erro_mem:
                # Confiança forçada a zero — sistema SABE que já errou aqui antes
                confianca = 0.0
                logger.debug(
                    "[Uncertainty] ErroMemoria ativa: campo=%s valor_sugerido=%s → correto=%s",
                    campo, erro_mem.valor_sugerido, erro_mem.valor_correto,
                )

            if confianca < threshold:
                incertos.append(
                    CampoIncerto(
                        campo=campo,
                        tipo=_tipo_por_campo(campo),
                        valor_ocr=valor_ocr,
                        confianca_ocr=confianca,
                        threshold_exigido=threshold,
                        pergunta_telegram=_gerar_pergunta(campo, valor_ocr, confianca, erro_mem),
                        opcoes=_opcoes_por_campo(campo),
                    )
                )
            else:
                ok.append(campo)

        analise = AnaliseIncerteza(
            session_id=session_id,
            user_telegram_id=user.telegram_id,
            threshold_usado=threshold,
            campos_incertos=incertos,
            campos_ok=ok,
        )

        if analise.deve_perguntar:
            logger.info(
                "[Uncertainty] %d campo(s) incerto(s) para telegram_id=%d (threshold=%.2f): %s",
                len(incertos), user.telegram_id, threshold,
                [c.campo for c in incertos],
            )
        return analise

    def confirmar_leitura(
        self,
        user: User,
        campo: str,
        valor_confirmado: str,
        confianca_ocr: float,
    ) -> ResultadoAprendizado:
        """
        Registra que o usuário CONFIRMOU a leitura do OCR (estava correto).
        Incrementa contador e verifica se o threshold deve ser reduzido.
        """
        tid = user.telegram_id
        self._ciclos[tid] = self._ciclos.get(tid, 0) + 1
        ciclo_atual = self._ciclos[tid]

        threshold_anterior = user.threshold_atual
        threshold_novo = threshold_anterior
        reduziu = False

        # Verifica se atingiu CONFIRMACOES_POR_CICLO e taxa_acerto é boa
        if ciclo_atual >= CONFIRMACOES_POR_CICLO:
            if user.taxa_acerto >= TAXA_ACERTO_MINIMA:
                threshold_novo = max(
                    THRESHOLD_MIN,
                    threshold_anterior - PASSO_REDUCAO,
                )
                reduziu = threshold_novo < threshold_anterior
                self._ciclos[tid] = 0  # reinicia ciclo
                logger.info(
                    "[Uncertainty] Threshold reduzido: telegram_id=%d %.2f → %.2f "
                    "(taxa_acerto=%.1f%%, confirmações=%d)",
                    tid, threshold_anterior, threshold_novo,
                    user.taxa_acerto * 100, ciclo_atual,
                )

        msg = (
            f"✅ Leitura confirmada! "
            + (
                f"Threshold reduzido para {threshold_novo:.0%} 🎯"
                if reduziu
                else f"({ciclo_atual}/{CONFIRMACOES_POR_CICLO} confirmações neste ciclo)"
            )
        )

        return ResultadoAprendizado(
            user_telegram_id=tid,
            threshold_anterior=threshold_anterior,
            threshold_novo=threshold_novo,
            threshold_reduziu=reduziu,
            mensagem=msg,
        )

    def registrar_correcao(
        self,
        user: User,
        campo: str,
        valor_ocr: str,
        valor_correto: str,
        codigo_sugerido: Optional[str] = None,
        codigo_correto: Optional[str] = None,
    ) -> ErroMemoria:
        """
        Registra que o usuário CORRIGIU a leitura.
        Cria/atualiza uma ErroMemoria para evitar o mesmo erro no futuro.
        Nota: NÃO reduz o threshold — erro aumenta a cautela.
        """
        # Verifica se já existe memória para este padrão
        existente = self._buscar_erro(campo, valor_ocr, user.telegram_id)
        if existente:
            existente.vezes_visto += 1
            existente.valor_correto = valor_correto
            if codigo_correto:
                existente.codigo_correto = codigo_correto
            existente.ultima_aplicacao = datetime.utcnow()
            logger.info(
                "[Uncertainty] ErroMemoria atualizada: campo=%s '%s'→'%s' (visto %dx)",
                campo, valor_ocr, valor_correto, existente.vezes_visto,
            )
            return existente

        erro = ErroMemoria(
            user_telegram_id=user.telegram_id,
            company_id=user.company_id,
            texto_detectado=valor_ocr.lower().strip(),
            campo_afetado=campo,
            valor_sugerido=valor_ocr,
            valor_correto=valor_correto,
            codigo_sugerido=codigo_sugerido,
            codigo_correto=codigo_correto,
        )
        self._erros.append(erro)
        logger.info(
            "[Uncertainty] Nova ErroMemoria: campo=%s '%s'→'%s' | "
            "conta: %s→%s | telegram_id=%d",
            campo, valor_ocr, valor_correto,
            codigo_sugerido or "?", codigo_correto or "?",
            user.telegram_id,
        )
        return erro

    def threshold_para_user(self, user: User) -> float:
        """Retorna o threshold de confiança efetivo para o usuário."""
        return user.threshold_atual

    def buscar_correcao_memorizada(
        self,
        campo: str,
        valor_detectado: str,
        telegram_id: int,
    ) -> Optional[ErroMemoria]:
        """
        Verifica se há uma correção memorizada para este padrão.
        Retorna ErroMemoria ou None.
        Chamado pelo AccountingService antes de classificar.
        """
        return self._buscar_erro(campo, valor_detectado, telegram_id)

    def carregar_erros(self, erros: list[ErroMemoria]) -> None:
        """Carrega memórias de erro do banco no startup."""
        self._erros = erros
        logger.info("[Uncertainty] %d memórias de erro carregadas.", len(erros))

    def exportar_erros(self) -> list[dict[str, Any]]:
        """Serializa todas as ErroMemoria para persistência."""
        return [
            {
                "id": e.id,
                "user_telegram_id": e.user_telegram_id,
                "company_id": e.company_id,
                "texto_detectado": e.texto_detectado,
                "campo_afetado": e.campo_afetado,
                "valor_sugerido": e.valor_sugerido,
                "valor_correto": e.valor_correto,
                "codigo_sugerido": e.codigo_sugerido,
                "codigo_correto": e.codigo_correto,
                "vezes_visto": e.vezes_visto,
                "confianca_regra": e.confianca_regra,
                "criado_em": e.criado_em.isoformat(),
                "ultima_aplicacao": e.ultima_aplicacao.isoformat() if e.ultima_aplicacao else None,
            }
            for e in self._erros
        ]

    # ── Internos ──────────────────────────────────────────────────────────────

    def _buscar_erro(
        self, campo: str, valor: str, telegram_id: int
    ) -> Optional[ErroMemoria]:
        """Busca ErroMemoria por campo + valor detectado + usuário."""
        valor_norm = valor.lower().strip()
        for e in self._erros:
            if (
                e.campo_afetado == campo
                and e.texto_detectado == valor_norm
                and (e.user_telegram_id == telegram_id or e.user_telegram_id == 0)
            ):
                return e
        return None


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _tipo_por_campo(campo: str) -> TipoIncerteza:
    mapa = {
        "valor": TipoIncerteza.VALOR,
        "gateway": TipoIncerteza.GATEWAY,
        "bandeira": TipoIncerteza.BANDEIRA,
        "nome": TipoIncerteza.NOME,
        "horario": TipoIncerteza.HORARIO,
        "hora": TipoIncerteza.HORARIO,
        "codigo_conta": TipoIncerteza.CODIGO,
    }
    return mapa.get(campo.lower(), TipoIncerteza.VALOR)


def _gerar_pergunta(
    campo: str,
    valor_ocr: Optional[str],
    confianca: float,
    erro_mem: Optional[ErroMemoria],
) -> str:
    lido = f"*{valor_ocr}*" if valor_ocr else "_não lido_"
    conf_pct = f"{confianca:.0%}"

    if erro_mem:
        return (
            f"⚠️ Este campo já gerou correção antes.\n"
            f"OCR leu: {lido}\n"
            f"Na última vez estava errado → correto era: *{erro_mem.valor_correto}*\n"
            f"Confirma que desta vez é: *{valor_ocr}*?"
        )

    perguntas = {
        "valor":       f"❓ Não tenho certeza do *valor* (li {lido}, confiança {conf_pct}).\nQual é o valor correto? (Ex: 57,50)",
        "gateway":     f"❓ Qual é o *gateway/maquininha*? (li {lido}, confiança {conf_pct})\nPagBank, PagPix ou Premmia?",
        "bandeira":    f"❓ Qual é a *bandeira* do cartão? (li {lido}, confiança {conf_pct})",
        "nome":        f"❓ Não identifiquei o *nome do beneficiário* (li {lido}, confiança {conf_pct}).\nQuem recebeu este valor?",
        "horario":     f"❓ Qual foi o *horário* da transação? (li {lido}, confiança {conf_pct})\n(Ex: 14:30 — ou deixo padrão 14:59:59?)",
        "hora":        f"❓ Qual foi o *horário*? (li {lido}, confiança {conf_pct})",
        "codigo_conta": f"❓ Não tenho certeza do *código contábil* para {lido} (confiança {conf_pct}).\nPode confirmar a classificação?",
    }
    return perguntas.get(
        campo.lower(),
        f"❓ Campo *{campo}*: li {lido} com confiança {conf_pct}. Confirma?",
    )


def _opcoes_por_campo(campo: str) -> list[str]:
    opcoes = {
        "gateway":  ["PagBank", "PagPix", "Premmia"],
        "bandeira": ["Visa", "Mastercard", "Elo", "Maestro", "PIX", "Premmia"],
        "horario":  ["Usar 14:59:59", "Digitar horário"],
        "hora":     ["Usar 14:59:59", "Digitar horário"],
    }
    return opcoes.get(campo.lower(), [])
