# services/audit_service.py
"""
AuditService — Conferência de fechamento e geração de Alertas Críticos.

Fórmula:
  Soma(Dinheiro + Moedas + Cartões + PIX + Vales) − Total Vendas

Regra:
  |diferença| > R$ 10,00  →  AlertaCritico (bot pergunta ao frentista)
  |diferença| ≤ R$ 10,00  →  ResultadoConferencia normal (Sobra/Falta tolerável)
"""
from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from core.config import settings
from core.logging import get_logger
from services.accounting_service import FechamentoContabilizado, AccountingEntry
from models.accounts import TipoLancamento

logger = get_logger(__name__)


# ─── Enums e Modelos ─────────────────────────────────────────────────────────

class SituacaoConferencia(str, Enum):
    OK = "OK"                          # diferença dentro do tolerado
    SOBRA = "SOBRA"                    # prestado > vendas (dinheiro a mais)
    FALTA = "FALTA"                    # prestado < vendas (dinheiro a menos)
    ALERTA_CRITICO = "ALERTA_CRITICO"  # |diferença| > threshold


@dataclass
class DetalheConferencia:
    """Detalhamento por tipo de entrada para o relatório de conferência."""
    total_dinheiro: float = 0.0
    total_moedas: float = 0.0
    total_cartoes: float = 0.0
    total_pix: float = 0.0
    total_vales: float = 0.0
    total_despesas: float = 0.0

    @property
    def soma_prestado(self) -> float:
        """Soma de TODAS as entradas positivas (receitas + vales)."""
        return round(
            self.total_dinheiro
            + self.total_moedas
            + self.total_cartoes
            + self.total_pix
            + self.total_vales,
            2,
        )


@dataclass
class AlertaCritico:
    """
    Objeto retornado quando a divergência excede o threshold.
    O Telegram bot usa este objeto para formatar a pergunta ao frentista.
    """
    session_id: str
    frentista_telegram_id: Optional[int]
    diferenca: float                       # positivo = sobra, negativo = falta
    total_vendas: float
    soma_prestado: float
    detalhe: DetalheConferencia
    mensagem_bot: str                      # Texto pronto para enviar no Telegram
    justificativa: Optional[str] = None    # Preenchido pelo frentista após receber o alerta
    threshold_usado: float = settings.DIVERGENCE_THRESHOLD_BRL


@dataclass
class ResultadoConferencia:
    """Resultado completo da conferência. Contém ou não um AlertaCritico."""
    session_id: str
    situacao: SituacaoConferencia
    diferenca: float               # (+) = sobra, (−) = falta
    total_vendas: Optional[float]
    soma_prestado: float
    detalhe: DetalheConferencia
    alerta: Optional[AlertaCritico] = None
    observacoes: list[str] = field(default_factory=list)

    @property
    def is_critico(self) -> bool:
        return self.alerta is not None


# ─── Service ──────────────────────────────────────────────────────────────────

class AuditService:
    """
    Realiza a conferência do fechamento contabilizado.
    Threshold de R$ 10,00 configurável no .env (DIVERGENCE_THRESHOLD_BRL).
    """

    def __init__(self) -> None:
        self.threshold = settings.DIVERGENCE_THRESHOLD_BRL
        logger.info(
            "AuditService inicializado. Threshold: R$ %.2f", self.threshold
        )

    def conferir(
        self,
        fc: FechamentoContabilizado,
        frentista_telegram_id: Optional[int] = None,
    ) -> ResultadoConferencia:
        """
        Executa a conferência completa.

        Args:
            fc: FechamentoContabilizado produzido pelo AccountingService.
            frentista_telegram_id: para incluir no AlertaCritico.

        Returns:
            ResultadoConferencia (com alerta se divergência > threshold).
        """
        detalhe = self._calcular_detalhe(fc.entradas)
        soma = detalhe.soma_prestado

        total_vendas = fc.total_vendas or 0.0
        diferenca = round(soma - total_vendas, 2)

        observacoes: list[str] = []

        # Situação
        if abs(diferenca) <= self.threshold:
            if diferenca > 0:
                situacao = SituacaoConferencia.SOBRA
                observacoes.append(f"Sobra de R$ {diferenca:.2f} (dentro do tolerado).")
            elif diferenca < 0:
                situacao = SituacaoConferencia.FALTA
                observacoes.append(f"Falta de R$ {abs(diferenca):.2f} (dentro do tolerado).")
            else:
                situacao = SituacaoConferencia.OK
                observacoes.append("Caixa fechado zerado. ✅")
        else:
            situacao = SituacaoConferencia.ALERTA_CRITICO

        # Monta alerta se necessário
        alerta = None
        if situacao == SituacaoConferencia.ALERTA_CRITICO:
            alerta = self._criar_alerta(
                fc.session_id,
                frentista_telegram_id,
                diferenca,
                total_vendas,
                soma,
                detalhe,
            )
            observacoes.append(
                f"⚠️ ALERTA CRÍTICO: divergência de R$ {abs(diferenca):.2f} "
                f"({'sobra' if diferenca > 0 else 'falta'}) — acima do threshold de "
                f"R$ {self.threshold:.0f}."
            )

        resultado = ResultadoConferencia(
            session_id=fc.session_id,
            situacao=situacao,
            diferenca=diferenca,
            total_vendas=total_vendas,
            soma_prestado=soma,
            detalhe=detalhe,
            alerta=alerta,
            observacoes=observacoes,
        )

        logger.info(
            "[Audit] sessao=%s | situação=%s | diferença=R$%.2f | "
            "vendas=R$%.2f | prestado=R$%.2f",
            fc.session_id, situacao.value, diferenca, total_vendas, soma,
        )
        return resultado

    # ── Internos ──────────────────────────────────────────────────────────────

    @staticmethod
    def _calcular_detalhe(entradas: list[AccountingEntry]) -> DetalheConferencia:
        d = DetalheConferencia()
        for e in entradas:
            codigo = e.codigo_conta
            valor = e.valor
            # Cartões
            if codigo in ("1.01.02.001", "1.01.02.002"):
                d.total_cartoes += valor
            # PIX
            elif codigo == "1.01.02.003":
                d.total_pix += valor
            # Espécie — dinheiro
            elif codigo == "1.01.01.001":
                desc = e.descricao_original.lower()
                if "moeda" in desc:
                    d.total_moedas += valor
                else:
                    d.total_dinheiro += valor
            # Vale
            elif codigo == "1.01.01.003":
                d.total_vales += valor
            # Despesas (não somam ao prestado)
            elif e.tipo_lancamento == TipoLancamento.DESPESA.value:
                d.total_despesas += valor

        d.total_dinheiro = round(d.total_dinheiro, 2)
        d.total_moedas = round(d.total_moedas, 2)
        d.total_cartoes = round(d.total_cartoes, 2)
        d.total_pix = round(d.total_pix, 2)
        d.total_vales = round(d.total_vales, 2)
        d.total_despesas = round(d.total_despesas, 2)
        return d

    def _criar_alerta(
        self,
        session_id: str,
        frentista_id: Optional[int],
        diferenca: float,
        total_vendas: float,
        soma_prestado: float,
        detalhe: DetalheConferencia,
    ) -> AlertaCritico:
        tipo_div = "SOBRA" if diferenca > 0 else "FALTA"
        abs_div = abs(diferenca)

        mensagem = (
            f"🚨 *ALERTA DE CAIXA — {tipo_div} DE R$ {abs_div:.2f}*\n\n"
            f"📊 *Resumo:*\n"
            f"  Dinheiro:  R$ {detalhe.total_dinheiro:.2f}\n"
            f"  Moedas:    R$ {detalhe.total_moedas:.2f}\n"
            f"  Cartões:   R$ {detalhe.total_cartoes:.2f}\n"
            f"  PIX:       R$ {detalhe.total_pix:.2f}\n"
            f"  Vales:     R$ {detalhe.total_vales:.2f}\n"
            f"  ─────────────────────\n"
            f"  *PRESTADO: R$ {soma_prestado:.2f}*\n"
            f"  *VENDAS:   R$ {total_vendas:.2f}*\n"
            f"  *DIFERENÇA: R$ {diferenca:+.2f}*\n\n"
            f"❓ Por que o caixa está {'sobrando' if diferenca > 0 else 'faltando'} "
            f"R$ {abs_div:.2f}?"
        )

        return AlertaCritico(
            session_id=session_id,
            frentista_telegram_id=frentista_id,
            diferenca=diferenca,
            total_vendas=total_vendas,
            soma_prestado=soma_prestado,
            detalhe=detalhe,
            mensagem_bot=mensagem,
            threshold_usado=self.threshold,
        )
