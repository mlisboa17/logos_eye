# services/contingency_service.py
"""
ContingencyService — Protocolo de Blindagem do Logos Eye.

Quando OCR + frentista + Whisper não resolvem, este serviço aplica:

  Protocolo 1 — Escalonamento Master
    Botão [🚩 ENVIAR PARA AUDITORIA MASTER] → status PENDENTE_AUDITORIA
    Notifica Master via Telegram com contexto completo

  Protocolo 2 — Post-it Digital
    Campos ilegíveis → placeholder VALOR_NAO_IDENTIFICADO
    Não trava o fechamento; fica na fila de revisão do Master

  Protocolo 3 — Sugestão Preditiva
    Cruza (valor + horário) com histórico do colaborador para sugerir nome
    Ex: Wanderson + R$20 toda quinta-feira → sugestão automática

  Protocolo 4 — Foto de Close
    Detecta campo borrado (confiança < BLUR_THRESHOLD) e solicita foto de
    close-up apenas daquele trecho via áudio/texto

Multi-tenant: todos os métodos recebem company_id.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, time
from enum import Enum
from typing import Optional

from core.config import settings
from core.logging import get_logger

logger = get_logger(__name__)

# ─── Thresholds ───────────────────────────────────────────────────────────────
BLUR_THRESHOLD       = 0.35   # confiança abaixo disso = campo borrado
PREDICTIVE_MIN_HITS  = 2      # mínimo de ocorrências no histórico para sugerir
PREDICTIVE_VALOR_TOL = 2.0    # tolerância de R$2 para bater valor no histórico


# ─── Status estendido ─────────────────────────────────────────────────────────

class AuditStatus(str, Enum):
    PENDENTE_AUDITORIA   = "PENDENTE_AUDITORIA"   # Aguardando Master
    AUDITADO             = "AUDITADO"              # Master resolveu
    NAO_IDENTIFICADO     = "NAO_IDENTIFICADO"      # Post-it digital


# ─── Post-it Digital ─────────────────────────────────────────────────────────

@dataclass
class PostItDigital:
    """
    Marcador para campos/transações que o sistema não conseguiu ler.
    Não trava o fechamento — fica pendente de revisão manual.
    """
    id: str                    = field(default_factory=lambda: str(uuid.uuid4())[:8])
    session_id: str            = ""
    company_id: str            = ""
    campo: str                 = ""                     # ex: "bandeira", "valor_brl"
    transaction_id: Optional[str] = None
    imagem_recorte_path: Optional[str] = None           # path no Supabase Storage
    ocr_tentativas: int        = 1
    motivo: str                = "LEITURA_ILEGIVEL"
    criado_em: datetime        = field(default_factory=datetime.utcnow)
    resolvido: bool            = False
    resolucao: Optional[str]   = None                   # o que o Master digitou

    @property
    def label_erp(self) -> str:
        return "VALOR_NAO_IDENTIFICADO"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "session_id": self.session_id,
            "company_id": self.company_id,
            "campo": self.campo,
            "transaction_id": self.transaction_id,
            "label_erp": self.label_erp,
            "ocr_tentativas": self.ocr_tentativas,
            "motivo": self.motivo,
            "criado_em": self.criado_em.isoformat(),
            "resolvido": self.resolvido,
            "resolucao": self.resolucao,
        }


# ─── Escalonamento ────────────────────────────────────────────────────────────

@dataclass
class ItemAuditoria:
    """Representa um lançamento escalado para revisão do Master."""
    id: str                       = field(default_factory=lambda: str(uuid.uuid4())[:8])
    session_id: str               = ""
    company_id: str               = ""
    transaction_id: Optional[str] = None
    frentista_telegram_id: int    = 0
    frentista_nome: str           = ""
    motivo_escalonamento: str     = ""
    campos_suspeitos: list[dict]  = field(default_factory=list)
    mensagem_master: str          = ""
    status: AuditStatus           = AuditStatus.PENDENTE_AUDITORIA
    criado_em: datetime           = field(default_factory=datetime.utcnow)
    resolvido_em: Optional[datetime] = None
    resolucao_master: Optional[dict] = None


# ─── Sugestão Preditiva ───────────────────────────────────────────────────────

@dataclass
class SugestaoPreditiva:
    nome_colaborador: str
    conta_sugerida: str
    valor_referencia: float
    ocorrencias_historico: int
    confianca: float              # 0–1

    def __str__(self) -> str:
        return (
            f"💡 Sugestão: *{self.nome_colaborador}* "
            f"(conta `{self.conta_sugerida}`) — "
            f"R$ {self.valor_referencia:.2f} | "
            f"{self.ocorrencias_historico}x no histórico | "
            f"conf {self.confianca:.0%}"
        )


# ─── Solicitação de Close-up ──────────────────────────────────────────────────

@dataclass
class SolicitacaoCloseUp:
    campo: str
    confianca_atual: float
    mensagem_texto: str
    mensagem_audio: str           # texto para o TTSService narrar
    transaction_id: Optional[str] = None


# ─── ContingencyService ───────────────────────────────────────────────────────

class ContingencyService:
    """
    Orquestra os 4 protocolos de contingência do Logos Eye.
    Instância única por company_id (ou use o singleton global).
    """

    def __init__(self) -> None:
        # Histórico preditivo em memória: company_id → lista de entradas
        # {nome, conta, valor, hora_int (HH*60+MM), data_semana}
        self._historico: dict[str, list[dict]] = {}
        # Post-its ativos
        self._postits: dict[str, list[PostItDigital]] = {}
        # Itens em auditoria
        self._auditoria: dict[str, ItemAuditoria] = {}
        logger.info("[Contingency] Serviço inicializado.")

    # ═══════════════════════════════════════════════════════════════════════
    # PROTOCOLO 1 — ESCALONAMENTO MASTER
    # ═══════════════════════════════════════════════════════════════════════

    def escalar_para_master(
        self,
        session_id: str,
        company_id: str,
        frentista_telegram_id: int,
        frentista_nome: str,
        transaction_id: Optional[str],
        campos_suspeitos: list[dict],
        motivo: str = "DÚVIDA_NÃO_RESOLVIDA",
    ) -> ItemAuditoria:
        """
        Cria um ItemAuditoria e monta a mensagem para o Master.
        O handler do Telegram envia a mensagem via bot.send_message().
        """
        item_id = str(uuid.uuid4())[:8]

        linhas = [
            f"🚩 *[AUDITORIA #{item_id}]* — {motivo}",
            f"👤 Frentista: {frentista_nome} (id: {frentista_telegram_id})",
            f"🏢 Empresa: `{company_id}`",
            f"📋 Sessão: `{session_id}`",
        ]
        if transaction_id:
            linhas.append(f"💳 Transação: `{transaction_id[:8]}`")

        if campos_suspeitos:
            linhas.append("\n❓ *Campos que precisam de resolução:*")
            for i, c in enumerate(campos_suspeitos, 1):
                campo    = c.get("campo", "?")
                valor    = c.get("valor_lido", "?")
                conf     = c.get("confianca", 0.0)
                sugestao = c.get("sugestao", "")
                linha = f"  {i}. *{campo}*: `{valor}` (conf: {conf:.0%})"
                if sugestao:
                    linha += f" → sugestão: _{sugestao}_"
                linhas.append(linha)

        linhas += [
            "",
            "📝 Responda com:",
            f"  /resolver_auditoria {item_id} <campo>=<valor_correto>",
            f"  /ignorar_auditoria {item_id} <motivo>",
        ]

        item = ItemAuditoria(
            id=item_id,
            session_id=session_id,
            company_id=company_id,
            transaction_id=transaction_id,
            frentista_telegram_id=frentista_telegram_id,
            frentista_nome=frentista_nome,
            motivo_escalonamento=motivo,
            campos_suspeitos=campos_suspeitos,
            mensagem_master="\n".join(linhas),
        )
        self._auditoria[item_id] = item

        logger.info(
            "[Contingency] Escalonado: id=%s | frentista=%d | motivo=%s",
            item_id, frentista_telegram_id, motivo,
        )
        return item

    def resolver_auditoria(
        self,
        item_id: str,
        resolucao: dict,
    ) -> Optional[ItemAuditoria]:
        item = self._auditoria.get(item_id)
        if not item:
            return None
        item.status = AuditStatus.AUDITADO
        item.resolucao_master = resolucao
        item.resolvido_em = datetime.utcnow()
        logger.info("[Contingency] Auditoria resolvida: id=%s", item_id)
        return item

    def listar_pendentes_auditoria(self, company_id: str) -> list[ItemAuditoria]:
        return [
            i for i in self._auditoria.values()
            if i.company_id == company_id and i.status == AuditStatus.PENDENTE_AUDITORIA
        ]

    # ═══════════════════════════════════════════════════════════════════════
    # PROTOCOLO 2 — POST-IT DIGITAL
    # ═══════════════════════════════════════════════════════════════════════

    def criar_postit(
        self,
        session_id: str,
        company_id: str,
        campo: str,
        transaction_id: Optional[str] = None,
        imagem_recorte_path: Optional[str] = None,
        motivo: str = "LEITURA_ILEGIVEL",
    ) -> PostItDigital:
        """
        Cria um placeholder para um campo ilegível.
        O fechamento continua sem travar.
        """
        postit = PostItDigital(
            session_id=session_id,
            company_id=company_id,
            campo=campo,
            transaction_id=transaction_id,
            imagem_recorte_path=imagem_recorte_path,
            motivo=motivo,
        )
        chave = f"{company_id}:{session_id}"
        self._postits.setdefault(chave, []).append(postit)

        logger.info(
            "[Contingency] Post-it criado: id=%s | campo=%s | session=%s",
            postit.id, campo, session_id,
        )
        return postit

    def resolver_postit(self, postit_id: str, resolucao: str) -> Optional[PostItDigital]:
        for postits in self._postits.values():
            for p in postits:
                if p.id == postit_id:
                    p.resolvido = True
                    p.resolucao = resolucao
                    return p
        return None

    def listar_postits_sessao(self, session_id: str, company_id: str) -> list[PostItDigital]:
        chave = f"{company_id}:{session_id}"
        return [p for p in self._postits.get(chave, []) if not p.resolvido]

    def tem_postits_pendentes(self, session_id: str, company_id: str) -> bool:
        return len(self.listar_postits_sessao(session_id, company_id)) > 0

    # ═══════════════════════════════════════════════════════════════════════
    # PROTOCOLO 3 — SUGESTÃO PREDITIVA
    # ═══════════════════════════════════════════════════════════════════════

    def registrar_historico(
        self,
        company_id: str,
        nome_colaborador: str,
        conta: str,
        valor: float,
        horario: Optional[time] = None,
        dia_semana: Optional[int] = None,   # 0=segunda, 6=domingo
    ) -> None:
        """
        Alimenta o histórico com uma entrada confirmada.
        Chamado pelo LearningService após cada confirmação.
        """
        entrada = {
            "nome": nome_colaborador,
            "conta": conta,
            "valor": valor,
            "hora_min": (horario.hour * 60 + horario.minute) if horario else None,
            "dia_semana": dia_semana,
        }
        self._historico.setdefault(company_id, []).append(entrada)

    def sugerir_colaborador(
        self,
        company_id: str,
        valor: float,
        horario: Optional[time] = None,
    ) -> Optional[SugestaoPreditiva]:
        """
        Tenta identificar um colaborador com base em valor ± tolerância e
        horário (se fornecido). Retorna None se não houver histórico suficiente.
        """
        historico = self._historico.get(company_id, [])
        if not historico:
            return None

        hora_min_atual = (horario.hour * 60 + horario.minute) if horario else None

        # Conta hits por colaborador
        hits: dict[str, dict] = {}
        for entrada in historico:
            nome  = entrada["nome"]
            conta = entrada["conta"]
            val   = entrada["valor"]

            # Bate valor (tolerância PREDICTIVE_VALOR_TOL)
            if abs(val - valor) > PREDICTIVE_VALOR_TOL:
                continue

            # Bate horário se disponível (janela de ±30min)
            if hora_min_atual is not None and entrada["hora_min"] is not None:
                if abs(entrada["hora_min"] - hora_min_atual) > 30:
                    continue

            if nome not in hits:
                hits[nome] = {"conta": conta, "count": 0, "valor": val}
            hits[nome]["count"] += 1

        if not hits:
            return None

        # Colaborador com mais ocorrências
        melhor = max(hits.items(), key=lambda x: x[1]["count"])
        nome_melhor, dados = melhor

        if dados["count"] < PREDICTIVE_MIN_HITS:
            return None

        total = len([e for e in historico if e["nome"] == nome_melhor])
        confianca = min(0.95, dados["count"] / max(total, 1))

        logger.info(
            "[Contingency] Sugestão preditiva: %s | R$%.2f | conf=%.0f%% | hits=%d",
            nome_melhor, valor, confianca * 100, dados["count"],
        )
        return SugestaoPreditiva(
            nome_colaborador=nome_melhor,
            conta_sugerida=dados["conta"],
            valor_referencia=dados["valor"],
            ocorrencias_historico=dados["count"],
            confianca=confianca,
        )

    # ═══════════════════════════════════════════════════════════════════════
    # PROTOCOLO 4 — FOTO DE CLOSE
    # ═══════════════════════════════════════════════════════════════════════

    def detectar_campo_borrado(
        self,
        campos_confianca: dict[str, float],
    ) -> list[str]:
        """
        Retorna lista de campos abaixo do BLUR_THRESHOLD.
        Input: {campo: confianca_ocr}
        """
        borrados = [
            campo for campo, conf in campos_confianca.items()
            if conf < BLUR_THRESHOLD
        ]
        if borrados:
            logger.info("[Contingency] Campos borrados detectados: %s", borrados)
        return borrados

    def montar_solicitacao_closeup(
        self,
        campo: str,
        confianca_atual: float,
        transaction_id: Optional[str] = None,
    ) -> SolicitacaoCloseUp:
        """
        Monta texto + áudio pedindo foto de close do campo borrado.
        """
        campo_display = campo.replace("_", " ").upper()

        texto = (
            f"📸 *Campo borrado detectado: {campo_display}*\n"
            f"Confiança atual: {confianca_atual:.0%} (abaixo do mínimo)\n\n"
            f"Por favor, envie uma *foto de close* apenas do campo *{campo_display}*."
        )
        audio = (
            f"Não consegui ler o campo {campo_display} com clareza. "
            f"Por favor, tire uma foto de perto apenas desse trecho e envie aqui."
        )
        return SolicitacaoCloseUp(
            campo=campo,
            confianca_atual=confianca_atual,
            mensagem_texto=texto,
            mensagem_audio=audio,
            transaction_id=transaction_id,
        )

    def avaliar_necessidade_closeup(
        self,
        campos_confianca: dict[str, float],
        transaction_id: Optional[str] = None,
    ) -> list[SolicitacaoCloseUp]:
        """
        Avalia todos os campos e retorna solicitações de close-up necessárias.
        """
        borrados = self.detectar_campo_borrado(campos_confianca)
        return [
            self.montar_solicitacao_closeup(campo, campos_confianca[campo], transaction_id)
            for campo in borrados
        ]

    # ═══════════════════════════════════════════════════════════════════════
    # UTILITÁRIO — Gera mensagem de explicação por áudio (TTS)
    # ═══════════════════════════════════════════════════════════════════════

    @staticmethod
    def explicar_divergencia_audio(
        nome_frentista: str,
        soma_prestado: float,
        total_vendas: float,
        diferenca: float,
    ) -> str:
        """
        Gera o texto para o TTSService narrar quando o frentista clica em
        [EXPLICAR POR ÁUDIO].
        """
        tipo = "sobra" if diferenca > 0 else "falta"
        abs_dif = abs(diferenca)
        return (
            f"Atenção, {nome_frentista}. "
            f"O total de vendas registrado no sistema é de "
            f"{total_vendas:.2f} reais. "
            f"Você prestou {soma_prestado:.2f} reais. "
            f"Isso significa uma {tipo} de {abs_dif:.2f} reais. "
            f"Por favor, verifique se há algum lançamento faltando ou a mais "
            f"e informe o motivo."
        ).replace(".", ",", 10).replace(",", ".", 1)  # Brasil: vírgula decimal

    # ═══════════════════════════════════════════════════════════════════════
    # CONSULTA GLOBAL — Resumo de pendências da sessão
    # ═══════════════════════════════════════════════════════════════════════

    def resumo_pendencias(self, session_id: str, company_id: str) -> dict:
        postits = self.listar_postits_sessao(session_id, company_id)
        auditorias = [
            i for i in self._auditoria.values()
            if i.session_id == session_id
            and i.status == AuditStatus.PENDENTE_AUDITORIA
        ]
        return {
            "session_id": session_id,
            "postits_pendentes": len(postits),
            "auditorias_pendentes": len(auditorias),
            "pode_exportar": len(postits) == 0 and len(auditorias) == 0,
            "postits": [p.to_dict() for p in postits],
            "itens_auditoria": [a.id for a in auditorias],
        }


# ─── Singleton global ─────────────────────────────────────────────────────────
contingency_service = ContingencyService()
