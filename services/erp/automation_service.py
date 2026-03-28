# services/erp/automation_service.py
"""
AutomationService — Prepara dados para a tela de Inclusão de Cartão do ERP.

Regras obrigatórias:
  - Autorização ausente → gerar DDMMAAAA + sequencial (ex: 2803202601)
  - Hora ausente        → usar 14:59:59
  - Cliente padrão      → sempre 1
  - Adquirente          → sempre PAGBANK
"""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import date, time, datetime
from typing import Optional

from core.logging import get_logger
from services.accounting_service import FechamentoContabilizado, AccountingEntry
from models.accounts import PlanoDeContas

logger = get_logger(__name__)

# Contas que representam cartão/PIX (entradas para a tela de Inclusão de Cartão)
_CONTAS_CARTAO = {
    PlanoDeContas.PAGBANK_DEBITO.codigo,
    PlanoDeContas.PAGBANK_CREDITO.codigo,
    PlanoDeContas.PAGBANK_PIX.codigo,
}


# ─── Modelos ─────────────────────────────────────────────────────────────────

@dataclass
class CardInclusaoERP:
    """
    Estrutura exata esperada pela tela de Inclusão de Cartão do ERP.
    Campos gerados automaticamente quando ausentes.
    """
    # ── Campos do ERP ──────────────────────────────────────────────────────
    CLIENTE: int = 1                       # sempre 1 (padrão)
    ADQUIRENTE: str = "PAGBANK"
    BANDEIRA: str = "DESCONHECIDA"
    MODALIDADE: str = "CREDITO_1X"
    VALOR: float = 0.0
    DATA: str = ""                         # dd/mm/aaaa
    HORARIO: str = "14:59:59"              # padrão se ausente
    AUTORIZACAO: str = ""                  # gerado se ausente

    # ── Rastreabilidade ────────────────────────────────────────────────────
    CODIGO_CONTA: str = ""
    DESCRICAO_ORIGINAL: str = ""
    CONFIANCA_OCR: float = 1.0
    REQUER_CONFIRMACAO: bool = False

    def to_dict(self) -> dict:
        return {
            "CLIENTE": self.CLIENTE,
            "ADQUIRENTE": self.ADQUIRENTE,
            "BANDEIRA": self.BANDEIRA,
            "MODALIDADE": self.MODALIDADE,
            "VALOR": self.VALOR,
            "DATA": self.DATA,
            "HORARIO": self.HORARIO,
            "AUTORIZACAO": self.AUTORIZACAO,
            "CODIGO_CONTA": self.CODIGO_CONTA,
            "_descricao_original": self.DESCRICAO_ORIGINAL,
            "_confianca_ocr": self.CONFIANCA_OCR,
            "_requer_confirmacao": self.REQUER_CONFIRMACAO,
        }


@dataclass
class PayloadERPCompleto:
    """
    Payload final pronto para envio/importação no ERP.
    """
    session_id: str
    responsavel: Optional[str]
    data_fechamento: Optional[date]
    lancamentos_cartao: list[CardInclusaoERP] = field(default_factory=list)
    lancamentos_despesa: list[dict] = field(default_factory=list)
    resumo: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "session_id": self.session_id,
            "responsavel": self.responsavel,
            "data_fechamento": self.data_fechamento.isoformat() if self.data_fechamento else None,
            "lancamentos_cartao": [c.to_dict() for c in self.lancamentos_cartao],
            "lancamentos_despesa": self.lancamentos_despesa,
            "resumo": self.resumo,
        }


# ─── Service ──────────────────────────────────────────────────────────────────

class AutomationService:
    """
    Transforma um FechamentoContabilizado no payload final do ERP,
    aplicando todas as regras de geração automática de campos.
    """

    def __init__(self) -> None:
        # Contador de sequencial por sessão: session_id → próximo número
        self._sequenciais: dict[str, int] = {}
        logger.info("AutomationService inicializado.")

    # ── API Pública ───────────────────────────────────────────────────────────

    def preparar_payload(
        self,
        fc: FechamentoContabilizado,
        data_referencia: Optional[date] = None,
    ) -> PayloadERPCompleto:
        """
        Gera o PayloadERPCompleto a partir do FechamentoContabilizado.

        Args:
            fc: Fechamento contabilizado pelo AccountingService.
            data_referencia: Data do fechamento (fallback = hoje).
        """
        data = fc.data or data_referencia or date.today()
        self._sequenciais[fc.session_id] = 1  # reset por sessão

        cartoes: list[CardInclusaoERP] = []
        despesas: list[dict] = []

        for entry in fc.entradas:
            if entry.codigo_conta in _CONTAS_CARTAO:
                card = self._montar_card(entry, data, fc.session_id)
                cartoes.append(card)
            elif entry.tipo_lancamento == "DESPESA":
                despesas.append({
                    "DESCRICAO": entry.descricao_original,
                    "VALOR": entry.valor,
                    "CODIGO_CONTA": entry.codigo_conta,
                    "DESCRICAO_CONTA": entry.descricao_conta,
                    "REQUER_JUSTIFICATIVA": entry.requer_justificativa,
                })

        resumo = self._montar_resumo(fc, cartoes, despesas)

        payload = PayloadERPCompleto(
            session_id=fc.session_id,
            responsavel=fc.responsavel,
            data_fechamento=data,
            lancamentos_cartao=cartoes,
            lancamentos_despesa=despesas,
            resumo=resumo,
        )

        logger.info(
            "[Automation] Payload pronto. sessao=%s | cartões=%d | despesas=%d",
            fc.session_id, len(cartoes), len(despesas),
        )
        return payload

    # ── Internos ──────────────────────────────────────────────────────────────

    def _montar_card(
        self,
        entry: AccountingEntry,
        data: date,
        session_id: str,
    ) -> CardInclusaoERP:
        """
        Monta um CardInclusaoERP aplicando todas as regras de geração automática.
        """
        # Detecta bandeira e modalidade a partir do código de conta e descrição
        bandeira, modalidade = self._inferir_bandeira_modalidade(entry)

        # Autorização: gera DDMMAAAA + sequencial se ausente
        autorizacao = self._gerar_autorizacao(data, session_id)

        return CardInclusaoERP(
            CLIENTE=1,
            ADQUIRENTE="PAGBANK",
            BANDEIRA=bandeira,
            MODALIDADE=modalidade,
            VALOR=entry.valor,
            DATA=data.strftime("%d/%m/%Y"),
            HORARIO="14:59:59",          # padrão obrigatório
            AUTORIZACAO=autorizacao,
            CODIGO_CONTA=entry.codigo_conta,
            DESCRICAO_ORIGINAL=entry.descricao_original,
            CONFIANCA_OCR=entry.confianca,
            REQUER_CONFIRMACAO=entry.requer_confirmacao,
        )

    def _gerar_autorizacao(self, data: date, session_id: str) -> str:
        """
        Gera código de autorização no formato DDMMAAAA + sequencial 2 dígitos.
        Exemplo: 28/03/2026, sequencial 1 → '2803202601'
        """
        seq = self._sequenciais.get(session_id, 1)
        self._sequenciais[session_id] = seq + 1
        return data.strftime("%d%m%Y") + f"{seq:02d}"

    @staticmethod
    def _inferir_bandeira_modalidade(entry: AccountingEntry) -> tuple[str, str]:
        """Infere bandeira e modalidade a partir do código de conta e descrição."""
        codigo = entry.codigo_conta
        desc = entry.descricao_original.upper()

        # Modalidade
        if codigo == PlanoDeContas.PAGBANK_PIX.codigo:
            return "PIX", "PIX"
        if codigo == PlanoDeContas.PAGBANK_DEBITO.codigo:
            modalidade = "DEBITO"
        else:
            modalidade = "CREDITO_1X"

        # Bandeira
        if "VISA" in desc:
            bandeira = "VISA"
        elif "MASTER" in desc or "MC" in desc:
            bandeira = "MASTERCARD"
        elif "ELO" in desc:
            bandeira = "ELO"
        elif "AMEX" in desc:
            bandeira = "AMEX"
        elif "HIPER" in desc:
            bandeira = "HIPERCARD"
        else:
            bandeira = "DESCONHECIDA"

        return bandeira, modalidade

    @staticmethod
    def _montar_resumo(
        fc: FechamentoContabilizado,
        cartoes: list[CardInclusaoERP],
        despesas: list[dict],
    ) -> dict:
        total_cartoes = round(sum(c.VALOR for c in cartoes), 2)
        total_despesas = round(sum(d["VALOR"] for d in despesas), 2)
        return {
            "total_lancamentos_cartao": len(cartoes),
            "total_valor_cartoes": total_cartoes,
            "total_lancamentos_despesa": len(despesas),
            "total_valor_despesas": total_despesas,
            "total_geral": round(total_cartoes + total_despesas, 2),
            "total_vendas_sistema": fc.total_vendas,
        }
