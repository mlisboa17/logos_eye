# services/erp/erp_service.py
"""
ERPService — Geração do payload JSON para a tela de Inclusão de Cartão do ERP.

Saída: estrutura pronta para importação no sistema ERP do Grupo Lisboa.
Cada transação POS vira um objeto no array "lancamentos_cartao".
"""
from __future__ import annotations
import json
from datetime import datetime, date
from typing import Any, Optional

from core.config import settings
from core.database import db
from core.logging import get_logger
from models.transactions import ClosingSession, POSCardTransaction, TransactionStatus
from models.audit import AuditLog, AuditAction

logger = get_logger(__name__)

TABLE_SESSIONS = "closing_sessions"
TABLE_AUDIT = "audit_logs"


class ERPService:
    """
    Serializa uma ClosingSession completa para o formato JSON esperado pelo ERP.
    Salva o payload no banco e retorna o dict para envio.
    """

    async def gerar_payload(self, sessao: ClosingSession) -> dict[str, Any]:
        """
        Gera o JSON final de exportação.
        Valida completude antes de serializar.
        """
        if not sessao.pode_exportar():
            raise ValueError(
                "Sessão não pode ser exportada: perguntas abertas ou status inválido."
            )

        payload = {
            "metadata": self._metadata(sessao),
            "lancamentos_cartao": self._serializar_cartoes(sessao),
            "lancamentos_especie": self._serializar_especie(sessao),
            "resumo": self._resumo(sessao),
        }

        # Persiste payload no banco
        await self._salvar_sessao(sessao, payload)

        # Auditoria
        log = AuditLog.create(
            acao=AuditAction.JSON_GERADO,
            descricao=f"Payload ERP gerado. Sessão: {sessao.id}. "
                      f"Cartões: {len(sessao.cartoes)}. Total: R$ {sessao.total_cartoes():.2f}",
            session_id=sessao.id,
            frentista_telegram_id=sessao.frentista_telegram_id,
            metadata={"total_cartoes": sessao.total_cartoes()},
        )
        db.table(TABLE_AUDIT).insert(log.model_dump()).execute()

        logger.info(
            "[ERP] Payload gerado. sessao=%s | cartões=%d | total=R$%.2f",
            sessao.id,
            len(sessao.cartoes),
            sessao.total_cartoes(),
        )
        return payload

    # ── Serialização ─────────────────────────────────────────────────────────

    @staticmethod
    def _metadata(sessao: ClosingSession) -> dict[str, Any]:
        return {
            "versao_sistema": settings.APP_VERSION,
            "sessao_id": sessao.id,
            "posto_id": sessao.posto_id,
            "frentista_telegram_id": sessao.frentista_telegram_id,
            "frentista_nome": sessao.frentista_nome,
            "turno": sessao.turno,
            "data_fechamento": sessao.data_fechamento.isoformat(),
            "gerado_em": datetime.utcnow().isoformat(),
            "total_imagens": len(sessao.imagens_paths),
            "divergencia_brl": sessao.divergencia_brl,
            "justificativa_divergencia": sessao.justificativa_divergencia,
        }

    @staticmethod
    def _serializar_cartoes(sessao: ClosingSession) -> list[dict[str, Any]]:
        """
        Formata cada POSCardTransaction para o padrão da tela de Inclusão de Cartão.
        Ignora transações REJEITADAS.
        """
        lancamentos = []
        for t in sessao.cartoes:
            if t.status == TransactionStatus.REJEITADO:
                continue

            lancamentos.append({
                # Campos da tela ERP "Inclusão de Cartão"
                "ADQUIRENTE": "PAGBANK",
                "BANDEIRA": (t.bandeira or "DESCONHECIDA").upper(),
                "MODALIDADE": (t.modalidade or "CREDITO_1X").upper(),
                "VALOR": t.valor_brl,
                "HORARIO": t.horario.strftime("%H:%M:%S") if t.horario else "14:59:59",
                "AUTORIZACAO": t.autorizacao,
                "CODIGO_CONTA": t.codigo_conta,
                "DATA": sessao.data_fechamento.strftime("%d/%m/%Y"),
                # Rastreabilidade
                "_id_interno": t.id,
                "_status": t.status.value,
                "_confianca_ocr": t.confianca,
            })

        return lancamentos

    @staticmethod
    def _serializar_especie(sessao: ClosingSession) -> list[dict[str, Any]]:
        return [
            {
                "TIPO": t.tipo,
                "VALOR": t.valor_brl,
                "BENEFICIARIO": t.beneficiario,
                "CODIGO_CONTA": t.codigo_conta,
                "JUSTIFICATIVA": t.justificativa,
                "DATA": sessao.data_fechamento.strftime("%d/%m/%Y"),
                "_id_interno": t.id,
            }
            for t in sessao.especie
            if t.status != TransactionStatus.REJEITADO
        ]

    @staticmethod
    def _resumo(sessao: ClosingSession) -> dict[str, Any]:
        return {
            "total_cartoes_brl": sessao.total_cartoes(),
            "total_especie_brl": sessao.total_especie(),
            "total_geral_brl": round(sessao.total_cartoes() + sessao.total_especie(), 2),
            "qtd_lancamentos_cartao": len(
                [t for t in sessao.cartoes if t.status != TransactionStatus.REJEITADO]
            ),
            "qtd_lancamentos_especie": len(
                [t for t in sessao.especie if t.status != TransactionStatus.REJEITADO]
            ),
            "perguntas_respondidas": len(
                [q for q in sessao.perguntas_pendentes if q.resposta is not None]
            ),
        }

    # ── Persistência ─────────────────────────────────────────────────────────

    @staticmethod
    async def _salvar_sessao(
        sessao: ClosingSession, payload: dict[str, Any]
    ) -> None:
        """Upsert da sessão com o payload ERP no banco."""
        data = sessao.model_dump(
            exclude={"cartoes", "especie", "perguntas_pendentes"}
        )
        data["erp_payload"] = json.dumps(payload, ensure_ascii=False, default=str)
        data["status"] = TransactionStatus.EXPORTADO.value
        data["exportado_em"] = datetime.utcnow().isoformat()

        db.table(TABLE_SESSIONS).upsert(data, on_conflict="id").execute()

    # ── Utilitário de Exportação ──────────────────────────────────────────────

    @staticmethod
    def payload_to_json_str(payload: dict[str, Any], indent: int = 2) -> str:
        return json.dumps(payload, ensure_ascii=False, indent=indent, default=str)
